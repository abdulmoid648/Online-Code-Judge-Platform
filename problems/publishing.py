"""Publication gate and the reference-runner contract.

PBL 3.2: before a problem is published, the platform must run the reference solution
against every test case and confirm it passes within the limits.

The real sandbox runner arrives in Phase 5. Until then ``get_reference_runner`` returns
``UnavailableRunner``, which executes nothing and makes every publish attempt fail closed.
Never replace it with in-process execution in the web or worker container. Tests substitute
a fake runner that returns canned results (it does not execute code) to exercise the gate.
"""

from dataclasses import dataclass, field

from django.db import transaction

from problems.comparison import compare_output
from problems.models import Problem, TestCase

MIN_PUBLIC_CASES = 2
MIN_HIDDEN_CASES = 8


class RunnerUnavailable(Exception):
    """The sandbox runner is not available, so nothing can be validated."""


@dataclass(frozen=True)
class RunResult:
    """What the Phase 5 runner must return for one execution.

    ``status`` is ``"ok"`` when the program exited normally within limits; any other value
    (compile_error, runtime_error, time_limit, memory_limit, output_limit, internal_error)
    fails validation. ``stdout`` is compared outside the sandbox.
    """

    status: str
    stdout: str = ""
    time_ms: int = 0
    memory_kb: int = 0


class UnavailableRunner:
    def run(self, *, language, source, stdin, time_limit_ms, memory_limit_mb):
        raise RunnerUnavailable(
            "The sandbox runner is not available yet (Phase 5), so the reference solution cannot be validated."
        )


def get_reference_runner():
    return UnavailableRunner()


@dataclass
class PublishResult:
    published: bool
    problems: list = field(default_factory=list)
    failed_cases: list = field(default_factory=list)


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


def publish_problem(problem, runner=None):
    """Validate the reference solution against every case, then publish. Fails closed."""
    blockers = publication_blockers(problem)
    if blockers:
        return PublishResult(published=False, problems=blockers)
    runner = runner or get_reference_runner()
    failed = []
    try:
        for case in problem.test_cases.all():
            # Only stdin is handed to the runner; the expected output stays in this process.
            result = runner.run(
                language=problem.reference_language,
                source=problem.reference_solution,
                stdin=case.input_text,
                time_limit_ms=problem.time_limit_ms,
                memory_limit_mb=problem.memory_limit_mb,
            )
            if result.status != "ok" or not compare_output(
                case.expected_output, result.stdout, problem.comparison_mode, problem.float_tolerance
            ):
                failed.append(case.name)
    except RunnerUnavailable as exc:
        return PublishResult(published=False, problems=[str(exc)])
    if failed:
        return PublishResult(
            published=False,
            problems=[f"The reference solution failed {len(failed)} case(s)."],
            failed_cases=failed,
        )
    with transaction.atomic():
        locked = Problem.objects.select_for_update().get(pk=problem.pk)
        if locked.status != Problem.Status.DRAFT or locked.updated_at != problem.updated_at:
            return PublishResult(published=False, problems=["The problem changed during validation; try again."])
        locked.status = Problem.Status.PUBLISHED
        locked.save(update_fields=["status", "updated_at"])
    problem.status = Problem.Status.PUBLISHED
    return PublishResult(published=True)
