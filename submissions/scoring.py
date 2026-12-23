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
