"""Scoring rules (pure functions, unit tested in submissions.tests_scoring).

Execution score is a fraction from 0 to 1:
- partial: points of passed cases / points of all scored cases;
- all-or-nothing: 1 only if every scored case passed.
Public cases are scored only when the problem's ``score_public_cases`` is set.
"""

from decimal import ROUND_HALF_UP, Decimal

FOUR_PLACES = Decimal("0.0001")


def execution_score(cases, *, scoring_mode, score_public_cases):
    """``cases`` is an iterable of (visibility, points, passed) tuples."""
    scored = [(points, passed) for visibility, points, passed in cases
              if visibility == "hidden" or score_public_cases]
    if not scored:
        return Decimal(0)
    total = sum(points for points, _ in scored)
    if total <= 0:
        return Decimal(0)
    if scoring_mode == "all_or_nothing":
        return Decimal(1) if all(passed for _, passed in scored) else Decimal(0)
    earned = sum(points for points, passed in scored if passed)
    return (Decimal(earned) / Decimal(total)).quantize(FOUR_PLACES, rounding=ROUND_HALF_UP)


TWO_PLACES = Decimal("0.01")


def final_score(*, exec_score, marks, ai_weight_percent=0, ai_score=None):
    """Marks earned: test-case share plus AI share, with the AI weight set by the teacher.

    Returns (score, needs_review). If the AI result is missing while it carries weight, the
    score uses the test cases alone and the submission is flagged for review.
    """
    exec_score = Decimal(exec_score or 0)
    weight = Decimal(ai_weight_percent) / 100
    if weight and ai_score is None:
        return (exec_score * marks).quantize(TWO_PLACES, rounding=ROUND_HALF_UP), True
    ai_fraction = Decimal(ai_score or 0) / 100
    combined = (1 - weight) * exec_score + weight * ai_fraction
    return (combined * marks).quantize(TWO_PLACES, rounding=ROUND_HALF_UP), False


def pick_counted(submissions, policy):
    """The submission that counts for a problem: best score or the last one submitted.

    An Internal Error is a platform fault, so it never counts (unless a teacher set a mark for it).
    """
    finished = [item for item in submissions if item.status == "finished"
                and (getattr(item, "verdict", "") != "IE" or getattr(item, "override_score", None) is not None)]
    if not finished:
        return None
    if policy == "last":
        return max(finished, key=lambda item: (item.created_at, item.pk))
    return max(finished, key=lambda item: (item.effective_score or 0, item.created_at, item.pk))


def wrong_attempts_before(counted, submissions):
    """Finished wrong submissions made before the counted one. Internal Errors are never the student's fault."""
    return sum(1 for item in submissions
               if item.status == "finished" and item.verdict not in ("AC", "IE")
               and (item.created_at, item.pk) < (counted.created_at, counted.pk))


def counted_score(counted, submissions, *, penalty_percent, marks):
    """Marks for a problem: the counted submission's score minus the wrong-attempt penalty, never below 0.

    A teacher's override is the final mark, so no penalty is applied to it.
    """
    if counted is None or counted.effective_score is None:
        return None
    if counted.override_score is not None or not penalty_percent:
        return counted.effective_score
    deduction = Decimal(penalty_percent) * wrong_attempts_before(counted, submissions) * marks / 100
    return max(Decimal(0), counted.effective_score - deduction).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
