"""Verdict mapping: turns the runner's raw facts about one run into one of the eight verdicts.

Pure functions only, so the rules can be unit tested without a runner. The order matters:
a program killed for writing too much output also exits on a signal, and a program killed
for memory also stops early, so resource verdicts are decided before Runtime Error.
"""

import signal

from django.db import models

from problems.comparison import compare_output

MEMORY_ERROR_MARKERS = ("MemoryError", "std::bad_alloc", "JavaScript heap out of memory")


class Verdict(models.TextChoices):
    ACCEPTED = "AC", "Accepted"
    WRONG_ANSWER = "WA", "Wrong Answer"
    COMPILATION_ERROR = "CE", "Compilation Error"
    RUNTIME_ERROR = "RE", "Runtime Error"
    TIME_LIMIT_EXCEEDED = "TLE", "Time Limit Exceeded"
    MEMORY_LIMIT_EXCEEDED = "MLE", "Memory Limit Exceeded"
    OUTPUT_LIMIT_EXCEEDED = "OLE", "Output Limit Exceeded"
    INTERNAL_ERROR = "IE", "Internal Error"


def execution_verdict(facts, *, time_limit_ms, memory_limit_mb):
    """Return the verdict decided by how the program ran, or None if it ran cleanly.

    ``facts`` is one entry of the runner's ``runs`` list.
    """
    if facts.get("internal_error"):
        return Verdict.INTERNAL_ERROR
    if facts.get("output_truncated"):
        return Verdict.OUTPUT_LIMIT_EXCEEDED
    stderr = facts.get("stderr") or ""
    if (
        facts.get("oom_killed")
        or (facts.get("memory_kb") or 0) > memory_limit_mb * 1024
        or (facts.get("exit_code") not in (0, None) and any(marker in stderr for marker in MEMORY_ERROR_MARKERS))
    ):
        return Verdict.MEMORY_LIMIT_EXCEEDED
    if (
        facts.get("timed_out")
        or (facts.get("cpu_ms") or 0) > time_limit_ms
        or facts.get("signal") == signal.SIGXCPU
    ):
        return Verdict.TIME_LIMIT_EXCEEDED
    if facts.get("signal") is not None or facts.get("exit_code") != 0:
        return Verdict.RUNTIME_ERROR
    return None


def case_verdict(facts, *, expected_output, time_limit_ms, memory_limit_mb, comparison_mode, float_tolerance=None):
    """Full verdict for one test case. Comparison happens here, never inside the sandbox."""
    verdict = execution_verdict(facts, time_limit_ms=time_limit_ms, memory_limit_mb=memory_limit_mb)
    if verdict is not None:
        return verdict
    if compare_output(expected_output, facts.get("stdout") or "", comparison_mode, float_tolerance):
        return Verdict.ACCEPTED
    return Verdict.WRONG_ANSWER


def overall_verdict(case_verdicts):
    """The submission's verdict: Accepted only if every case passed, else the first failure."""
    if not case_verdicts:
        return Verdict.INTERNAL_ERROR
    for verdict in case_verdicts:
        if verdict != Verdict.ACCEPTED:
            return verdict
    return Verdict.ACCEPTED
