"""The optional leaderboard: rank students by their released results.

Built from the gradebook, so it uses the same counted submission and score the teacher sees.
"""

from datetime import UTC, datetime

LATEST = datetime.max.replace(tzinfo=UTC)


def leaderboard_visible(assessment):
    """Students see the standings only when the teacher switched them on and released the results."""
    return assessment.show_leaderboard and assessment.results_released_at is not None


def standings(rows):
    """Rank gradebook rows: highest total first, then most problems solved, then whoever reached their
    counted submissions first. Students level on all three share a rank (1, 1, 3)."""
    entries = []
    for attempt, cells, total in rows:
        counted = [cell[1] for cell in cells if cell[1] is not None]
        entries.append({
            "attempt": attempt, "student": attempt.student, "total": total,
            "solved": sum(1 for submission in counted if submission.verdict == "AC"),
            "finished_at": max((submission.created_at for submission in counted), default=None),
        })
    entries.sort(key=lambda entry: (-entry["total"], -entry["solved"], entry["finished_at"] or LATEST,
                                    entry["student"].email))
    previous, rank = None, 0
    for position, entry in enumerate(entries, start=1):
        key = (entry["total"], entry["solved"], entry["finished_at"])
        if key != previous:
            previous, rank = key, position
        entry["rank"] = rank
    return entries


def masked(email):
    """Show other students only the first letter of their address."""
    return f"{email[:1]}***"
