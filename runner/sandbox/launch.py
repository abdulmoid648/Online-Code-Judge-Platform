"""Sandbox launcher. Runs as an unprivileged user inside a fresh, network-less, read-only container.

Protocol on stdin:  one JSON header line, then exactly ``artifact_len`` bytes of source/binary,
then (run mode only) exactly ``stdin_len`` bytes of test input. All of it is read before the program
and its clock start, so a slow Docker connection never uses up the program's time. The program gets it
through a pipe; it is never written to any file.

Output: the program's stdout is forwarded to the container's stdout up to ``output_limit_bytes``;
past that the program's process group is killed. The launcher writes one trailer line to
stderr, prefixed with TRAILER_MARK, describing what happened.
"""

import json
import math
import os
import resource
import signal
import subprocess
import sys
import threading
import time

TRAILER_MARK = "@@OCJP-TRAILER@@"
# Bandit B108 accepted: a private tmpfs inside a fresh, single-use sandbox container.
WORKDIR = "/tmp"  # nosec B108
STDERR_CAP = 8192
COMPILE_OUTPUT_CAP = 8192


def trailer(payload):
    sys.stderr.write(TRAILER_MARK + json.dumps(payload) + "\n")
    sys.stderr.flush()


def read_exact(count):
    chunks, remaining = [], count
    while remaining:
        chunk = os.read(0, min(remaining, 65536))
        if not chunk:
            raise EOFError("artifact truncated")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def read_header():
    data = b""
    while not data.endswith(b"\n"):
        byte = os.read(0, 1)
        if not byte or len(data) > 4096:
            raise EOFError("missing header")
        data += byte
    return json.loads(data)


def oom_kill_count():
    try:
        with open("/sys/fs/cgroup/memory.events") as handle:
            for line in handle:
                key, value = line.split()
                if key == "oom_kill":
                    return int(value)
    except OSError:
        pass
    return 0


def drain(stream, sink, cap):
    size = 0
    while True:
        chunk = stream.read(4096)
        if not chunk:
            break
        if size < cap:
            sink.append(chunk[: cap - size])
        size += len(chunk)


def forward_capped(stream, cap, exceeded, kill):
    """Copy the program's stdout to our stdout, stopping (and killing the program) at ``cap`` bytes.

    Doing this inside the container keeps the container's own output bounded, so the runner
    never has to kill a container while Docker is still streaming its output.
    """
    sent = 0
    out = sys.stdout.buffer
    while True:
        chunk = stream.read1(65536) if hasattr(stream, "read1") else stream.read(65536)
        if not chunk:
            break
        if exceeded.is_set():
            continue  # keep draining so the program never blocks on a full pipe before it dies
        room = cap - sent
        if len(chunk) > room:
            out.write(chunk[:room])
            out.flush()
            exceeded.set()
            kill()
            continue
        out.write(chunk)
        sent += len(chunk)
    out.flush()


def feed(fd, data):
    """Write the test input to the program's stdin and close it. The program may exit or stop reading early."""
    try:
        with os.fdopen(fd, "wb", buffering=0) as pipe:
            view = memoryview(data)
            while view:
                view = view[pipe.write(view):]
    except OSError:
        pass


def run_limited(command, *, time_limit_ms, memory_limit_mb, stdin, stdout, extra_env=None, output_cap=None):
    """``stdin`` is the program's whole input as bytes, or a file descriptor or subprocess constant."""
    cpu_seconds = math.ceil(time_limit_ms / 1000) + 1
    # CPU time is the real limit. This cut-off in real time only stops programs that sleep or hang, so it leaves
    # room for a busy machine: with 1 s instead of 5 s, correct code was stopped while it waited for the disk or a CPU.
    wall_seconds = max(2 * time_limit_ms, time_limit_ms + 5000) / 1000

    def limits():
        os.setsid()
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 1))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_FSIZE, (16 * 1024 * 1024, 16 * 1024 * 1024))
        resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))

    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": WORKDIR, "TMPDIR": WORKDIR, "LANG": "C.UTF-8"}
    env.update(extra_env or {})
    oom_before = oom_kill_count()
    started = time.monotonic()
    capped = output_cap is not None
    source = subprocess.PIPE if isinstance(stdin, bytes) else stdin
    proc = subprocess.Popen(
        command, stdin=source, stdout=subprocess.PIPE if capped else stdout, stderr=subprocess.PIPE,
        # Safe here: the launcher starts its helper threads only after this fork.
        cwd=WORKDIR, env=env, preexec_fn=limits,  # noqa: PLW1509
    )
    if isinstance(stdin, bytes):
        threading.Thread(target=feed, args=(os.dup(proc.stdin.fileno()), stdin), daemon=True).start()
        proc.stdin.close()
    stderr_chunks = []
    reader = threading.Thread(target=drain, args=(proc.stderr, stderr_chunks, STDERR_CAP), daemon=True)
    reader.start()
    timed_out = threading.Event()
    output_exceeded = threading.Event()

    def kill_group():
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

    forwarder = None
    if capped:
        forwarder = threading.Thread(
            target=forward_capped, args=(proc.stdout, output_cap, output_exceeded, kill_group), daemon=True
        )
        forwarder.start()

    def kill_on_timeout():
        timed_out.set()
        kill_group()

    timer = threading.Timer(wall_seconds, kill_on_timeout)
    timer.start()
    _, status, usage = os.wait4(proc.pid, 0)
    proc.returncode = 0  # reaped above; stop Popen from waiting again
    timer.cancel()
    wall_ms = int((time.monotonic() - started) * 1000)
    kill_group()  # kill anything the program left behind (fork bombs, background children)
    reader.join(timeout=1)
    if forwarder is not None:
        forwarder.join(timeout=2)
    stderr_text = b"".join(stderr_chunks).decode("utf-8", "replace")
    return {
        "exit_code": os.WEXITSTATUS(status) if os.WIFEXITED(status) else None,
        "signal": os.WTERMSIG(status) if os.WIFSIGNALED(status) else None,
        "timed_out": timed_out.is_set(),
        "output_exceeded": output_exceeded.is_set(),
        "cpu_ms": int((usage.ru_utime + usage.ru_stime) * 1000),
        "wall_ms": wall_ms,
        "memory_kb": int(usage.ru_maxrss),
        "oom_killed": oom_kill_count() > oom_before or "heap out of memory" in stderr_text,
        "stderr": stderr_text,
    }


def compile_artifact(language, source_path):
    if language == "python":
        try:
            with open(source_path, encoding="utf-8") as handle:
                compile(handle.read(), "main.py", "exec")
        except (SyntaxError, ValueError, UnicodeDecodeError, MemoryError, RecursionError) as exc:
            return False, f"{type(exc).__name__}: {exc}"
        return True, ""
    if language == "javascript":
        result = run_limited(
            ["node", "--check", source_path], time_limit_ms=10_000, memory_limit_mb=512,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        )
        return result["exit_code"] == 0, result["stderr"]
    if language == "cpp":
        result = run_limited(
            ["g++", "-O2", "-std=c++17", "-pipe", "-o", f"{WORKDIR}/prog", source_path],
            time_limit_ms=15_000, memory_limit_mb=512, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        )
        if result["timed_out"]:
            return False, "Compilation exceeded the time limit."
        return result["exit_code"] == 0, result["stderr"]
    return False, "Unsupported language."


SOURCE_FILES = {"python": "main.py", "javascript": "main.js", "cpp": "main.cpp"}


def main():
    header = read_header()
    language = header["language"]
    artifact = read_exact(int(header["artifact_len"]))

    if header["mode"] == "compile":
        source_path = f"{WORKDIR}/{SOURCE_FILES[language]}"
        with open(source_path, "wb") as handle:
            handle.write(artifact)
        ok, output = compile_artifact(language, source_path)
        if ok and language == "cpp":
            with open(f"{WORKDIR}/prog", "rb") as handle:
                sys.stdout.buffer.write(handle.read())
            sys.stdout.flush()
        trailer({"compile_ok": ok, "compile_output": output[-COMPILE_OUTPUT_CAP:]})
        return

    time_limit_ms = int(header["time_limit_ms"])
    memory_limit_mb = int(header["memory_limit_mb"])
    if language == "cpp":
        path = f"{WORKDIR}/prog"
        command = [path]
    elif language == "python":
        path = f"{WORKDIR}/main.py"
        command = ["python3", "-I", path]
    else:
        path = f"{WORKDIR}/main.js"
        command = ["node", f"--max-old-space-size={memory_limit_mb}", "--stack-size=8192", path]
    with open(path, "wb") as handle:
        handle.write(artifact)
    os.chmod(path, 0o700)
    # Read by length, not to end-of-file: Docker can be late to close the connection, and a program that reads
    # until its input ends would wait for that while its clock runs.
    test_input = read_exact(int(header["stdin_len"]))
    result = run_limited(
        command, time_limit_ms=time_limit_ms, memory_limit_mb=memory_limit_mb, stdin=test_input, stdout=1,
        output_cap=int(header["output_limit_bytes"]),
    )
    result["stderr"] = result["stderr"][-4096:]
    trailer(result)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 - any launcher fault must become an internal-error trailer
        trailer({"launcher_error": f"{type(exc).__name__}: {exc}"})
        sys.exit(70)
