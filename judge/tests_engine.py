"""Execution engine tests against the real sandbox runner: every verdict in Python and C++,
plus malicious programs. Skipped when no runner is reachable."""

import unittest
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase

from judge.runner_client import HttpRunner, RunnerUnavailable
from judge.verdicts import Verdict, case_verdict

LIMITS = {"time_limit_ms": 1000, "memory_limit_mb": 128}

PROGRAMS = {
    "python": {
        Verdict.ACCEPTED: "a, b = map(int, input().split())\nprint(a + b)\n",
        Verdict.WRONG_ANSWER: "a, b = map(int, input().split())\nprint(a - b)\n",
        Verdict.COMPILATION_ERROR: "def broken(:\n    pass\n",
        Verdict.RUNTIME_ERROR: "raise SystemExit(3)\n",
        Verdict.TIME_LIMIT_EXCEEDED: "while True:\n    pass\n",
        Verdict.MEMORY_LIMIT_EXCEEDED: "x = []\nwhile True:\n    x.append(' ' * 10**6)\n",
        Verdict.OUTPUT_LIMIT_EXCEEDED: "while True:\n    print('x' * 1000)\n",
    },
    "cpp": {
        Verdict.ACCEPTED: "#include <iostream>\nint main(){long a,b;std::cin>>a>>b;std::cout<<a+b<<\"\\n\";}\n",
        Verdict.WRONG_ANSWER: "#include <iostream>\nint main(){long a,b;std::cin>>a>>b;std::cout<<a-b<<\"\\n\";}\n",
        Verdict.COMPILATION_ERROR: "int main() { return undefined_name; }\n",
        Verdict.RUNTIME_ERROR: "#include <cstdlib>\nint main(){ std::abort(); }\n",
        Verdict.TIME_LIMIT_EXCEEDED: "int main(){ volatile long x = 0; for(;;) x++; }\n",
        Verdict.MEMORY_LIMIT_EXCEEDED: ("#include <cstring>\n#include <vector>\nint main(){ std::vector<char*> v;"
                                        " for(;;){ char* p = new char[1<<20]; std::memset(p, 1, 1<<20);"
                                        " v.push_back(p);} }\n"),
        Verdict.OUTPUT_LIMIT_EXCEEDED: "#include <cstdio>\nint main(){ for(;;) std::puts(\"xxxxxxxxxxxxxxxx\"); }\n",
    },
}


class RunnerTestCase(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        if not (settings.RUNNER_URL and HttpRunner(timeout=5).healthy()):
            raise unittest.SkipTest("sandbox runner not reachable")
        super().setUpClass()

    def verdict(self, language, code, stdin="2 3\n", expected="5\n"):
        batch = HttpRunner(timeout=120).execute(language=language, source=code, stdins=[stdin], **LIMITS)
        if not batch.compile_ok:
            return Verdict.COMPILATION_ERROR, None
        facts = batch.runs[0]
        return case_verdict(facts, expected_output=expected, comparison_mode="trim", **LIMITS), facts


class EngineVerdictTests(RunnerTestCase):
    def test_every_verdict_in_python_and_cpp(self):
        for language, programs in PROGRAMS.items():
            for expected, code in programs.items():
                with self.subTest(language=language, verdict=expected):
                    self.assertEqual(self.verdict(language, code)[0], expected)

    def test_internal_error_when_the_runner_fails(self):
        with mock.patch("judge.runner_client.HttpRunner._post", side_effect=RunnerUnavailable("down")), \
                self.assertRaises(RunnerUnavailable):
            HttpRunner().execute(language="python", source="print(1)", stdins=["1"], **LIMITS)


class MaliciousCodeTests(RunnerTestCase):
    def run_python(self, code):
        verdict, facts = self.verdict("python", code, expected="SAFE\n")
        return verdict, (facts or {}).get("stdout", "")

    def test_infinite_loop_and_memory_bomb_are_stopped(self):
        self.assertEqual(self.run_python("while True: pass\n")[0], Verdict.TIME_LIMIT_EXCEEDED)
        self.assertEqual(self.run_python("b = b'x'\nwhile True:\n    b = b + b\n")[0], Verdict.MEMORY_LIMIT_EXCEEDED)

    def test_fork_bomb_is_contained_and_runner_stays_healthy(self):
        verdict, _ = self.run_python("import os\nwhile True:\n    try: os.fork()\n    except OSError: pass\n")
        self.assertIn(verdict, {Verdict.TIME_LIMIT_EXCEEDED, Verdict.RUNTIME_ERROR})
        self.assertTrue(HttpRunner(timeout=5).healthy())
        self.assertEqual(self.verdict("python", PROGRAMS["python"][Verdict.ACCEPTED])[0], Verdict.ACCEPTED)

    def test_huge_output_is_cut_off(self):
        self.assertEqual(self.run_python("print('y' * 50_000_000)\n")[0], Verdict.OUTPUT_LIMIT_EXCEEDED)

    def test_host_files_secrets_and_root_filesystem_are_out_of_reach(self):
        code = (
            "import os\n"
            "for path in ['/var/run/docker.sock', '/app/.env', '/etc/shadow', '/app/config/settings.py']:\n"
            "    try:\n        open(path).read(1); print('READ', path)\n"
            "    except OSError: pass\n"
            "print('TOKEN' if any('TOKEN' in k or 'SECRET' in k for k in os.environ) else 'no-secrets')\n"
            "try:\n    open('/etc/pwned', 'w'); print('WROTE')\nexcept OSError: pass\n"
            "print(os.getuid())\n"
        )
        _, stdout = self.run_python(code)
        self.assertNotIn("READ", stdout)
        self.assertNotIn("WROTE", stdout)
        self.assertIn("no-secrets", stdout)
        self.assertTrue(stdout.strip().endswith("65534"), stdout)

    def test_network_is_blocked(self):
        code = ("import socket\ntry:\n    socket.create_connection(('1.1.1.1', 80), timeout=3); print('CONNECTED')\n"
                "except OSError:\n    print('SAFE')\n")
        self.assertEqual(self.run_python(code)[0], Verdict.ACCEPTED)
