"""Languages the platform plans to judge.

The Phase 5 runner must support every language listed here before a problem in that
language can be published. Admin-controlled enabling/disabling of languages (UR-06)
will filter this list; it must never add languages the runner cannot execute.
"""

SUPPORTED_LANGUAGES = (
    ("python", "Python 3"),
    ("cpp", "C++17"),
    ("javascript", "JavaScript (Node.js)"),
)
LANGUAGE_CODES = tuple(code for code, _label in SUPPORTED_LANGUAGES)
