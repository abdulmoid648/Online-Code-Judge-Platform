"""AI hints during a test: limited per student and test, always logged, never the solution.

The prompt holds only what the student can already see (the statement) and their own code. The
reference solution, marking notes, test cases and the student's identity are never sent, so the
model cannot repeat them. Replies that contain code are refused.
"""

import json
import re
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from aijudge.providers import ProviderError, get_provider
from aijudge.service import EMAIL_RE, fill, load_prompt
from assessments.models import Attempt, Hint
from assessments.services import RuleError, check_code, check_language, require_active
from siteconfig.services import ai_switched_on

PROMPT_VERSION = "hint_v1"
MAX_HINT_CHARS = 600
TRIES = 2
STALE_AFTER = timedelta(minutes=10)  # a hint still pending after this was lost with its worker
# Failed requests are free, but a broken model must not be called without end.
MAX_REQUESTS_PER_HINT = 3
CODE_RE = re.compile(
    r"```|#include\b|\bint main\b|\bdef \w+\s*\(|\bconsole\.log\s*\(|\bprint\s*\(|\bfunction \w*\s*\("
    r"|^\s*(?:for|while|if|elif|else)\b.*[:{]\s*$|[;{}]\s*$",
    re.MULTILINE,
)


def hints_available(assessment):
    return assessment.max_hints > 0 and ai_switched_on()


def counted_hints(attempt):
    """Hints that use up the limit: delivered ones and those still being written."""
    fresh = Q(status=Hint.Status.PENDING, created_at__gte=timezone.now() - STALE_AFTER)
    return attempt.hints.filter(Q(status=Hint.Status.DONE) | fresh)


def hints_left(attempt):
    return max(0, attempt.assessment.max_hints - counted_hints(attempt).count())


def request_hint(attempt, problem, language, code):
    from assessments.tasks import write_hint

    require_active(attempt, problem)
    if not hints_available(attempt.assessment):
        raise RuleError("Hints are not available in this test.", status=403)
    check_language(attempt, language)
    code = check_code(code)
    limit = attempt.assessment.max_hints
    with transaction.atomic():
        # Lock the attempt so two tabs cannot both take the last hint.
        Attempt.objects.select_for_update().get(pk=attempt.pk)
        if counted_hints(attempt).filter(status=Hint.Status.PENDING).exists():
            raise RuleError("Wait for your previous hint.", status=409)
        if hints_left(attempt) == 0:
            raise RuleError(f"You have used all {limit} hints for this test.", status=403)
        if attempt.hints.count() >= limit * MAX_REQUESTS_PER_HINT:
            raise RuleError("Hints are not working right now.", status=429)
        hint = Hint.objects.create(attempt=attempt, problem=problem, language=language, code=code)
        transaction.on_commit(lambda: write_hint.delay(hint.pk))
    return hint


def build_prompt(hint):
    problem = hint.problem
    return fill(load_prompt(PROMPT_VERSION), {
        "statement": problem.statement, "input_format": problem.input_format or "see statement",
        "output_format": problem.output_format or "see statement", "constraints": problem.constraints or "none",
        "language": hint.language, "code": EMAIL_RE.sub("[email removed]", hint.code) or "(nothing written yet)",
    })


def parse_hint(raw):
    """The hint text, or None if the reply is unusable or contains code."""
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return None
    text = data.get("hint") if isinstance(data, dict) else None
    if not isinstance(text, str) or not text.strip() or CODE_RE.search(text):
        return None
    return text.strip()[:MAX_HINT_CHARS]


def generate_hint(hint_id):
    """Ask the model and store the outcome. Safe to run twice: only a pending hint is written."""
    hint = Hint.objects.select_related("problem").get(pk=hint_id)
    if hint.status != Hint.Status.PENDING:
        return hint
    provider, text, raw = get_provider(), None, ""
    if provider is not None and hint.created_at >= timezone.now() - STALE_AFTER:
        hint.model, hint.prompt_version, prompt = provider.model, PROMPT_VERSION, build_prompt(hint)
        for _ in range(TRIES):
            try:
                raw = provider.complete(prompt)
            except ProviderError as exc:
                raw = str(exc)
                continue
            text = parse_hint(raw)
            if text:
                break
    hint.status = Hint.Status.DONE if text else Hint.Status.FAILED
    hint.text, hint.raw_response = text or "", str(raw)[:20000]
    hint.save(update_fields=["status", "text", "raw_response", "model", "prompt_version"])
    return hint


def student_hints(attempt, problem):
    """What the student may see: their own hints for this problem, without the raw reply."""
    stale = timezone.now() - STALE_AFTER
    rows = [{
        "id": hint.pk, "text": hint.text, "created_at": hint.created_at.isoformat(),
        "status": Hint.Status.FAILED if hint.status == Hint.Status.PENDING and hint.created_at < stale else hint.status,
    } for hint in attempt.hints.filter(problem=problem)]
    return {"hints": rows, "left": hints_left(attempt)}
