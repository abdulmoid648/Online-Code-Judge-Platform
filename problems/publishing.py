"""Publication gate and the reference-runner contract.

PBL 3.2: before a problem is published, the platform must run the reference solution
against every test case and confirm it passes within the limits.

``get_reference_runner`` returns the sandbox runner client when ``RUNNER_URL`` is configured,
otherwise ``UnavailableRunner``, which executes nothing and makes publishing fail closed.
Code is never executed in the web or worker container. Tests substitute a fake runner that
returns canned results (it does not execute code) to exercise the gate.
"""

from dataclasses import dataclass, field

from django.conf import settings
from django.db import transaction

from judge.runner_client import HttpRunner
from judge.runner_client import RunnerUnavailable as ClientUnavailable
from judge.verdicts import Verdict, execution_verdict
from problems.comparison import compare_output
from problems.models import Problem, TestCase

MIN_PUBLIC_CASES = 2
MIN_HIDDEN_CASES = 8

STATUS_BY_VERDICT = {
    Verdict.INTERNAL_ERROR: "internal_error",
    Verdict.OUTPUT_LIMIT_EXCEEDED: "output_limit",
    Verdict.MEMORY_LIMIT_EXCEEDED: "memory_limit",
    Verdict.TIME_LIMIT_EXCEEDED: "time_limit",
    Verdict.RUNTIME_ERROR: "runtime_error",
}


class RunnerUnavailable(Exception):
    """The sandbox runner is not available, so nothing can be validated."""


@dataclass(frozen=True)
class RunResult:
    """What the runner returns for one execution.

    ``status`` is ``"ok"`` when the program exited normally within limits; any other value
    (compile_error, runtime_error, time_limit, memory_limit, output_limit, internal_error)
    fails validation. ``stdout`` is compared outside the sandbox.
    """

    status: str
    stdout: str = ""
    time_ms: int = 0
    memory_kb: int = 0


class UnavailableRunner:
    def run_cases(self, *, language, source, stdins, time_limit_ms, memory_limit_mb):
        raise RunnerUnavailable(
            "The sandbox runner is not configured, so the reference solution cannot be validated."
        )


class SandboxReferenceRunner:
    """Adapts the sandbox runner's raw facts to ``RunResult`` values for the publication gate."""

    def __init__(self, client=None):
        self.client = client or HttpRunner()

    def run_cases(self, *, language, source, stdins, time_limit_ms, memory_limit_mb):
        try:
            batch = self.client.execute(
                language=language, source=source, stdins=stdins,
                time_limit_ms=time_limit_ms, memory_limit_mb=memory_limit_mb,
            )
        except ClientUnavailable as exc:
            raise RunnerUnavailable(str(exc)) from None
        if batch.compile_internal_error:
            raise RunnerUnavailable("The sandbox runner failed while compiling the reference solution.")
        if not batch.compile_ok:
            return [RunResult(status="compile_error") for _ in stdins]
        results = []
        for facts in batch.runs:
            verdict = execution_verdict(facts, time_limit_ms=time_limit_ms, memory_limit_mb=memory_limit_mb)
            results.append(
                RunResult(
                    status="ok" if verdict is None else STATUS_BY_VERDICT[verdict],
                    stdout=facts.get("stdout") or "",
                    time_ms=facts.get("cpu_ms") or 0,
                    memory_kb=facts.get("memory_kb") or 0,
                )
            )
        return results


def get_reference_runner():
    if settings.RUNNER_URL:
        return SandboxReferenceRunner()
    return UnavailableRunner()


@dataclass
class PublishResult:
    published: bool
    problems: list = field(default_factory=list)
    failed_cases: list = field(default_factory=list)
    case_results: list = field(default_factory=list)


def publication_blockers(problem):
    """Checks that do not need the runner. Returns human-readable reasons."""
    reasons = []
    if problem.status != Problem.Status.DRAFT:
        reasons.append("Only draft problems can be published.")
    if not problem.reference_solution.strip():
        reasons.append("Add a reference solution.")
    public_count = problem.test_cases.filter(visibility=TestCase.Visibility.PUBLIC).count()
    hidden_count = problem.test_cases.filter(visibility=TestCase.Visibility.HIDDEN).count()
    if public_count < MIN_PUBLIC_CASES:
        reasons.append(f"Add at least {MIN_PUBLIC_CASES} public examples (currently {public_count}).")
    if hidden_count < MIN_HIDDEN_CASES:
        reasons.append(f"Add at least {MIN_HIDDEN_CASES} hidden cases (currently {hidden_count}).")
    return reasons


def publish_problem(problem, runner=None, expected_updated_at=None):
    """Validate the reference solution against every case, then publish. Fails closed.

    ``expected_updated_at`` is the problem's ``updated_at`` when validation was requested; if
    the problem changed since then, it is not published.
    """
    blockers = publication_blockers(problem)
    if blockers:
        return PublishResult(published=False, problems=blockers)
    expected_updated_at = expected_updated_at or problem.updated_at
    if problem.updated_at != expected_updated_at:
        return PublishResult(published=False, problems=["The problem changed after validation was requested; try again."])
    runner = runner or get_reference_runner()
    cases = list(problem.test_cases.all())
    try:
        # Only stdin is handed to the runner; the expected output stays in this process.
        results = runner.run_cases(
            language=problem.reference_language,
            source=problem.reference_solution,
            stdins=[case.input_text for case in cases],
            time_limit_ms=problem.time_limit_ms,
            memory_limit_mb=problem.memory_limit_mb,
        )
    except RunnerUnavailable as exc:
        return PublishResult(published=False, problems=[str(exc)])
    if len(results) != len(cases):
        return PublishResult(published=False, problems=["The sandbox runner returned an incomplete result."])
    failed, case_results = [], []
    for case, result in zip(cases, results, strict=True):
        passed = result.status == "ok" and compare_output(
            case.expected_output, result.stdout, problem.comparison_mode, problem.float_tolerance
        )
        if not passed:
            failed.append(case.name)
        case_results.append(
            {
                "case_id": case.pk,
                "name": case.name,
                "visibility": case.visibility,
                "passed": passed,
                "status": result.status if result.status != "ok" else ("ok" if passed else "wrong_answer"),
                "time_ms": result.time_ms,
                "memory_kb": result.memory_kb,
            }
        )
    if failed:
        return PublishResult(
            published=False,
            problems=[f"The reference solution failed {len(failed)} case(s)."],
            failed_cases=failed,
            case_results=case_results,
        )
    with transaction.atomic():
        locked = Problem.objects.select_for_update().get(pk=problem.pk)
        if locked.status != Problem.Status.DRAFT or locked.updated_at != expected_updated_at:
            return PublishResult(
                published=False,
                problems=["The problem changed during validation; try again."],
                case_results=case_results,
            )
        locked.status = Problem.Status.PUBLISHED
        locked.save(update_fields=["status", "updated_at"])
    problem.status = Problem.Status.PUBLISHED
    return PublishResult(published=True, case_results=case_results)
