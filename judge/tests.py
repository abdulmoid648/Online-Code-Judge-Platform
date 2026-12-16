import io
import json
import signal
import unittest
import urllib.error
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings

from judge.runner_client import BatchResult, HttpRunner, RunnerUnavailable, _batches
from judge.verdicts import Verdict, case_verdict, execution_verdict, overall_verdict
from problems.models import Problem, ProblemValidation
from problems.models import TestCase as ProblemCase
from problems.publishing import RunnerUnavailable as GateUnavailable
from problems.publishing import SandboxReferenceRunner, publish_problem

LIMITS = {"time_limit_ms": 1000, "memory_limit_mb": 64}


def facts(**overrides):
    base = {
        "stdout": "", "output_truncated": False, "exit_code": 0, "signal": None, "timed_out": False,
        "cpu_ms": 10, "wall_ms": 20, "memory_kb": 10_000, "oom_killed": False, "stderr": "",
        "internal_error": False,
    }
    base.update(overrides)
    return base


class VerdictMappingTests(SimpleTestCase):
    def verdict(self, expected="3\n", **overrides):
        return case_verdict(facts(**overrides), expected_output=expected, comparison_mode="trim", **LIMITS)

    def test_accepted_and_wrong_answer(self):
        self.assertEqual(self.verdict(stdout="3\n"), Verdict.ACCEPTED)
        self.assertEqual(self.verdict(stdout="4\n"), Verdict.WRONG_ANSWER)

    def test_resource_verdicts(self):
        self.assertEqual(self.verdict(timed_out=True, signal=signal.SIGKILL, exit_code=None), Verdict.TIME_LIMIT_EXCEEDED)
        self.assertEqual(self.verdict(signal=signal.SIGXCPU, exit_code=None), Verdict.TIME_LIMIT_EXCEEDED)
        self.assertEqual(self.verdict(cpu_ms=1001, stdout="3\n"), Verdict.TIME_LIMIT_EXCEEDED)
        self.assertEqual(self.verdict(oom_killed=True, signal=signal.SIGKILL, exit_code=None),
                         Verdict.MEMORY_LIMIT_EXCEEDED)
        self.assertEqual(self.verdict(memory_kb=64 * 1024 + 1, stdout="3\n"), Verdict.MEMORY_LIMIT_EXCEEDED)
        self.assertEqual(self.verdict(exit_code=1, stderr="MemoryError"), Verdict.MEMORY_LIMIT_EXCEEDED)
        self.assertEqual(self.verdict(output_truncated=True, signal=signal.SIGKILL, exit_code=None, stdout="3\n"),
                         Verdict.OUTPUT_LIMIT_EXCEEDED)

    def test_runtime_error_for_non_zero_exit_or_signal(self):
        self.assertEqual(self.verdict(exit_code=1, stdout="3\n"), Verdict.RUNTIME_ERROR)
        self.assertEqual(self.verdict(exit_code=None, signal=signal.SIGABRT), Verdict.RUNTIME_ERROR)
        self.assertEqual(self.verdict(exit_code=None, signal=signal.SIGSEGV), Verdict.RUNTIME_ERROR)

    def test_internal_error_wins_and_is_never_blamed_on_the_program(self):
        self.assertEqual(self.verdict(internal_error=True, exit_code=None, stdout="3\n"), Verdict.INTERNAL_ERROR)

    def test_priority_output_limit_before_memory_before_time_before_runtime(self):
        both = {"output_truncated": True, "oom_killed": True, "timed_out": True, "exit_code": 1}
        self.assertEqual(execution_verdict(facts(**both), **LIMITS), Verdict.OUTPUT_LIMIT_EXCEEDED)
        both.pop("output_truncated")
        self.assertEqual(execution_verdict(facts(**both), **LIMITS), Verdict.MEMORY_LIMIT_EXCEEDED)
        both.pop("oom_killed")
        self.assertEqual(execution_verdict(facts(**both), **LIMITS), Verdict.TIME_LIMIT_EXCEEDED)
        both.pop("timed_out")
        self.assertEqual(execution_verdict(facts(**both), **LIMITS), Verdict.RUNTIME_ERROR)

    def test_comparison_mode_is_respected(self):
        self.assertEqual(
            case_verdict(facts(stdout="3"), expected_output="3\n", comparison_mode="exact", **LIMITS),
            Verdict.WRONG_ANSWER,
        )
        self.assertEqual(
            case_verdict(facts(stdout="1.0000001"), expected_output="1", comparison_mode="float",
                         float_tolerance="0.001", **LIMITS),
            Verdict.ACCEPTED,
        )

    def test_overall_verdict(self):
        self.assertEqual(overall_verdict([Verdict.ACCEPTED, Verdict.ACCEPTED]), Verdict.ACCEPTED)
        self.assertEqual(overall_verdict([Verdict.ACCEPTED, Verdict.WRONG_ANSWER, Verdict.TIME_LIMIT_EXCEEDED]),
                         Verdict.WRONG_ANSWER)
        self.assertEqual(overall_verdict([]), Verdict.INTERNAL_ERROR)


def fake_response(payload):
    return io.BytesIO(json.dumps(payload).encode())  # BytesIO is its own context manager


class RunnerClientTests(SimpleTestCase):
    def runner(self):
        return HttpRunner(url="http://runner:8080", token="t" * 40, timeout=5)

    def test_request_carries_token_and_stdin_but_no_expected_output(self):
        with mock.patch("urllib.request.urlopen", return_value=fake_response(
            {"compile": {"ok": True, "output": ""}, "runs": [facts(stdout="3\n")]}
        )) as urlopen:
            result = self.runner().execute(language="python", source="print(3)", stdins=["1 2"], **LIMITS)
        request = urlopen.call_args.args[0]
        self.assertEqual(request.get_header("Authorization"), "Bearer " + "t" * 40)
        body = json.loads(request.data)
        self.assertEqual(set(body), {"language", "source", "stdins", "time_limit_ms", "memory_limit_mb"})
        self.assertEqual(body["stdins"], ["1 2"])
        self.assertTrue(result.compile_ok)
        self.assertEqual(result.runs[0]["stdout"], "3\n")

    def test_compile_failure_stops_further_batches(self):
        with mock.patch("urllib.request.urlopen", return_value=fake_response(
            {"compile": {"ok": False, "output": "SyntaxError"}, "runs": []}
        )) as urlopen:
            result = self.runner().execute(language="python", source="(", stdins=["1"] * 250, **LIMITS)
        self.assertFalse(result.compile_ok)
        self.assertEqual(result.compile_output, "SyntaxError")
        self.assertEqual(urlopen.call_count, 1)

    def test_transport_and_http_errors_become_runner_unavailable_without_body(self):
        errors = [
            urllib.error.URLError("refused"),
            urllib.error.HTTPError("http://runner:8080/execute", 500, "boom", {}, io.BytesIO(b"secret-input")),
            TimeoutError(),
        ]
        for error in errors:
            with self.subTest(error=type(error).__name__), mock.patch("urllib.request.urlopen", side_effect=error):
                with self.assertRaises(RunnerUnavailable) as caught:
                    self.runner().execute(language="python", source="x", stdins=["1"], **LIMITS)
                self.assertNotIn("secret-input", str(caught.exception))

    def test_malformed_or_short_responses_are_rejected(self):
        for payload in ({"unexpected": 1}, {"compile": {"ok": True}, "runs": []}):
            with (
                self.subTest(payload=payload),
                mock.patch("urllib.request.urlopen", return_value=fake_response(payload)),
                self.assertRaises(RunnerUnavailable),
            ):
                self.runner().execute(language="python", source="x", stdins=["1"], **LIMITS)

    def test_large_case_sets_are_split_into_batches(self):
        batches = list(_batches(["x"] * 250))
        self.assertEqual([len(batch) for batch in batches], [100, 100, 50])
        big = "y" * (5 * 1024 * 1024)
        self.assertEqual([len(batch) for batch in _batches([big, big, "z"])], [1, 2])


class SandboxReferenceRunnerTests(SimpleTestCase):
    def test_maps_facts_to_gate_statuses(self):
        client = mock.Mock()
        client.execute.return_value = BatchResult(compile_ok=True, runs=[
            facts(stdout="ok"), facts(timed_out=True, exit_code=None, signal=9), facts(exit_code=1),
            facts(output_truncated=True), facts(oom_killed=True), facts(internal_error=True),
        ])
        results = SandboxReferenceRunner(client).run_cases(
            language="python", source="x", stdins=["1"] * 6, **LIMITS
        )
        self.assertEqual(
            [result.status for result in results],
            ["ok", "time_limit", "runtime_error", "output_limit", "memory_limit", "internal_error"],
        )

    def test_compile_errors_and_runner_faults(self):
        client = mock.Mock()
        client.execute.return_value = BatchResult(compile_ok=False, compile_output="bad")
        results = SandboxReferenceRunner(client).run_cases(language="cpp", source="x", stdins=["1", "2"], **LIMITS)
        self.assertEqual([result.status for result in results], ["compile_error", "compile_error"])
        client.execute.return_value = BatchResult(compile_ok=False, compile_internal_error=True)
        with self.assertRaises(GateUnavailable):
            SandboxReferenceRunner(client).run_cases(language="cpp", source="x", stdins=["1"], **LIMITS)
        client.execute.side_effect = RunnerUnavailable("down")
        with self.assertRaises(GateUnavailable):
            SandboxReferenceRunner(client).run_cases(language="cpp", source="x", stdins=["1"], **LIMITS)


def runner_reachable():
    from django.conf import settings

    return bool(settings.RUNNER_URL) and HttpRunner(timeout=5).healthy()


class RealRunnerPublishTests(TestCase):
    """Publishes through the real sandbox runner. Skipped when no runner is reachable."""

    @classmethod
    def setUpClass(cls):
        if not runner_reachable():  # checked first, so no class-level transaction is left open
            raise unittest.SkipTest("sandbox runner not reachable")
        super().setUpClass()

    def make_problem(self, language, solution):
        teacher = get_user_model().objects.create_user(
            email=f"t-{language}@example.com", password="Strong-Password-473!", role="teacher", email_verified=True
        )
        problem = Problem.objects.create(
            title=f"Sum {language}", statement="Add two numbers.", created_by=teacher,
            reference_language=language, reference_solution=solution, time_limit_ms=2000, memory_limit_mb=128,
        )
        for index in range(10):
            ProblemCase.objects.create(
                problem=problem, name=f"case {index}", input_text=f"{index} {index * 7}\n",
                expected_output=f"{index * 8}\n", position=index,
                visibility=ProblemCase.Visibility.PUBLIC if index < 2 else ProblemCase.Visibility.HIDDEN,
            )
        return problem

    def test_reference_solutions_publish_in_three_languages(self):
        solutions = {
            "python": "a, b = map(int, input().split())\nprint(a + b)\n",
            "cpp": "#include <iostream>\nint main(){long long a,b;std::cin>>a>>b;std::cout<<a+b<<\"\\n\";}\n",
            "javascript": "const [a,b]=require('fs').readFileSync(0,'utf8').trim().split(/\\s+/).map(Number);"
                          "console.log(a+b);\n",
        }
        for language, solution in solutions.items():
            with self.subTest(language=language):
                problem = self.make_problem(language, solution)
                result = publish_problem(problem)
                self.assertTrue(result.published, result.problems)
                self.assertEqual(len(result.case_results), 10)

    def test_wrong_reference_solution_is_not_published(self):
        problem = self.make_problem("python", "a, b = map(int, input().split())\nprint(a - b)\n")
        result = publish_problem(problem)
        self.assertFalse(result.published)
        self.assertEqual(len(result.failed_cases), 9)  # 0 - 0 happens to equal 0 + 0
        problem.refresh_from_db()
        self.assertEqual(problem.status, Problem.Status.DRAFT)

    @override_settings(RUNNER_TIMEOUT_S=120)
    def test_view_validates_through_the_task(self):
        problem = self.make_problem("python", "a, b = map(int, input().split())\nprint(a + b)\n")
        self.client.force_login(problem.created_by)
        self.client.post(f"/problems/{problem.pk}/publish/")
        validation = ProblemValidation.objects.get(problem=problem)
        self.assertEqual(validation.status, ProblemValidation.Status.PASSED, validation.messages)
