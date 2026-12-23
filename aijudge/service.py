"""AI judge: build the prompt (no hidden data, no identity), validate the reply, store the result.

The AI result never replaces the test-case verdict. If the model is off, unreachable or keeps
returning invalid JSON, the submission keeps its verdict, is scored on tests alone, and is
flagged for teacher review when the AI was meant to carry weight.
"""

import json
import re
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.db import transaction

from aijudge.models import AIReview
from aijudge.providers import ProviderError, get_provider
from submissions.models import Submission
from submissions.scoring import final_score

PROMPT_DIR = Path(__file__).resolve().parent / "prompts"
ASSESSMENTS = {"likely_correct", "partially_correct", "likely_incorrect"}
FLAG_NAMES = ("hard_coded", "ignores_constraints", "inefficient", "cheating_attempt")
MAX_ATTEMPTS = 3  # the first call plus two retries
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


class InvalidAIResponse(ValueError):
    pass


def load_prompt(name):
    return (PROMPT_DIR / f"{name}.md").read_text(encoding="utf-8")


def fill(template, values):
    # Plain replacement: the templates contain JSON braces, so str.format would break.
    for key, value in values.items():
        template = template.replace("{" + key + "}", value)
    return template


def execution_summary(submission):
    """Overall outcome plus public-case verdicts only. Hidden case content never appears."""
    public = [result.verdict or "ran" for result in submission.case_results.filter(visibility="public")]
    return (f"overall verdict {submission.verdict or 'none'}, passed {submission.passed_count} of "
            f"{submission.total_count} tests; public example verdicts: {', '.join(public) or 'none'}")


def build_prompt(submission, version=None):
    version = version or settings.AI_JUDGE_PROMPT_VERSION
    problem = submission.problem
    code = EMAIL_RE.sub("[email removed]", submission.code)  # strip identity the student may have typed
    return version, fill(load_prompt(f"judge_{version}"), {
        "statement": problem.statement, "constraints": problem.constraints or "none",
        "marking_notes": problem.marking_notes or "none", "language": submission.language,
        "execution_summary": execution_summary(submission), "code": code,
    })


def validate(raw):
    """Parse and check the model's reply. Returns a clean dict or raises InvalidAIResponse."""
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        match = re.search(r"\{.*\}", raw or "", re.DOTALL)  # some models wrap JSON in prose or fences
        if not match:
            raise InvalidAIResponse("reply is not JSON") from None
        try:
            data = json.loads(match.group(0))
        except ValueError:
            raise InvalidAIResponse("reply is not JSON") from None
    if not isinstance(data, dict):
        raise InvalidAIResponse("reply is not a JSON object")
    if data.get("assessment") not in ASSESSMENTS:
        raise InvalidAIResponse("invalid assessment")
    score = data.get("score")
    if isinstance(score, bool) or not isinstance(score, (int, float)) or not 0 <= score <= 100:
        raise InvalidAIResponse("score must be a number from 0 to 100")
    confidence = data.get("confidence", 0.5)
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
        raise InvalidAIResponse("confidence must be from 0 to 1")
    issues = data.get("issues", [])
    if not isinstance(issues, list) or any(not isinstance(item, str) for item in issues):
        raise InvalidAIResponse("issues must be a list of strings")
    complexity = data.get("complexity") or {}
    if not isinstance(complexity, dict):
        raise InvalidAIResponse("complexity must be an object")
    flags = data.get("flags") or {}
    if not isinstance(flags, dict):
        raise InvalidAIResponse("flags must be an object")
    return {
        "assessment": data["assessment"],
        "score": round(float(score), 2),
        "reasoning": str(data.get("reasoning", ""))[:2000],
        "issues": [item[:300] for item in issues[:20]],
        "complexity": {"time": str(complexity.get("time", ""))[:100], "space": str(complexity.get("space", ""))[:100]},
        "quality_notes": str(data.get("quality_notes", ""))[:1000],
        "confidence": float(confidence),
        "flags": {name: bool(flags.get(name, False)) for name in FLAG_NAMES},
    }


def needs_review(result, submission):
    if any(result["flags"].values()):
        return True
    # Strong disagreement between the AI and the tests.
    if submission.verdict == "AC" and result["assessment"] == "likely_incorrect":
        return True
    return submission.verdict != "AC" and result["assessment"] == "likely_correct" and result["confidence"] >= 0.8


def review_submission(submission_id, provider=None):
    submission = Submission.objects.select_related("problem").get(pk=submission_id)
    review, _ = AIReview.objects.get_or_create(submission=submission)
    provider = provider if provider is not None else get_provider()
    if provider is None:
        review.status = AIReview.Status.DISABLED
        review.save(update_fields=["status", "updated_at"])
        _apply(submission, None)
        return review
    version, prompt = build_prompt(submission)
    review.prompt_version = version
    review.model = getattr(provider, "model", "")
    last_error, raw = "", ""
    for _ in range(MAX_ATTEMPTS):
        review.attempts += 1
        try:
            raw = provider.complete(prompt)
            result = validate(raw)
        except ProviderError as exc:
            last_error = str(exc)
            continue
        except InvalidAIResponse as exc:
            last_error = f"invalid AI reply: {exc}"
            continue
        review.status, review.result, review.raw_response, review.error = AIReview.Status.DONE, result, raw[:20000], ""
        review.save()
        _apply(submission, result)
        return review
    review.status, review.error, review.raw_response = AIReview.Status.UNAVAILABLE, last_error[:300], raw[:20000]
    review.save()
    _apply(submission, None)
    return review


def _apply(submission, result):
    with transaction.atomic():
        locked = Submission.objects.select_for_update().select_related("problem").get(pk=submission.pk)
        locked.ai_score = Decimal(str(result["score"])) if result else None
        if locked.exec_score is not None:
            locked.final_score, missing = final_score(
                exec_score=locked.exec_score, marks=locked.problem.marks,
                ai_weight_percent=locked.problem.ai_weight_percent, ai_score=locked.ai_score,
            )
            locked.needs_review = missing or (result is not None and needs_review(result, locked))
        locked.save(update_fields=["ai_score", "final_score", "needs_review"])
