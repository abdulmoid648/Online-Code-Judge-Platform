"""The v4 judge prompt: few-shot examples (PBL 3.6.6) that show the model the exact reply format and each flag."""

import json
import os
import re
import subprocess
import sys

from django.conf import settings
from django.test import SimpleTestCase

from aijudge.service import load_prompt, validate

EXAMPLE_RE = re.compile(r"^Example [A-D]\..*\n(\{.*\})$", re.MULTILINE)


class FewShotPromptTests(SimpleTestCase):
    def setUp(self):
        self.template = load_prompt("judge_v4")
        self.examples = [json.loads(raw) for raw in EXAMPLE_RE.findall(self.template)]

    def test_v4_is_the_default(self):
        # Checked in a fresh process without the variable, so a local .env that still says v3 does not matter.
        env = {key: value for key, value in os.environ.items() if key != "AI_JUDGE_PROMPT_VERSION"}
        script = "import django; django.setup(); from django.conf import settings; print(settings.AI_JUDGE_PROMPT_VERSION)"
        result = subprocess.run([sys.executable, "-c", script], env=env | {"DJANGO_SETTINGS_MODULE": "config.settings"},
                                cwd=settings.BASE_DIR, capture_output=True, text=True, timeout=60, check=True)
        self.assertEqual(result.stdout.strip(), "v4")

    def test_there_are_four_examples_and_each_passes_the_strict_validator(self):
        self.assertEqual(len(self.examples), 4)
        for example in self.examples:
            with self.subTest(example=example["assessment"]):
                cleaned = validate(json.dumps(example))  # raises InvalidAIResponse if the example is malformed
                self.assertEqual(cleaned["assessment"], example["assessment"])

    def test_the_examples_cover_every_assessment_and_every_flag(self):
        self.assertEqual({example["assessment"] for example in self.examples},
                         {"likely_correct", "partially_correct", "likely_incorrect"})
        for flag in ("hard_coded", "ignores_constraints", "inefficient", "cheating_attempt"):
            with self.subTest(flag=flag):
                self.assertTrue(any(example["flags"][flag] for example in self.examples))
        # A correct solution with nothing wrong shows that the flags are not always raised.
        self.assertTrue(any(not any(example["flags"].values()) for example in self.examples))

    def test_the_examples_come_before_the_real_submission_and_use_another_problem(self):
        self.assertLess(self.template.index("Example D."), self.template.index("{statement}"))
        self.assertLess(self.template.index("{statement}"), self.template.index("<<<CODE"))
        self.assertIn("different problem", self.template)

    def test_the_examples_hold_no_placeholders_that_student_text_could_fill(self):
        examples_part = self.template[:self.template.index("Now judge the real submission.")]
        for placeholder in ("{statement}", "{constraints}", "{marking_notes}", "{language}",
                            "{execution_summary}", "{code}"):
            self.assertNotIn(placeholder, examples_part)

    def test_older_versions_still_load_for_comparison(self):
        for version in ("judge_v1", "judge_v2", "judge_v3"):
            self.assertIn("{code}", load_prompt(version))
