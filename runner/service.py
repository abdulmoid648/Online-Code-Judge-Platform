"""Sandbox runner service.

The only component with Docker access. It accepts authenticated execution requests from the
judge worker and the web app over the internal Compose network, and runs every compile step
and every test run in a fresh, disposable, locked-down container. It never receives expected
outputs: comparison happens in the judge worker.

Logs record request ids, languages, counts, statuses and timings only, never source code,
input or output.
"""

import hmac
import json
import logging
import os
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOG = logging.getLogger("runner")
TRAILER_MARK = "@@OCJP-TRAILER@@"
LANGUAGES = {"python", "cpp", "javascript"}
ALLOWED_KEYS = {"language", "source", "stdins", "time_limit_ms", "memory_limit_mb"}

TOKEN = os.environ.get("RUNNER_TOKEN", "")
IMAGE = os.environ.get("RUNNER_SANDBOX_IMAGE", "ocjp-runner:local")
MAX_PARALLEL = int(os.environ.get("RUNNER_MAX_PARALLEL", "4"))
MAX_REQUESTS = int(os.environ.get("RUNNER_MAX_REQUESTS", "8"))
MAX_BODY_BYTES = int(os.environ.get("RUNNER_MAX_BODY_BYTES", str(16 * 1024 * 1024)))
MAX_SOURCE_BYTES = 65_536
MAX_STDIN_BYTES = 1_100_000
MAX_STDINS = 1000
OUTPUT_LIMIT_BYTES = int(os.environ.get("RUNNER_OUTPUT_LIMIT_BYTES", str(1_048_576)))
OUTPUT_BACKSTOP_BYTES = 65_536  # the launcher enforces the limit; this only guards against a broken launcher
MAX_BINARY_BYTES = 16 * 1024 * 1024
TIME_LIMIT_RANGE = (100, 10_000)
MEMORY_LIMIT_RANGE = (32, 1024)
LAUNCHER_OVERHEAD_MB = 64
CONTAINER_START_GRACE_S = 20
REAP_AFTER_S = 120

run_slots = threading.BoundedSemaphore(MAX_PARALLEL)
request_slots = threading.BoundedSemaphore(MAX_REQUESTS)


class BadRequest(ValueError):
    pass


def docker(*args, timeout=30):
    """Run a docker CLI command. Never raises, so cleanup paths cannot turn into request failures."""
    try:
        return subprocess.run(["docker", *args], capture_output=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return subprocess.CompletedProcess(["docker", *args], -1, b"", b"")


def sandbox_command(name, *, memory_mb, wall_s):
    return [
        "docker", "run", "-i", "--name", name,
        "--label", "ocjp.sandbox=1",
        "--network", "none",
        "--user", "65534:65534",
        "--read-only",
        # Bandit B108 accepted: a fresh tmpfs per sandbox container, not a shared host directory.
        "--tmpfs", "/tmp:rw,exec,nosuid,nodev,size=64m,mode=1777",  # nosec B108
        "--workdir", "/tmp",
        "--memory", f"{memory_mb}m", "--memory-swap", f"{memory_mb}m",
        "--pids-limit", "64",
        "--cpus", "1",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--ulimit", "nofile=64:64",
        "--ulimit", "fsize=33554432:33554432",
        "--log-driver", "none",  # program output never lands in Docker's on-disk logs
        "--hostname", "sandbox",
        "--stop-timeout", "1",
        "--env", "PYTHONDONTWRITEBYTECODE=1",
        "--no-healthcheck",  # the image's HEALTHCHECK is for the runner service, not for sandboxes
        IMAGE, "python3", "-I", "/sandbox/launch.py",
    ]


def run_container(header, artifact, stdin=b"", *, stdout_cap, memory_mb, wall_s):
    """Run the launcher in a fresh container. Returns (stdout bytes, truncated, trailer dict or None)."""
    name = f"ocjp-sbx-{uuid.uuid4().hex}"
    payload = json.dumps(header).encode() + b"\n" + artifact + stdin
    proc = subprocess.Popen(
        sandbox_command(name, memory_mb=memory_mb, wall_s=wall_s),
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    stdout, stderr, truncated = bytearray(), bytearray(), threading.Event()

    def write():
        try:
            proc.stdin.write(payload)
        except (BrokenPipeError, OSError):
            pass
        finally:
            try:
                proc.stdin.close()
            except OSError:
                pass

    def read_stdout():
        # Always read to EOF: stopping would stall Docker's attach stream. Bytes past the cap are
        # dropped, and the container is killed from another thread so this loop keeps draining.
        while True:
            chunk = proc.stdout.read(65536)
            if not chunk:
                return
            room = stdout_cap - len(stdout)
            if len(chunk) > room:
                stdout.extend(chunk[:max(room, 0)])
                if not truncated.is_set():
                    truncated.set()
                    threading.Thread(target=docker, args=("kill", name), kwargs={"timeout": 10},
                                     daemon=True).start()
                continue
            stdout.extend(chunk)

    def read_stderr():
        while True:
            chunk = proc.stderr.read(65536)
            if not chunk:
                return
            if len(stderr) < 65536:
                stderr.extend(chunk[: 65536 - len(stderr)])

    threads = [threading.Thread(target=fn, daemon=True) for fn in (write, read_stdout, read_stderr)]
    for thread in threads:
        thread.start()
    guard_killed = False
    try:
        proc.wait(timeout=wall_s + CONTAINER_START_GRACE_S)
    except subprocess.TimeoutExpired:
        guard_killed = True
        docker("kill", name, timeout=10)
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()  # detach the docker CLI; the rm below and the reaper remove the container
    finally:
        for thread in threads:
            thread.join(timeout=5)
        docker("rm", "-f", name, timeout=30)  # always clean up, whatever happened

    trailer = None
    for line in reversed(bytes(stderr).decode("utf-8", "replace").splitlines()):
        if line.startswith(TRAILER_MARK):
            try:
                trailer = json.loads(line[len(TRAILER_MARK):])
            except json.JSONDecodeError:
                trailer = None
            break
    return ContainerResult(bytes(stdout), truncated.is_set(), trailer, guard_killed, proc.returncode)


class ContainerResult:
    def __init__(self, stdout, truncated, trailer, guard_killed, docker_exit):
        self.stdout, self.truncated, self.trailer = stdout, truncated, trailer
        self.guard_killed, self.docker_exit = guard_killed, docker_exit


def run_facts(container):
    """Turn one container result into the raw facts the judge maps to a verdict."""
    facts = {"stdout": container.stdout.decode("utf-8", "replace"), "output_truncated": container.truncated,
             "exit_code": None, "signal": None, "timed_out": False, "cpu_ms": 0, "wall_ms": 0,
             "memory_kb": 0, "oom_killed": False, "stderr": "", "internal_error": False}
    trailer = container.trailer
    if trailer is not None and "launcher_error" not in trailer:
        facts.update({key: trailer[key] for key in facts if key in trailer})
        facts["output_truncated"] = bool(trailer.get("output_exceeded")) or container.truncated
    elif container.truncated:
        pass  # killed for exceeding the output limit
    elif container.guard_killed:
        facts["timed_out"] = True  # the program outlived the runner's wall-clock guard
    else:
        facts["internal_error"] = True  # launcher fault or the container could not start
    return facts


def validate(body):
    if not isinstance(body, dict) or set(body) - ALLOWED_KEYS or not ALLOWED_KEYS <= set(body):
        raise BadRequest("Body must contain exactly: " + ", ".join(sorted(ALLOWED_KEYS)))
    if body["language"] not in LANGUAGES:
        raise BadRequest("Unsupported language.")
    source, stdins = body["source"], body["stdins"]
    if not isinstance(source, str) or len(source.encode()) > MAX_SOURCE_BYTES:
        raise BadRequest("Source must be text of at most 64 KB.")
    if not isinstance(stdins, list) or len(stdins) > MAX_STDINS:
        raise BadRequest(f"stdins must be a list of at most {MAX_STDINS} items.")
    if any(not isinstance(item, str) or len(item.encode()) > MAX_STDIN_BYTES for item in stdins):
        raise BadRequest("Each stdin must be text of at most about 1 MB.")
    for key, (low, high) in (("time_limit_ms", TIME_LIMIT_RANGE), ("memory_limit_mb", MEMORY_LIMIT_RANGE)):
        value = body[key]
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise BadRequest(f"{key} must be an integer from {low} to {high}.")
    return body


def execute(body):
    language, source = body["language"], body["source"].encode()
    time_limit_ms, memory_limit_mb = body["time_limit_ms"], body["memory_limit_mb"]

    with run_slots:
        compiled = run_container(
            {"mode": "compile", "language": language, "artifact_len": len(source)},
            source, stdout_cap=MAX_BINARY_BYTES, memory_mb=512, wall_s=30,
        )
    trailer = compiled.trailer
    if trailer is None or "launcher_error" in trailer or compiled.truncated:
        return {"compile": {"ok": False, "output": "", "internal_error": True}, "runs": []}
    if not trailer.get("compile_ok"):
        return {"compile": {"ok": False, "output": trailer.get("compile_output", "")}, "runs": []}
    artifact = compiled.stdout if language == "cpp" else source

    def one_run(stdin):
        data = stdin.encode()
        with run_slots:
            container = run_container(
                {"mode": "run", "language": language, "artifact_len": len(artifact), "stdin_len": len(data),
                 "time_limit_ms": time_limit_ms, "memory_limit_mb": memory_limit_mb,
                 "output_limit_bytes": OUTPUT_LIMIT_BYTES},
                artifact, data, stdout_cap=OUTPUT_LIMIT_BYTES + OUTPUT_BACKSTOP_BYTES,
                memory_mb=memory_limit_mb + LAUNCHER_OVERHEAD_MB,
                wall_s=max(2 * time_limit_ms, time_limit_ms + 5000) / 1000,  # the same as in sandbox/launch.py
            )
        return run_facts(container)

    with ThreadPoolExecutor(max_workers=min(MAX_PARALLEL, max(1, len(body["stdins"])))) as pool:
        runs = list(pool.map(one_run, body["stdins"]))
    return {"compile": {"ok": True, "output": trailer.get("compile_output", "")}, "runs": runs}


_health = {"checked": 0.0, "ok": False}


def docker_healthy():
    if time.monotonic() - _health["checked"] > 10:
        result = docker("image", "inspect", IMAGE, "--format", "{{.Id}}", timeout=10)
        _health["ok"] = result.returncode == 0
        _health["checked"] = time.monotonic()
    return _health["ok"]


def reap(max_age_s):
    """Remove sandbox containers older than ``max_age_s`` (or all of them when 0)."""
    listing = docker("ps", "-a", "--filter", "label=ocjp.sandbox=1", "--format", "{{.ID}} {{.CreatedAt}}")
    removed = 0
    for line in listing.stdout.decode().splitlines():
        container_id, _, created = line.partition(" ")
        age_ok = max_age_s == 0
        if not age_ok:
            try:
                created_ts = time.mktime(time.strptime(created[:19], "%Y-%m-%d %H:%M:%S"))
                age_ok = time.time() - created_ts > max_age_s
            except ValueError:
                age_ok = False
        if age_ok:
            docker("rm", "-f", container_id)
            removed += 1
    return removed


def reaper_loop():
    while True:
        time.sleep(30)
        removed = reap(REAP_AFTER_S)
        if removed:
            LOG.warning("reaped %s stale sandbox containers", removed)


class Handler(BaseHTTPRequestHandler):
    server_version = "ocjp-runner"
    sys_version = ""

    def log_message(self, fmt, *args):  # default handler would log client addresses only; keep it quiet
        LOG.debug(fmt, *args)

    def send_json(self, status, payload):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path != "/health":
            return self.send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})
        ok = docker_healthy()
        return self.send_json(HTTPStatus.OK if ok else HTTPStatus.SERVICE_UNAVAILABLE,
                              {"status": "ok" if ok else "unavailable"})

    def do_POST(self):
        if self.path != "/execute":
            return self.send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})
        supplied = self.headers.get("Authorization", "")
        if not hmac.compare_digest(supplied.encode(), f"Bearer {TOKEN}".encode()):
            return self.send_json(HTTPStatus.UNAUTHORIZED, {"error": "unauthorized"})
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return self.send_json(HTTPStatus.LENGTH_REQUIRED, {"error": "Content-Length required"})
        if length > MAX_BODY_BYTES or length < 0:
            return self.send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "request too large"})
        if not request_slots.acquire(blocking=False):
            return self.send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "runner busy"})
        request_id = uuid.uuid4().hex[:12]
        started = time.monotonic()
        try:
            body = validate(json.loads(self.rfile.read(length)))
            result = execute(body)
        except (BadRequest, json.JSONDecodeError, UnicodeDecodeError) as exc:
            return self.send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)[:200]})
        except Exception:
            LOG.exception("request %s failed", request_id)
            return self.send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "internal runner error"})
        finally:
            request_slots.release()
        LOG.info("request %s language=%s runs=%s compile_ok=%s %.1fs", request_id, body["language"],
                 len(body["stdins"]), result["compile"]["ok"], time.monotonic() - started)
        return self.send_json(HTTPStatus.OK, result)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if len(TOKEN) < 32:
        LOG.error("RUNNER_TOKEN must be set to at least 32 characters; refusing to start.")
        sys.exit(1)
    LOG.info("removed %s leftover sandbox containers at startup", reap(0))
    threading.Thread(target=reaper_loop, daemon=True).start()
    # Bandit B104 accepted: inside the runner container. Compose publishes no port; only the internal network gets in.
    server = ThreadingHTTPServer(("0.0.0.0", 8080), Handler)  # nosec B104
    server.daemon_threads = True
    LOG.info("runner listening on :8080 (image %s, %s parallel runs)", IMAGE, MAX_PARALLEL)
    server.serve_forever()


if __name__ == "__main__":
    main()
