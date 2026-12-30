"""Teacher reports built from the gradebook: the results CSV and the per-test and per-problem analytics."""

from collections import Counter
from decimal import Decimal

from judge.verdicts import Verdict
from submissions.models import Submission

VERDICT_LABELS = dict(Verdict.choices)
# A spreadsheet runs a cell that starts with one of these as a formula (CSV injection).
FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")
BUCKETS = 10  # score distribution in steps of 10% of the marks


def safe_cell(value):
    """Text for one CSV cell, with anything a spreadsheet would run as a formula made inert."""
    if value is None:
        return ""
    if isinstance(value, (int, Decimal)):
        return str(value)
    text = str(value)
    return f"'{text}" if text.startswith(FORMULA_STARTS) else text


def results_csv_rows(problems, rows):
    """Header and one row per student: email, each problem's counted score and verdict, and the total."""
    header = ["Student"]
    for problem in problems:
        header += [f"{problem.title} score ({problem.marks})", f"{problem.title} verdict"]
    yield [safe_cell(cell) for cell in [*header, "Total"]]
    for attempt, cells, total in rows:
        line = [attempt.student.email]
        for _, counted in cells:
            line += [counted.effective_score if counted else "", counted.verdict if counted else ""]
        yield [safe_cell(cell) for cell in [*line, total]]


def _percent(part, whole):
    return round(100 * part / whole) if whole else 0


def distribution(scores, maximum):
    """Counts of scores in ten bands of 10% of the maximum; a full score goes in the top band."""
    counts = [0] * BUCKETS
    for score in scores:
        band = min(BUCKETS - 1, int(Decimal(score) * BUCKETS / maximum)) if maximum else 0
        counts[max(band, 0)] += 1
    largest = max(counts, default=0)
    return [{"label": f"{10 * band}-{10 * band + 10}%", "count": count, "width": _percent(count, largest)}
            for band, count in enumerate(counts)]


def _verdicts(counter, limit=None):
    total = sum(counter.values())
    return [{"code": code, "label": VERDICT_LABELS.get(code, code), "count": count, "percent": _percent(count, total)}
            for code, count in sorted(counter.items(), key=lambda item: (-item[1], item[0]))[:limit]]


def analytics(assessment, problems, rows):
    """Acceptance rate, average score, score distribution and most common verdicts, per test and per problem.

    Scores come from each student's counted submission, as on the results page. Verdict counts and the
    acceptance rate cover every judged submission (not runs; internal errors are left out, as they are
    platform faults, not the student's)."""
    judged = (Submission.objects.filter(attempt__assessment=assessment, kind=Submission.Kind.SUBMIT,
                                        status=Submission.Status.FINISHED)
              .exclude(verdict__in=("", Verdict.INTERNAL_ERROR)).values_list("problem_id", "verdict"))
    by_problem = {problem.pk: Counter() for problem in problems}
    for problem_id, verdict in judged:
        if problem_id in by_problem:
            by_problem[problem_id][verdict] += 1
    all_verdicts = sum(by_problem.values(), Counter())
    max_total = sum(problem.marks for problem in problems)
    totals = [total for _, _, total in rows]
    students = len(rows)

    per_problem = []
    for index, problem in enumerate(problems):
        counted = [cells[index][1] for _, cells, _ in rows]
        # A student with nothing counted for this problem scores 0, as on the results page.
        scores = [(submission.effective_score or 0) if submission else 0 for submission in counted]
        solved = sum(1 for _, cells, _ in rows if cells[index][1] is not None and cells[index][1].verdict == "AC")
        verdicts = by_problem[problem.pk]
        submitted = sum(verdicts.values())
        per_problem.append({
            "problem": problem, "submissions": submitted,
            "students_tried": sum(1 for submission in counted if submission is not None),
            "acceptance_rate": _percent(verdicts["AC"], submitted), "solved_rate": _percent(solved, students),
            "average": _average(scores, students), "distribution": distribution(scores, problem.marks),
            "verdicts": _verdicts(verdicts, 3),
        })
    return {
        "students": students, "max_total": max_total, "average": _average(totals, students),
        "submissions": sum(all_verdicts.values()),
        "acceptance_rate": _percent(all_verdicts["AC"], sum(all_verdicts.values())),
        "distribution": distribution(totals, max_total), "verdicts": _verdicts(all_verdicts),
        "problems": per_problem,
    }


def _average(scores, students):
    """Average over every student who took the test: a student who sent nothing scores 0."""
    if not students:
        return None
    return (sum((Decimal(score) for score in scores), Decimal(0)) / students).quantize(Decimal("0.01"))
