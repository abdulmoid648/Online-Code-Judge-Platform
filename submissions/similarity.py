"""Code-similarity check between students' counted submissions in one test.

Code is reduced to a token stream before comparison: comments, whitespace and literal values are
dropped and every identifier becomes ``ID``, so renaming variables or reformatting does not hide a
copy. Keywords and operators are kept, because they carry the structure of the solution.

The result is evidence for a judge to look at, never an automatic penalty.
"""

import difflib
import re
from itertools import combinations

from django.db import transaction

from submissions.models import SimilarityMatch, Submission
from submissions.scoring import pick_counted

DEFAULT_THRESHOLD = 0.8
MAX_CODE_CHARS = 100_000  # longer code is truncated before tokenising, to bound the work per pair

KEYWORDS = {
    "python": {
        "and", "as", "assert", "async", "await", "break", "class", "continue", "def", "del", "elif", "else",
        "except", "finally", "for", "from", "global", "if", "import", "in", "is", "lambda", "nonlocal", "not",
        "or", "pass", "raise", "return", "try", "while", "with", "yield", "True", "False", "None",
    },
    "cpp": {
        "auto", "bool", "break", "case", "char", "class", "const", "continue", "default", "delete", "do",
        "double", "else", "enum", "false", "float", "for", "if", "include", "int", "long", "namespace", "new",
        "nullptr", "return", "short", "signed", "sizeof", "static", "struct", "switch", "template", "this",
        "true", "typedef", "unsigned", "using", "void", "while",
    },
    "javascript": {
        "async", "await", "break", "case", "catch", "class", "const", "continue", "default", "delete", "do",
        "else", "false", "finally", "for", "function", "if", "in", "instanceof", "let", "new", "null", "of",
        "return", "switch", "this", "throw", "true", "try", "typeof", "undefined", "var", "void", "while",
    },
}

_STRINGS = r"\"\"\".*?\"\"\"|'''.*?'''|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`"
_COMMENTS = {"python": r"#[^\n]*", "cpp": r"//[^\n]*|/\*.*?\*/", "javascript": r"//[^\n]*|/\*.*?\*/"}
# Strings and comments are matched in one left-to-right pass, so whichever starts first wins:
# a "/*" inside a string can't start a comment, and a quote inside a comment can't start a string.
_STRIP = {language: re.compile(f"(?P<string>{_STRINGS})|(?P<comment>{comment})", re.DOTALL)
          for language, comment in _COMMENTS.items()}
_TOKEN = re.compile(r"[A-Za-z_]\w*|\d+(?:\.\d+)?|==|!=|<=|>=|\+\+|--|&&|\|\||<<|>>|//|\*\*|->|\S")
MIN_TOKENS = 25  # shorter programs are too generic to compare: independent answers look the same


def _strip(match):
    return " STR " if match.group("string") is not None else " "


def tokenize(code, language):
    """Return the normalised token list for ``code``."""
    code = (code or "")[:MAX_CODE_CHARS]
    code = _STRIP.get(language, _STRIP["cpp"]).sub(_strip, code)
    keywords = KEYWORDS.get(language, set())
    tokens = []
    for token in _TOKEN.findall(code):
        if token == "STR" or token in keywords:
            tokens.append(token)
        elif token[0].isdigit():
            tokens.append("NUM")
        elif token[0].isalpha() or token[0] == "_":
            tokens.append("ID")
        else:
            tokens.append(token)
    return tokens


def similarity(code_a, code_b, language):
    """Similarity from 0 to 1 of two programs in the same language."""
    tokens_a, tokens_b = tokenize(code_a, language), tokenize(code_b, language)
    if len(tokens_a) < MIN_TOKENS or len(tokens_b) < MIN_TOKENS:
        return 0.0  # too short to tell copying from the one obvious solution
    return difflib.SequenceMatcher(None, tokens_a, tokens_b, autojunk=False).ratio()


def counted_submissions(assessment):
    """{problem_id: [counted Submit per student]} using the test's best/last policy."""
    grouped = {}
    submits = (Submission.objects.filter(attempt__assessment=assessment, kind=Submission.Kind.SUBMIT)
               .exclude(code=""))
    for submission in submits:
        grouped.setdefault((submission.problem_id, submission.attempt_id), []).append(submission)
    per_problem = {}
    for (problem_id, _attempt_id), items in grouped.items():
        counted = pick_counted(items, assessment.score_policy)
        if counted is not None:
            per_problem.setdefault(problem_id, []).append(counted)
    return per_problem


def check_assessment(assessment, threshold=DEFAULT_THRESHOLD):
    """Compare every pair of counted submissions per problem; replace the stored matches.

    Only pairs in the same language are compared. Returns the number of matches stored.
    """
    matches = []
    for problem_id, submissions in counted_submissions(assessment).items():
        for first, second in combinations(sorted(submissions, key=lambda s: s.pk), 2):
            if first.language != second.language:
                continue
            score = similarity(first.code, second.code, first.language)
            if score >= threshold:
                matches.append(SimilarityMatch(assessment=assessment, problem_id=problem_id,
                                               submission_a=first, submission_b=second, score=round(score, 4)))
    with transaction.atomic():
        SimilarityMatch.objects.filter(assessment=assessment).delete()
        SimilarityMatch.objects.bulk_create(matches)
    return len(matches)
