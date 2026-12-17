"""AI test-case assistant: the model proposes inputs only; the reference solution gives the outputs.

Nothing is added to the problem until the teacher approves a suggestion.
"""

import json

from aijudge.models import TestCaseSuggestion
from aijudge.providers import ProviderError, get_provider
from aijudge.service import fill, load_prompt
from problems.models import MAX_CASE_TEXT_CHARS, Problem
from problems.publishing import RunnerUnavailable, get_reference_runner

MAX_SUGGESTIONS = 10


def parse_inputs(raw):
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return []
    items = data.get("inputs") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return []
    parsed = []
    for item in items[:MAX_SUGGESTIONS]:
        if isinstance(item, str):  # small models often return bare strings instead of objects
            item = {"input": item}
        if isinstance(item, dict) and isinstance(item.get("input"), str) and item["input"].strip():
            text = item["input"].replace("\r\n", "\n")
            if len(text) <= MAX_CASE_TEXT_CHARS:
                parsed.append((text if text.endswith("\n") else text + "\n", str(item.get("reason", ""))[:300]))
    return parsed


def create_suggestions(problem_id, user_id, count=5, provider=None, runner=None):
    problem = Problem.objects.get(pk=problem_id)
    provider = provider if provider is not None else get_provider()
    if provider is None:
        return 0
    prompt = fill(load_prompt("suggest_v1"), {
        "count": str(count), "statement": problem.statement, "input_format": problem.input_format or "see statement",
        "constraints": problem.constraints or "none",
    })
    try:
        inputs = parse_inputs(provider.complete(prompt))
    except ProviderError:
        return 0
    if not inputs:
        return 0
    runner = runner or get_reference_runner()
    try:
        results = runner.run_cases(language=problem.reference_language, source=problem.reference_solution,
                                   stdins=[text for text, _ in inputs], time_limit_ms=problem.time_limit_ms,
                                   memory_limit_mb=problem.memory_limit_mb)
    except RunnerUnavailable:
        return 0
    for (text, reason), result in zip(inputs, results, strict=False):
        ok = result.status == "ok"
        TestCaseSuggestion.objects.create(
            problem=problem, requested_by_id=user_id, input_text=text, reason=reason,
            expected_output=result.stdout if ok else "",
            status=TestCaseSuggestion.Status.PENDING if ok else TestCaseSuggestion.Status.FAILED,
        )
    return len(inputs)
