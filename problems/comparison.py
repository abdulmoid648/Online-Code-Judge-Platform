"""Output comparison. Runs in the trusted judge process, never inside the execution sandbox.

Rules (all modes first convert CRLF/CR line endings to LF):

* exact  - the normalized texts must be identical.
* trim   - (default) trailing spaces/tabs on every line and trailing blank lines are ignored;
           leading whitespace and blank lines between content still matter.
* tokens - outputs are split on any whitespace and the token lists must be identical.
* float  - like tokens, but tokens that are plain decimal numbers (``-1``, ``2.50``, ``.5``,
           ``1e-9``) on both sides match when their absolute difference is within the
           tolerance. Every other token, including ``nan``/``inf``, is compared as exact text.
"""

import re
from decimal import Decimal, DecimalException, InvalidOperation

from problems.models import Problem, normalize_newlines

_DECIMAL_TOKEN = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")


def _trim_lines(text):
    lines = [line.rstrip() for line in normalize_newlines(text).split("\n")]
    while lines and not lines[-1]:
        lines.pop()
    return lines


def _as_decimal(token):
    if not _DECIMAL_TOKEN.fullmatch(token):
        return None
    try:
        return Decimal(token)
    except InvalidOperation:
        return None


def _parse_tolerance(tolerance):
    try:
        value = Decimal(str(tolerance))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("Tolerance must be a valid decimal number") from exc
    if not value.is_finite() or value < 0:
        raise ValueError("Tolerance must be a finite, non-negative decimal number")
    return value


def compare_output(expected, actual, mode=Problem.ComparisonMode.TRIM, tolerance=Decimal("0.000001")):
    """Return True when ``actual`` output is accepted for ``expected`` under ``mode``."""
    if mode == Problem.ComparisonMode.EXACT:
        return normalize_newlines(expected) == normalize_newlines(actual)
    if mode == Problem.ComparisonMode.TRIM:
        return _trim_lines(expected) == _trim_lines(actual)
    if mode not in {Problem.ComparisonMode.TOKENS, Problem.ComparisonMode.FLOAT}:
        raise ValueError(f"Unsupported comparison mode: {mode}")

    max_difference = _parse_tolerance(tolerance) if mode == Problem.ComparisonMode.FLOAT else None
    expected_tokens = expected.split()
    actual_tokens = actual.split()
    if len(expected_tokens) != len(actual_tokens):
        return False
    if mode == Problem.ComparisonMode.TOKENS:
        return expected_tokens == actual_tokens

    for expected_token, actual_token in zip(expected_tokens, actual_tokens):
        if expected_token == actual_token:
            continue
        expected_number = _as_decimal(expected_token)
        actual_number = _as_decimal(actual_token)
        if expected_number is None or actual_number is None:
            return False
        try:
            if abs(expected_number - actual_number) > max_difference:
                return False
        except DecimalException:
            # Extreme exponents from untrusted output overflow the decimal context: reject, never crash.
            return False
    return True
