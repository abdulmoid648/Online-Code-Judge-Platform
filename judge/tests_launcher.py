"""The sandbox launcher on its own: time a program spends waiting for the machine must not cost it its verdict.

Found in simulations on 2027-01-02: correct JavaScript got Time Limit Exceeded after about 0.4 s of CPU time. When it
was stopped it was not sleeping; it was waiting for the busy disk or for a free CPU.
These tests start the real launcher with harmless programs.
"""

import json
import subprocess
import sys

from django.conf import settings
from django.test import SimpleTestCase

LAUNCHER = settings.BASE_DIR / "runner" / "sandbox" / "launch.py"
MARK = "@@OCJP-TRAILER@@"
ADD = "import sys\na, b = map(int, sys.stdin.read().split())\nprint(a + b)\n"  # reads until end-of-file


class LauncherTimeTests(SimpleTestCase):
    def launch(self, code, data, *, time_limit_ms=1000):
        """Send everything the runner service sends, but never close the connection. Returns (stdout, facts)."""
        header = {"mode": "run", "language": "python", "artifact_len": len(code.encode()), "stdin_len": len(data),
                  "time_limit_ms": time_limit_ms, "memory_limit_mb": 128, "output_limit_bytes": 4096}
        with subprocess.Popen([sys.executable, "-I", str(LAUNCHER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as process:
            process.stdin.write(json.dumps(header).encode() + b"\n" + code.encode() + data)
            process.stdin.flush()
            process.wait(timeout=30)  # stdin is still open here
            trailer = next(line for line in process.stderr.read().decode().splitlines() if line.startswith(MARK))
            return process.stdout.read().decode(), json.loads(trailer.removeprefix(MARK))

    def test_a_connection_that_closes_late_does_not_time_the_program_out(self):
        output, facts = self.launch(ADD, b"2 3\n")
        self.assertFalse(facts["timed_out"], facts)
        self.assertEqual((output, facts["exit_code"]), ("5\n", 0))

    def test_the_program_gets_its_whole_input_and_nothing_more(self):
        count = "import sys\nprint(len(sys.stdin.buffer.read()))\n"
        for data in (b"", "é中\n".encode(), b"x" * 1_000_000):  # empty, several bytes per letter, more than a pipe holds
            with self.subTest(size=len(data)):
                output, facts = self.launch(count, data, time_limit_ms=3000)
                self.assertEqual((output, facts["timed_out"]), (f"{len(data)}\n", False))

    def test_a_program_that_ignores_its_input_still_finishes(self):
        output, facts = self.launch("print('done')\n", b"x" * 1_000_000, time_limit_ms=3000)
        self.assertEqual((output, facts["exit_code"], facts["timed_out"]), ("done\n", 0, False))

    def test_a_program_the_machine_kept_waiting_is_not_timed_out(self):
        """The sleep stands for a slow disk or a busy CPU: no CPU time is used, but more than twice the limit passes."""
        output, facts = self.launch("import time\ntime.sleep(3)\nprint(5)\n", b"")
        self.assertEqual((output, facts["timed_out"]), ("5\n", False))
        self.assertLess(facts["cpu_ms"], 1000)

    def test_a_program_that_sleeps_for_long_still_times_out(self):
        _, facts = self.launch("import time\ntime.sleep(20)\n", b"")
        self.assertTrue(facts["timed_out"])
        self.assertLess(facts["wall_ms"], 8000)

    def test_an_endless_loop_is_still_stopped_by_its_cpu_time(self):
        _, facts = self.launch("while True:\n    pass\n", b"")
        self.assertGreater(facts["cpu_ms"], 1000)  # over the limit, which the judge turns into Time Limit Exceeded
        self.assertLess(facts["cpu_ms"], 4000)
