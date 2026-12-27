"""The only way submission data reaches a student.

Everything is built from an explicit allowlist. For hidden cases a student gets the case's
position and verdict, nothing else: no input, expected output, program output, error output,
or timing. Public cases and custom-input runs show their full details, since the student can
already see that input.
"""

from judge.verdicts import Verdict

VERDICT_LABELS = dict(Verdict.choices)


def _case_view(result, public_cases):
    view = {"index": result.position + 1, "visibility": "custom" if result.is_custom else result.visibility,
            "verdict": result.verdict,
            "verdict_label": VERDICT_LABELS.get(result.verdict, "Ran" if result.is_custom else "Not run")}
    # A case counts as public only if it is public *now*: a case later switched to hidden
    # (or deleted) shows nothing beyond its verdict.
    if not result.is_custom and result.test_case_id not in public_cases:
        view["visibility"] = "hidden"
        return view
    view.update({"time_ms": result.time_ms, "memory_kb": result.memory_kb,
                 "stdout": result.stdout_excerpt, "stderr": result.stderr_excerpt})
    if result.is_custom:
        view["input"] = result.submission.custom_input
    else:
        case = public_cases[result.test_case_id]
        view.update({"input": case.input_text, "expected_output": case.expected_output})
    return view


def student_view(submission, *, include_results=True, released=False):
    """``released`` adds score fields once the teacher has released results."""
    data = {
        "id": submission.pk,
        "kind": submission.kind,
        "language": submission.language,
        "status": submission.status,
        "verdict": submission.verdict,
        "verdict_label": VERDICT_LABELS.get(submission.verdict, "Ran" if submission.verdict == "" else ""),
        "passed": submission.passed_count,
        "total": submission.total_count,
        "is_auto": submission.is_auto,
        "created_at": submission.created_at.isoformat(),
    }
    if submission.status != "finished":
        data["verdict_label"] = "Running" if submission.status == "running" else "Queued"
    if include_results and submission.status == "finished":
        data["compile_output"] = submission.compile_output
        public_cases = {case.pk: case for case in submission.problem.test_cases.filter(visibility="public")}
        data["cases"] = [_case_view(result, public_cases) for result in submission.case_results.all()]
    if released:
        data["score_released"] = True
    return data
