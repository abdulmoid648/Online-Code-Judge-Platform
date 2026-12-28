"""HTTP client for the sandbox runner service.

The web and worker containers never touch Docker; they send code and standard inputs to the
runner over the internal network and get back raw facts about each run. Expected outputs are
never sent: comparison happens in this process (see ``judge.verdicts``).
"""

import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from django.conf import settings

MAX_BATCH_CASES = 100
MAX_BATCH_BYTES = 8 * 1024 * 1024


class RunnerUnavailable(Exception):
    """The runner could not be reached or failed; nothing about the program can be concluded."""


@dataclass
class BatchResult:
    compile_ok: bool
    compile_output: str = ""
    compile_internal_error: bool = False
    runs: list = field(default_factory=list)


def _batches(stdins):
    batch, size = [], 0
    for stdin in stdins:
        item_size = len(stdin.encode())
        if batch and (len(batch) >= MAX_BATCH_CASES or size + item_size > MAX_BATCH_BYTES):
            yield batch
            batch, size = [], 0
        batch.append(stdin)
        size += item_size
    if batch:
        yield batch


class HttpRunner:
    def __init__(self, url=None, token=None, timeout=None):
        self.url = (url or settings.RUNNER_URL).rstrip("/")
        self.token = token or settings.RUNNER_TOKEN
        self.timeout = timeout or settings.RUNNER_TIMEOUT_S

    def _post(self, payload):
        request = urllib.request.Request(
            f"{self.url}/execute",
            data=json.dumps(payload).encode(),
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            # Bandit B310 accepted: the URL is settings.RUNNER_URL, which settings.py restricts to http(s).
            with urllib.request.urlopen(request, timeout=self.timeout) as response:  # nosec B310
                return json.load(response)
        except urllib.error.HTTPError as exc:
            # Never include the response body: it could echo request content.
            raise RunnerUnavailable(f"The sandbox runner returned HTTP {exc.code}.") from None
        except (urllib.error.URLError, OSError, ValueError):
            raise RunnerUnavailable("The sandbox runner could not be reached.") from None

    def execute(self, *, language, source, stdins, time_limit_ms, memory_limit_mb):
        """Compile once per batch and run every stdin in its own fresh container."""
        result = None
        for batch in _batches(list(stdins)) if stdins else [[]]:
            data = self._post(
                {
                    "language": language,
                    "source": source,
                    "stdins": batch,
                    "time_limit_ms": time_limit_ms,
                    "memory_limit_mb": memory_limit_mb,
                }
            )
            try:
                compile_info = data["compile"]
                runs = data["runs"]
            except (KeyError, TypeError):
                raise RunnerUnavailable("The sandbox runner sent a malformed response.") from None
            if result is None:
                result = BatchResult(
                    compile_ok=bool(compile_info.get("ok")),
                    compile_output=compile_info.get("output", ""),
                    compile_internal_error=bool(compile_info.get("internal_error")),
                )
            if not result.compile_ok:
                return result
            if len(runs) != len(batch):
                raise RunnerUnavailable("The sandbox runner returned the wrong number of runs.")
            result.runs.extend(runs)
        return result

    def healthy(self, timeout=2):
        try:
            with urllib.request.urlopen(f"{self.url}/health", timeout=timeout) as response:  # nosec B310
                return response.status == 200
        except (urllib.error.URLError, OSError, ValueError):
            return False
