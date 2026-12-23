import csv
import io
import json
import zipfile
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from accounts.models import AuditEvent
from problems.comparison import compare_output
from problems.models import Problem, ProblemValidation
from problems.models import TestCase as ProblemCase
from problems.publishing import RunResult, publish_problem

User = get_user_model()
PASSWORD = "Strong-Password-473!"
HIDDEN_INPUT = "hidden-input-7f3a"
HIDDEN_OUTPUT = "hidden-output-91c2"


class FakeRunner:
    """Test double for the runner's batch contract. Returns canned results; executes nothing."""

    def __init__(self, results=None, default_output=None):
        self.results = results or {}
        self.default_output = default_output
        self.calls = []

    def run_cases(self, **kwargs):
        self.calls.append(kwargs)
        return [
            self.results[stdin] if stdin in self.results else RunResult(status="ok", stdout=self.default_output(stdin))
            for stdin in kwargs["stdins"]
        ]


def answer_for(stdin):
    return stdin.replace("in", "out")


class ProblemTestMixin:
    def setUp(self):
        self.teacher = User.objects.create_user(
            email="teacher@example.com", password=PASSWORD, role=User.Role.TEACHER, email_verified=True
        )
        self.other_teacher = User.objects.create_user(
            email="other@example.com", password=PASSWORD, role=User.Role.TEACHER, email_verified=True
        )
        self.student = User.objects.create_user(
            email="student@example.com", password=PASSWORD, role=User.Role.STUDENT, email_verified=True
        )
        self.admin = User.objects.create_superuser(email="admin@example.com", password=PASSWORD)

    def create_problem(self, owner=None, **overrides):
        values = {
            "title": "Sum two numbers",
            "statement": "Read two integers and print their sum.",
            "created_by": owner or self.teacher,
        }
        values.update(overrides)
        return Problem.objects.create(**values)

    def add_case(self, problem, name, input_text, expected_output, visibility=ProblemCase.Visibility.HIDDEN):
        position = problem.test_cases.count()
        return ProblemCase.objects.create(
            problem=problem,
            name=name,
            input_text=input_text,
            expected_output=expected_output,
            visibility=visibility,
            position=position,
        )

    def make_publishable(self, problem, public=2, hidden=8):
        problem.reference_solution = "print(input().replace('in', 'out'))"
        problem.save()
        for index in range(public):
            self.add_case(problem, f"public {index}", f"in-p{index}", f"out-p{index}", ProblemCase.Visibility.PUBLIC)
        for index in range(hidden):
            self.add_case(problem, f"hidden {index}", f"in-h{index}", f"out-h{index}")
        return problem

    def url(self, name, problem=None, case=None):
        kwargs = {}
        if problem is not None:
            kwargs["pk"] = problem.pk
        if case is not None:
            kwargs["case_pk"] = case.pk
        return reverse(f"problems:{name}", kwargs=kwargs)

    def upload(self, problem, filename, data):
        return self.client.post(self.url("case_import", problem), {"file": SimpleUploadedFile(filename, data)})


class ProblemAuthoringTests(ProblemTestMixin, TestCase):
    def valid_problem_data(self, **overrides):
        data = {
            "title": "Pair sums",
            "statement": "Find the sum.",
            "input_format": "Two integers.",
            "output_format": "One integer.",
            "constraints": "-100 <= n <= 100",
            "difficulty": Problem.Difficulty.EASY,
            "tags": "arrays, math, arrays",
            "time_limit_ms": 1500,
            "memory_limit_mb": 128,
            "marks": 20,
            "starter_python": "# write solution\n",
            "starter_cpp": "",
            "starter_javascript": "",
            "reference_language": "python",
            "reference_solution": "print(sum(map(int, input().split())))",
            "comparison_mode": Problem.ComparisonMode.TOKENS,
            "float_tolerance": "0.00000100",
            "score_public_cases": "on",
            "ai_weight_percent": 20,
            "marking_notes": "",
        }
        data.update(overrides)
        return data

    def test_teacher_creates_problem_draft_with_metadata(self):
        self.client.force_login(self.teacher)
        response = self.client.post(reverse("problems:create"), self.valid_problem_data())

        problem = Problem.objects.get(title="Pair sums")
        self.assertRedirects(response, self.url("detail", problem))
        self.assertEqual(problem.created_by, self.teacher)
        self.assertEqual(problem.status, Problem.Status.DRAFT)
        self.assertEqual(problem.tags, ["arrays", "math"])
        self.assertEqual(problem.starter_code, {"python": "# write solution\n"})
        self.assertEqual(problem.comparison_mode, Problem.ComparisonMode.TOKENS)
        self.assertTrue(problem.score_public_cases)
        self.assertTrue(AuditEvent.objects.filter(action="problem_created", target_id=str(problem.pk)).exists())

    def test_create_form_renders_empty_tags_and_accepts_no_starter_code(self):
        self.client.force_login(self.teacher)
        page = self.client.get(reverse("problems:create"))
        self.assertNotContains(page, 'value="[]"')

        response = self.client.post(reverse("problems:create"), self.valid_problem_data(starter_python=""))
        problem = Problem.objects.get(title="Pair sums")
        self.assertRedirects(response, self.url("detail", problem))
        self.assertEqual(problem.starter_code, {})

    def test_problem_limits_are_validated(self):
        self.client.force_login(self.teacher)
        for field, value in (
            ("time_limit_ms", 50),
            ("time_limit_ms", 60_000),
            ("memory_limit_mb", 4096),
            ("marks", 0),
            ("float_tolerance", "-1"),
            ("float_tolerance", "5"),
            ("reference_language", "cobol"),
            ("tags", ",".join(f"t{index}" for index in range(21))),
        ):
            with self.subTest(field=field, value=value):
                response = self.client.post(reverse("problems:create"), self.valid_problem_data(**{field: value}))
                self.assertEqual(response.status_code, 200)
                self.assertIn(field, response.context["form"].errors)
        self.assertFalse(Problem.objects.exists())

    def test_edit_keeps_starter_code_and_reports_save(self):
        problem = self.create_problem(starter_code={"cpp": "int main() {}\n"})
        self.client.force_login(self.teacher)
        page = self.client.get(self.url("edit", problem))
        self.assertContains(page, "int main() {}")
        response = self.client.post(
            self.url("edit", problem),
            self.valid_problem_data(title="Renamed", starter_python="", starter_cpp="int main() {}\r\n"),
            follow=True,
        )
        problem.refresh_from_db()
        self.assertEqual(problem.title, "Renamed")
        self.assertEqual(problem.starter_code, {"cpp": "int main() {}\n"})
        self.assertContains(response, "Problem saved.")

    def test_case_create_edit_and_delete(self):
        problem = self.create_problem()
        self.client.force_login(self.teacher)
        create_response = self.client.post(
            self.url("case_create", problem),
            {"name": "example", "input_text": "2 3", "expected_output": "5", "visibility": "public", "points": 2},
        )
        case = ProblemCase.objects.get(problem=problem)
        self.assertRedirects(create_response, self.url("detail", problem))
        self.assertEqual(case.position, 0)

        edit_response = self.client.post(
            self.url("case_edit", problem, case),
            {"name": "example updated", "input_text": "4 5", "expected_output": "9", "visibility": "hidden", "points": 3},
        )
        case.refresh_from_db()
        self.assertRedirects(edit_response, self.url("detail", problem))
        self.assertEqual(case.expected_output, "9")
        self.assertEqual(case.visibility, ProblemCase.Visibility.HIDDEN)

        delete_response = self.client.post(self.url("case_delete", problem, case))
        self.assertRedirects(delete_response, self.url("detail", problem))
        self.assertFalse(ProblemCase.objects.filter(pk=case.pk).exists())

    def test_case_form_preserves_whitespace_and_normalizes_line_endings(self):
        problem = self.create_problem()
        self.client.force_login(self.teacher)
        self.client.post(
            self.url("case_create", problem),
            {
                "name": "spacing",
                "input_text": "  1 2\r\n3\r\n",
                "expected_output": "  3\r\n",
                "visibility": "hidden",
                "points": 1,
            },
        )
        case = problem.test_cases.get()
        self.assertEqual(case.input_text, "  1 2\n3\n")
        self.assertEqual(case.expected_output, "  3\n")

    def test_case_form_allows_empty_expected_output_and_validates_points(self):
        problem = self.create_problem()
        self.client.force_login(self.teacher)
        response = self.client.post(
            self.url("case_create", problem),
            {"name": "silent", "input_text": "", "expected_output": "", "visibility": "hidden", "points": 1},
        )
        self.assertRedirects(response, self.url("detail", problem))
        for points in (0, 1001):
            with self.subTest(points=points):
                response = self.client.post(
                    self.url("case_create", problem),
                    {"name": "bad", "input_text": "", "expected_output": "", "visibility": "hidden", "points": points},
                )
                self.assertEqual(response.status_code, 200)
                self.assertIn("points", response.context["form"].errors)
        self.assertEqual(problem.test_cases.count(), 1)

    def test_case_positions_follow_highest_existing_position(self):
        problem = self.create_problem()
        ProblemCase.objects.create(problem=problem, name="late", input_text="", expected_output="", position=4)
        self.client.force_login(self.teacher)
        self.client.post(
            self.url("case_create", problem),
            {"name": "next", "input_text": "", "expected_output": "", "visibility": "hidden", "points": 1},
        )
        payload = json.dumps({"cases": [{"name": "imported", "input": "", "expected_output": ""}]}).encode()
        response = self.upload(problem, "one.json", payload)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(list(problem.test_cases.values_list("position", flat=True)), [4, 5, 6])

    def test_archive_and_restore(self):
        problem = self.create_problem()
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(self.url("archive", problem)).status_code, 405)

        self.assertRedirects(self.client.post(self.url("archive", problem)), reverse("problems:list"))
        problem.refresh_from_db()
        self.assertEqual(problem.status, Problem.Status.ARCHIVED)

        self.assertRedirects(self.client.post(self.url("restore", problem)), self.url("detail", problem))
        problem.refresh_from_db()
        self.assertEqual(problem.status, Problem.Status.DRAFT)
        actions = set(AuditEvent.objects.values_list("action", flat=True))
        self.assertTrue({"problem_archived", "problem_restored"} <= actions)

    def test_problem_list_counts_and_filters(self):
        problem = self.create_problem(title="Graph walk", tags=["graphs"], difficulty=Problem.Difficulty.HARD)
        self.add_case(problem, "p", "1", "1", ProblemCase.Visibility.PUBLIC)
        self.add_case(problem, "h1", HIDDEN_INPUT, HIDDEN_OUTPUT)
        self.add_case(problem, "h2", "2", "2")
        self.create_problem(title="Array sum", tags=["arrays"])
        self.client.force_login(self.teacher)

        response = self.client.get(reverse("problems:list"))
        listed = {item.title: item for item in response.context["problems"]}
        self.assertEqual((listed["Graph walk"].public_cases, listed["Graph walk"].hidden_cases), (1, 2))
        self.assertNotContains(response, HIDDEN_OUTPUT)

        for params, expected in (
            ({"tag": "graphs"}, ["Graph walk"]),
            ({"difficulty": "hard"}, ["Graph walk"]),
            ({"q": "array"}, ["Array sum"]),
            ({"status": "archived"}, []),
        ):
            with self.subTest(params=params):
                response = self.client.get(reverse("problems:list"), params)
                self.assertEqual([item.title for item in response.context["problems"]], expected)

    def test_admin_can_review_and_manage_problem_bank(self):
        problem = self.create_problem(owner=self.other_teacher)
        self.add_case(problem, "secret", HIDDEN_INPUT, HIDDEN_OUTPUT)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("problems:list")), problem.title)
        self.assertContains(self.client.get(self.url("detail", problem)), HIDDEN_OUTPUT)
        self.client.post(self.url("archive", problem))
        problem.refresh_from_db()
        self.assertEqual(problem.status, Problem.Status.ARCHIVED)

    def test_hidden_data_pages_and_exports_are_not_cacheable(self):
        problem = self.create_problem()
        self.add_case(problem, "secret", HIDDEN_INPUT, HIDDEN_OUTPUT)
        self.client.force_login(self.teacher)
        for response in (
            self.client.get(self.url("detail", problem)),
            self.client.get(self.url("case_export", problem), {"format": "json"}),
        ):
            self.assertIn("no-store", response["Cache-Control"])


class CaseImportExportTests(ProblemTestMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.problem = self.create_problem()
        self.client.force_login(self.teacher)

    def assert_rejected(self, filename, data, message_fragment):
        response = self.upload(self.problem, filename, data)
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, message_fragment, status_code=400)
        self.assertEqual(self.problem.test_cases.count(), 0)
        return response

    @staticmethod
    def make_zip(members):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, data in members.items():
                archive.writestr(name, data)
        return buffer.getvalue()

    def test_json_csv_and_zip_import_and_export_round_trip(self):
        json_payload = json.dumps(
            {"cases": [{"name": "one", "input": "1\r\n", "expected_output": "1", "visibility": "public"}]}
        ).encode()
        self.assertRedirects(self.upload(self.problem, "cases.json", json_payload), self.url("detail", self.problem))

        csv_buffer = io.StringIO(newline="")
        writer = csv.DictWriter(csv_buffer, fieldnames=("name", "input", "expected_output", "visibility", "points"))
        writer.writeheader()
        writer.writerow({"name": "two", "input": "2", "expected_output": "2", "visibility": "hidden", "points": 4})
        self.assertRedirects(
            self.upload(self.problem, "cases.csv", csv_buffer.getvalue().encode()), self.url("detail", self.problem)
        )

        zip_payload = self.make_zip(
            {"folder/cases.json": json.dumps([{"name": "three", "input": "3", "expected_output": "3"}])}
        )
        self.assertRedirects(self.upload(self.problem, "cases.zip", zip_payload), self.url("detail", self.problem))

        cases = list(self.problem.test_cases.all())
        self.assertEqual([case.position for case in cases], [0, 1, 2])
        self.assertEqual(cases[0].input_text, "1\n")
        self.assertEqual((cases[1].points, cases[1].visibility), (4, "hidden"))
        self.assertEqual(cases[2].visibility, "hidden")

        exports = {}
        for export_format, content_type in (("json", "application/json"), ("csv", "text/csv"), ("zip", "application/zip")):
            export = self.client.get(self.url("case_export", self.problem), {"format": export_format})
            self.assertEqual(export.status_code, 200)
            self.assertTrue(export["Content-Type"].startswith(content_type))
            exports[export_format] = export.content
        self.assertEqual(self.client.get(self.url("case_export", self.problem), {"format": "xml"}).status_code, 400)

        # Exports re-import into another problem with identical case data.
        fields = ("name", "input_text", "expected_output", "visibility", "points")
        for export_format, filename in (("json", "cases.json"), ("csv", "cases.csv"), ("zip", "cases.zip")):
            with self.subTest(export_format=export_format):
                copy = self.create_problem(title=f"Copy {export_format}")
                self.assertEqual(self.upload(copy, filename, exports[export_format]).status_code, 302)
                self.assertEqual(
                    list(copy.test_cases.values_list(*fields)), list(self.problem.test_cases.values_list(*fields))
                )

    def test_bad_case_import_is_atomic(self):
        payload = json.dumps(
            {
                "cases": [
                    {"name": "valid", "input": "1", "expected_output": "1", "visibility": "public"},
                    {"name": "invalid", "input": "2", "expected_output": "2", "visibility": "secret"},
                ]
            }
        ).encode()
        self.assert_rejected("bad.json", payload, "Case 2 visibility")

    def test_malformed_uploads_are_rejected_without_server_errors(self):
        rows = [{"name": f"c{index}", "input": "", "expected_output": ""} for index in range(1001)]
        csv_big_field = "name,input,expected_output,visibility\nbig," + "x" * 200_000 + ",1,hidden\n"
        cases = (
            ("not-json.json", b"{not json", "invalid"),
            ("deep.json", b"[" * 100_000 + b"]" * 100_000, "invalid"),
            ("huge-int.json", b'[{"name":"a","expected_output":"","points":' + b"9" * 5000 + b"}]", "invalid"),
            ("points.json", json.dumps([{"name": "a", "points": 10**30}]).encode(), "between 1 and 1000"),
            ("float.json", json.dumps([{"name": "a", "points": 1.5}]).encode(), "whole number"),
            ("bool.json", json.dumps([{"name": "a", "points": True}]).encode(), "whole number"),
            ("text.json", json.dumps([{"name": "a", "input": ["x"]}]).encode(), "must be text"),
            ("empty.json", b"[]", "between 1 and 1000"),
            ("many.json", json.dumps(rows).encode(), "between 1 and 1000"),
            ("big-field.csv", csv_big_field.encode(), "over 128 KB"),
            ("columns.csv", b"name,input\na,1\n", "CSV columns"),
            ("latin1.csv", "name,input,expected_output,visibility\ncaf\xe9,1,1,public\n".encode("latin-1"), "UTF-8"),
            ("cases.txt", b"anything", "Choose a .json"),
            ("broken.zip", b"PK\x03\x04 not really a zip", "invalid"),
            ("two.zip", self.make_zip({"cases.json": "[]", "cases.csv": ""}), "exactly one"),
            ("other.zip", self.make_zip({"data.json": "[]"}), "exactly one"),
            ("bomb.zip", self.make_zip({"cases.json": b" " * 2_000_001}), "2 MB or smaller"),
            ("large.json", b" " * 2_000_001, "2 MB or smaller"),
        )
        for filename, data, message in cases:
            with self.subTest(filename=filename):
                self.assert_rejected(filename, data, message)

    def test_encrypted_zip_is_rejected(self):
        # zipfile cannot write encrypted members, so set the "encrypted" flag bit in both headers directly.
        data = bytearray(self.make_zip({"cases.json": b"[]"}))
        local_header = data.index(b"PK\x03\x04")
        central_header = data.index(b"PK\x01\x02")
        data[local_header + 6] |= 0x1
        data[central_header + 8] |= 0x1
        self.assert_rejected("enc.zip", bytes(data), "Encrypted ZIP")

    def test_csv_missing_cells_become_empty_text(self):
        response = self.upload(self.problem, "short.csv", b"name,input,expected_output,visibility\nshort\n")
        self.assertEqual(response.status_code, 302)
        case = self.problem.test_cases.get()
        self.assertEqual((case.input_text, case.expected_output, case.visibility), ("", "", "hidden"))

    def test_case_count_is_capped_per_problem(self):
        ProblemCase.objects.bulk_create(
            ProblemCase(problem=self.problem, name=f"c{index}", expected_output="", position=index)
            for index in range(999)
        )
        payload = json.dumps([{"name": "a"}, {"name": "b"}]).encode()
        response = self.upload(self.problem, "two.json", payload)
        self.assertContains(response, "at most 1000 test cases", status_code=400)
        self.client.post(
            self.url("case_create", self.problem),
            {"name": "last", "input_text": "", "expected_output": "", "visibility": "hidden", "points": 1},
        )
        response = self.client.post(
            self.url("case_create", self.problem),
            {"name": "over", "input_text": "", "expected_output": "", "visibility": "hidden", "points": 1},
        )
        self.assertContains(response, "at most 1000 test cases")
        self.assertEqual(self.problem.test_cases.count(), 1000)

    def test_import_and_export_are_audited_without_case_contents(self):
        payload = json.dumps([{"name": "secret", "input": HIDDEN_INPUT, "expected_output": HIDDEN_OUTPUT}]).encode()
        self.upload(self.problem, "cases.json", payload)
        self.client.get(self.url("case_export", self.problem), {"format": "csv"})
        events = AuditEvent.objects.filter(target_id=str(self.problem.pk))
        self.assertEqual(
            set(events.values_list("action", flat=True)), {"problem_cases_imported", "problem_cases_exported"}
        )
        for event in events:
            self.assertNotIn(HIDDEN_INPUT, json.dumps(event.details))
            self.assertNotIn(HIDDEN_OUTPUT, json.dumps(event.details))


class AccessControlAndLeakTests(ProblemTestMixin, TestCase):
    """Every problem route, every role: no access to, or leak of, another owner's hidden cases."""

    def setUp(self):
        super().setUp()
        self.problem = self.create_problem(title="Owner problem")
        self.hidden = self.add_case(self.problem, "secret", HIDDEN_INPUT, HIDDEN_OUTPUT)
        self.public = self.add_case(self.problem, "example", "1 2", "3", ProblemCase.Visibility.PUBLIC)
        self.problem.reference_solution = "reference-solution-source"
        self.problem.save()
        case_data = {"name": "x", "input_text": HIDDEN_INPUT, "expected_output": "y", "visibility": "public", "points": 1}
        self.problem_routes = [
            ("GET", "detail", {}, None),
            ("GET", "edit", {}, None),
            ("POST", "edit", {"title": "taken over", "statement": "x"}, None),
            ("POST", "archive", {}, None),
            ("POST", "restore", {}, None),
            ("POST", "publish", {}, None),
            ("GET", "case_create", {}, None),
            ("POST", "case_create", case_data, None),
            ("GET", "case_import", {}, None),
            ("POST", "case_import", {"file": None}, None),
            ("GET", "case_export", {"format": "json"}, None),
            ("GET", "case_export", {"format": "csv"}, None),
            ("GET", "case_export", {"format": "zip"}, None),
            ("GET", "case_edit", {}, self.hidden),
            ("POST", "case_edit", case_data, self.hidden),
            ("POST", "case_delete", {}, self.hidden),
        ]

    def request(self, method, name, data, case):
        url = self.url(name, self.problem, case)
        if data.get("file", "") is None:
            data = {"file": SimpleUploadedFile("cases.json", b'[{"name": "x"}]')}
        return self.client.get(url, data) if method == "GET" else self.client.post(url, data)

    def assert_no_hidden_data(self, response):
        for secret in (HIDDEN_INPUT, HIDDEN_OUTPUT, "reference-solution-source"):
            self.assertNotIn(secret.encode(), response.content)

    def assert_problem_unchanged(self):
        self.problem.refresh_from_db()
        self.hidden.refresh_from_db()
        self.assertEqual(self.problem.title, "Owner problem")
        self.assertEqual(self.problem.status, Problem.Status.DRAFT)
        self.assertEqual(self.problem.test_cases.count(), 2)
        self.assertEqual(self.hidden.expected_output, HIDDEN_OUTPUT)

    def test_anonymous_users_are_sent_to_login(self):
        for method, name, data, case in self.problem_routes:
            with self.subTest(method=method, name=name):
                response = self.request(method, name, data, case)
                self.assertEqual(response.status_code, 302)
                self.assertIn(reverse("accounts:login"), response["Location"])
                self.assert_no_hidden_data(response)
        for name in ("list", "create"):
            self.assertEqual(self.client.get(reverse(f"problems:{name}")).status_code, 302)
        self.assert_problem_unchanged()

    def test_students_are_denied_every_route_without_leaks(self):
        self.client.force_login(self.student)
        for method, name, data, case in self.problem_routes:
            with self.subTest(method=method, name=name):
                response = self.request(method, name, data, case)
                self.assertEqual(response.status_code, 403)
                self.assert_no_hidden_data(response)
        for method, name in (("GET", "list"), ("GET", "create"), ("POST", "create")):
            with self.subTest(method=method, name=name):
                url = reverse(f"problems:{name}")
                response = self.client.get(url) if method == "GET" else self.client.post(url, {"title": "x"})
                self.assertEqual(response.status_code, 403)
                self.assert_no_hidden_data(response)
        self.assert_problem_unchanged()
        self.assertEqual(Problem.objects.count(), 1)

    def test_other_teachers_are_denied_every_route_without_leaks(self):
        self.client.force_login(self.other_teacher)
        for method, name, data, case in self.problem_routes:
            with self.subTest(method=method, name=name):
                response = self.request(method, name, data, case)
                self.assertEqual(response.status_code, 403)
                self.assert_no_hidden_data(response)
        listing = self.client.get(reverse("problems:list"))
        self.assertEqual(listing.status_code, 200)
        self.assertNotContains(listing, "Owner problem")
        self.assert_no_hidden_data(listing)
        self.assert_problem_unchanged()

    def test_case_ids_from_another_problem_are_not_reachable(self):
        own_problem = self.create_problem(owner=self.other_teacher, title="Other")
        self.client.force_login(self.other_teacher)
        for method, name in (("GET", "case_edit"), ("POST", "case_edit"), ("POST", "case_delete")):
            with self.subTest(method=method, name=name):
                url = self.url(name, own_problem, self.hidden)
                response = self.client.get(url) if method == "GET" else self.client.post(url, {"name": "x"})
                self.assertEqual(response.status_code, 404)
                self.assert_no_hidden_data(response)
        self.assert_problem_unchanged()

    def test_owner_and_admin_see_hidden_cases(self):
        for user in (self.teacher, self.admin):
            with self.subTest(user=user.email):
                self.client.force_login(user)
                response = self.client.get(self.url("detail", self.problem))
                self.assertContains(response, HIDDEN_INPUT)
                self.assertContains(response, HIDDEN_OUTPUT)

    def test_student_dashboard_and_portal_contain_no_hidden_data(self):
        self.client.force_login(self.student)
        for url in (reverse("accounts:dashboard"), reverse("accounts:student_portal")):
            with self.subTest(url=url):
                response = self.client.get(url, follow=True)
                self.assertEqual(response.status_code, 200)
                self.assert_no_hidden_data(response)


class PublishingGateTests(ProblemTestMixin, TestCase):
    def test_preconditions_are_listed(self):
        problem = self.create_problem()
        self.add_case(problem, "p", "in-p", "out-p", ProblemCase.Visibility.PUBLIC)
        self.client.force_login(self.teacher)
        response = self.client.post(self.url("publish", problem), follow=True)
        problem.refresh_from_db()
        self.assertEqual(problem.status, Problem.Status.DRAFT)
        self.assertContains(response, "Add a reference solution.")
        self.assertContains(response, "at least 2 public examples (currently 1)")
        self.assertContains(response, "at least 8 hidden cases (currently 0)")

    @override_settings(RUNNER_URL="")
    def test_unconfigured_runner_fails_closed(self):
        problem = self.make_publishable(self.create_problem())
        self.client.force_login(self.teacher)
        response = self.client.post(self.url("publish", problem), follow=True)
        problem.refresh_from_db()
        self.assertEqual(problem.status, Problem.Status.DRAFT)
        self.assertContains(response, "sandbox runner is not configured")
        validation = ProblemValidation.objects.get(problem=problem)
        self.assertEqual(validation.status, ProblemValidation.Status.ERROR)
        event = AuditEvent.objects.get(action="problem_validation_finished")
        self.assertFalse(event.details["published"])

    def test_unreachable_runner_fails_closed_without_leaking_case_data(self):
        problem = self.make_publishable(self.create_problem())
        self.client.force_login(self.teacher)
        with override_settings(RUNNER_URL="http://127.0.0.1:9", RUNNER_TIMEOUT_S=2):
            response = self.client.post(self.url("publish", problem), follow=True)
        problem.refresh_from_db()
        self.assertEqual(problem.status, Problem.Status.DRAFT)
        self.assertContains(response, "could not be reached")
        validation = ProblemValidation.objects.get(problem=problem)
        self.assertEqual(validation.status, ProblemValidation.Status.ERROR)
        self.assertNotIn("in-h", json.dumps(validation.messages))

    def test_runner_receives_stdin_only_and_all_passing_cases_publish(self):
        problem = self.make_publishable(self.create_problem(time_limit_ms=500, memory_limit_mb=64))
        runner = FakeRunner(default_output=answer_for)
        result = publish_problem(problem, runner=runner)
        self.assertTrue(result.published)
        problem.refresh_from_db()
        self.assertEqual(problem.status, Problem.Status.PUBLISHED)
        self.assertEqual(len(runner.calls), 1)
        call = runner.calls[0]
        self.assertEqual(set(call), {"language", "source", "stdins", "time_limit_ms", "memory_limit_mb"})
        self.assertEqual((call["time_limit_ms"], call["memory_limit_mb"]), (500, 64))
        self.assertEqual(len(call["stdins"]), 10)
        self.assertNotIn("out-", json.dumps(call))
        self.assertEqual(len(result.case_results), 10)
        self.assertTrue(all(row["passed"] for row in result.case_results))
        self.assertNotIn("in-", json.dumps(result.case_results))

    def test_one_wrong_or_over_limit_case_blocks_publication(self):
        for failure in (RunResult(status="ok", stdout="wrong"), RunResult(status="time_limit", stdout="out-h3")):
            with self.subTest(failure=failure):
                problem = self.make_publishable(self.create_problem(title=f"P {failure.status}"))
                runner = FakeRunner(results={"in-h3": failure}, default_output=answer_for)
                result = publish_problem(problem, runner=runner)
                self.assertFalse(result.published)
                self.assertEqual(result.failed_cases, ["hidden 3"])
                problem.refresh_from_db()
                self.assertEqual(problem.status, Problem.Status.DRAFT)

    def test_publication_uses_problem_comparison_mode(self):
        problem = self.make_publishable(self.create_problem(comparison_mode=Problem.ComparisonMode.EXACT))
        runner = FakeRunner(default_output=lambda stdin: answer_for(stdin) + "\n")
        self.assertFalse(publish_problem(problem, runner=runner).published)
        problem.comparison_mode = Problem.ComparisonMode.TRIM
        problem.save()
        self.assertTrue(publish_problem(problem, runner=runner).published)

    def test_problem_changed_after_request_is_not_published(self):
        problem = self.make_publishable(self.create_problem())
        requested_at = problem.updated_at
        problem.title = "Changed"
        problem.save()
        result = publish_problem(problem, runner=FakeRunner(default_output=answer_for), expected_updated_at=requested_at)
        self.assertFalse(result.published)
        problem.refresh_from_db()
        self.assertEqual(problem.status, Problem.Status.DRAFT)

    def test_failed_validation_lists_cases_for_the_author_and_allows_retry(self):
        problem = self.make_publishable(self.create_problem())
        self.client.force_login(self.teacher)
        runner = FakeRunner(results={"in-h2": RunResult(status="runtime_error")}, default_output=answer_for)
        with mock.patch("problems.publishing.get_reference_runner", return_value=runner):
            response = self.client.post(self.url("publish", problem), follow=True)
        self.assertContains(response, "Failing cases: hidden 2")
        validation = ProblemValidation.objects.get(problem=problem)
        self.assertEqual(validation.status, ProblemValidation.Status.FAILED)
        failed = [row for row in validation.case_results if not row["passed"]]
        self.assertEqual([(row["name"], row["status"]) for row in failed], [("hidden 2", "runtime_error")])
        self.assertContains(response, "Validate and publish")

    def test_second_request_while_validation_runs_is_not_queued(self):
        problem = self.make_publishable(self.create_problem())
        ProblemValidation.objects.create(problem=problem, problem_updated_at=problem.updated_at)
        self.client.force_login(self.teacher)
        response = self.client.post(self.url("publish", problem), follow=True)
        self.assertContains(response, "already running")
        self.assertEqual(ProblemValidation.objects.filter(problem=problem).count(), 1)

    def test_archived_problem_cannot_be_published(self):
        problem = self.make_publishable(self.create_problem(status=Problem.Status.ARCHIVED))
        result = publish_problem(problem, runner=FakeRunner(default_output=answer_for))
        self.assertFalse(result.published)
        self.assertIn("Only draft problems can be published.", result.problems)

    def test_view_publishes_with_a_working_runner_and_edits_return_to_draft(self):
        problem = self.make_publishable(self.create_problem())
        self.client.force_login(self.teacher)
        with mock.patch(
            "problems.publishing.get_reference_runner", return_value=FakeRunner(default_output=answer_for)
        ):
            response = self.client.post(self.url("publish", problem), follow=True)
        self.assertContains(response, "Validation started")
        self.assertContains(response, "Passed and published")
        problem.refresh_from_db()
        self.assertEqual(problem.status, Problem.Status.PUBLISHED)
        self.assertEqual(ProblemValidation.objects.get(problem=problem).status, ProblemValidation.Status.PASSED)

        case = problem.test_cases.first()
        self.client.post(
            self.url("case_edit", problem, case),
            {"name": case.name, "input_text": "changed", "expected_output": "x", "visibility": "public", "points": 1},
        )
        problem.refresh_from_db()
        self.assertEqual(problem.status, Problem.Status.DRAFT)


class OutputComparisonTests(SimpleTestCase):
    def test_exact_comparison_preserves_whitespace_but_normalizes_line_endings(self):
        self.assertTrue(compare_output("answer", "answer", Problem.ComparisonMode.EXACT))
        self.assertFalse(compare_output("answer\n", "answer", Problem.ComparisonMode.EXACT))
        self.assertFalse(compare_output(" answer", "answer", Problem.ComparisonMode.EXACT))
        self.assertTrue(compare_output("a\r\nb\n", "a\nb\n", Problem.ComparisonMode.EXACT))

    def test_trailing_whitespace_mode_ignores_trailing_whitespace_on_every_line(self):
        self.assertTrue(compare_output("answer  \n", "answer", Problem.ComparisonMode.TRIM))
        self.assertTrue(compare_output("1 \n2\t\n\n\n", "1\n2", Problem.ComparisonMode.TRIM))
        self.assertTrue(compare_output("1\r\n2\r\n", "1\n2\n", Problem.ComparisonMode.TRIM))
        self.assertFalse(compare_output(" answer", "answer", Problem.ComparisonMode.TRIM))
        self.assertFalse(compare_output("1\n\n2", "1\n2", Problem.ComparisonMode.TRIM))
        self.assertFalse(compare_output("1 2", "1  2", Problem.ComparisonMode.TRIM))

    def test_default_mode_is_trim(self):
        self.assertTrue(compare_output("x\n", "x"))

    def test_token_mode_ignores_whitespace_between_tokens(self):
        self.assertTrue(compare_output("1  2\n", "1\t2", Problem.ComparisonMode.TOKENS))
        self.assertTrue(compare_output("1\n2", "1 2", Problem.ComparisonMode.TOKENS))
        self.assertFalse(compare_output("1 2", "2 1", Problem.ComparisonMode.TOKENS))
        self.assertFalse(compare_output("1 2", "1 2 3", Problem.ComparisonMode.TOKENS))
        self.assertFalse(compare_output("1.0", "1", Problem.ComparisonMode.TOKENS))

    def test_float_mode_applies_absolute_tolerance_and_keeps_text_tokens_exact(self):
        float_mode = Problem.ComparisonMode.FLOAT
        self.assertTrue(compare_output("value 1.000", "value 1.0005", float_mode, "0.001"))
        self.assertTrue(compare_output("1.000", "1.001", float_mode, "0.001"))
        self.assertTrue(compare_output("1e-3 2", "0.001 2.0", float_mode, Decimal(0)))
        self.assertTrue(compare_output(".5", "0.5", float_mode, "0"))
        self.assertFalse(compare_output("value 1.000", "value 1.01", float_mode, "0.001"))
        self.assertFalse(compare_output("value 1", "Value 1", float_mode, "0.1"))
        self.assertFalse(compare_output("1 2", "1", float_mode, "0.1"))

    def test_float_mode_treats_special_values_as_text(self):
        float_mode = Problem.ComparisonMode.FLOAT
        self.assertTrue(compare_output("nan", "nan", float_mode, "0.01"))
        self.assertFalse(compare_output("nan", "NaN", float_mode, "0.01"))
        self.assertFalse(compare_output("1", "Infinity", float_mode, "0.01"))
        self.assertFalse(compare_output("1000", "1_000", float_mode, "0.01"))

    def test_float_mode_rejects_overflowing_output_without_crashing(self):
        float_mode = Problem.ComparisonMode.FLOAT
        self.assertFalse(compare_output("1", "1e999999999", float_mode, "0.01"))
        self.assertFalse(compare_output("1e999999999", "-1e999999999", float_mode, "0.01"))

    def test_invalid_tolerance_and_unknown_mode_raise(self):
        for tolerance in ("-1", "abc", "NaN", "Infinity"):
            with self.subTest(tolerance=tolerance), self.assertRaises(ValueError):
                compare_output("1", "1", Problem.ComparisonMode.FLOAT, tolerance)
        with self.assertRaises(ValueError):
            compare_output("1", "1", "unknown")
