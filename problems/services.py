import csv
import io
import json
import zipfile
import zlib

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max

from problems.models import (
    MAX_CASE_POINTS,
    MAX_CASE_TEXT_CHARS,
    MAX_CASES_PER_PROBLEM,
    Problem,
    TestCase,
    normalize_newlines,
)

MAX_CASE_IMPORT_BYTES = 2_000_000
MAX_CASE_IMPORT_ROWS = 1_000
MAX_ZIP_MEMBER_BYTES = 2_000_000
CASE_EXPORT_FIELDS = ("name", "input", "expected_output", "visibility", "points")


def _read_zip_member(raw):
    """Return (member name, bytes) for the single case file in a ZIP, never extracting to disk."""
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            files = [item for item in archive.infolist() if not item.is_dir()]
            if len(files) != 1 or files[0].filename.replace("\\", "/").rsplit("/", 1)[-1].lower() not in {
                "cases.json",
                "cases.csv",
            }:
                raise ValidationError("ZIP must contain exactly one cases.json or cases.csv file.")
            member = files[0]
            if member.file_size > MAX_ZIP_MEMBER_BYTES:
                raise ValidationError("Uncompressed case file must be 2 MB or smaller.")
            # Do not trust the declared size: stop reading one byte past the limit.
            with archive.open(member) as handle:
                data = handle.read(MAX_ZIP_MEMBER_BYTES + 1)
            if len(data) > MAX_ZIP_MEMBER_BYTES:
                raise ValidationError("Uncompressed case file must be 2 MB or smaller.")
            return member.filename.lower(), data
    except (zipfile.BadZipFile, zipfile.LargeZipFile, zlib.error, EOFError, NotImplementedError) as exc:
        raise ValidationError("The uploaded ZIP file is invalid or uses unsupported compression.") from exc
    except RuntimeError as exc:  # raised for encrypted members
        raise ValidationError("Encrypted ZIP files are not supported.") from exc


def _decode_upload(upload):
    if upload.size > MAX_CASE_IMPORT_BYTES:
        raise ValidationError("Import file must be 2 MB or smaller.")
    raw = upload.read(MAX_CASE_IMPORT_BYTES + 1)
    if len(raw) > MAX_CASE_IMPORT_BYTES:
        raise ValidationError("Import file must be 2 MB or smaller.")
    filename = (upload.name or "").lower()
    if filename.endswith(".zip"):
        filename, raw = _read_zip_member(raw)
    try:
        return filename, raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValidationError("Import file must use UTF-8 encoding.") from exc


def _parse_points(value, index):
    if value is None or value == "":
        return 1
    if isinstance(value, bool):
        raise ValidationError(f"Case {index} points must be a whole number.")
    if isinstance(value, int):
        points = value
    elif isinstance(value, str) and value.strip().isdigit() and len(value.strip()) <= 6:
        points = int(value.strip())
    else:
        raise ValidationError(f"Case {index} points must be a whole number.")
    if not 1 <= points <= MAX_CASE_POINTS:
        raise ValidationError(f"Case {index} points must be between 1 and {MAX_CASE_POINTS}.")
    return points


def _text_value(row, *keys):
    for key in keys:
        if key in row:
            value = row[key]
            return "" if value is None else value
    return ""


def _load_rows(filename, text):
    if filename.endswith(".json"):
        try:
            data = json.loads(text)
        except (ValueError, RecursionError) as exc:
            # JSONDecodeError is a ValueError; oversized integers and deep nesting also land here.
            raise ValidationError("The JSON file is invalid or too deeply nested.") from exc
        rows = data.get("cases") if isinstance(data, dict) else data
        if not isinstance(rows, list):
            raise ValidationError("JSON must contain a list or an object with a 'cases' list.")
        return rows
    if filename.endswith(".csv"):
        try:
            reader = csv.DictReader(io.StringIO(text, newline=""))
            if not reader.fieldnames or not {"name", "input", "expected_output", "visibility"}.issubset(
                reader.fieldnames
            ):
                raise ValidationError(
                    "CSV columns must include name,input,expected_output,visibility; points is optional."
                )
            rows = []
            for row in reader:
                rows.append(row)
                if len(rows) > MAX_CASE_IMPORT_ROWS:
                    break
            return rows
        except csv.Error as exc:
            raise ValidationError(
                "The CSV file is malformed or has a field over 128 KB. Use JSON for very large cases."
            ) from exc
    raise ValidationError("Choose a .json, .csv, or .zip file containing one of those formats.")


def parse_case_rows(filename, text):
    """Validate every row before anything is written. Error messages never echo case contents."""
    rows = _load_rows(filename, text)
    if not rows or len(rows) > MAX_CASE_IMPORT_ROWS:
        raise ValidationError(f"Import must contain between 1 and {MAX_CASE_IMPORT_ROWS} cases.")
    validated = []
    for index, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            raise ValidationError(f"Case {index} must be an object.")
        name = _text_value(row, "name")
        visibility = _text_value(row, "visibility") or TestCase.Visibility.HIDDEN
        input_text = _text_value(row, "input", "input_text")
        expected_output = _text_value(row, "expected_output", "output")
        if not all(isinstance(value, str) for value in (name, visibility, input_text, expected_output)):
            raise ValidationError(f"Case {index} name, visibility, input and expected_output must be text.")
        name = name.strip()
        visibility = visibility.strip().lower()
        if not name or len(name) > 120:
            raise ValidationError(f"Case {index} needs a name of 1 to 120 characters.")
        if visibility not in TestCase.Visibility.values:
            raise ValidationError(f"Case {index} visibility must be 'public' or 'hidden'.")
        if len(input_text) > MAX_CASE_TEXT_CHARS or len(expected_output) > MAX_CASE_TEXT_CHARS:
            raise ValidationError(f"Case {index} input and expected output must each be 1 MB or smaller.")
        validated.append(
            {
                "name": name,
                "input_text": normalize_newlines(input_text),
                "expected_output": normalize_newlines(expected_output),
                "visibility": visibility,
                "points": _parse_points(row.get("points"), index),
            }
        )
    return validated


def lock_problem(problem):
    """Lock the problem row so concurrent case writes cannot claim the same position."""
    return Problem.objects.select_for_update().get(pk=problem.pk)


def next_case_position(problem):
    last_position = problem.test_cases.aggregate(last=Max("position"))["last"]
    return 0 if last_position is None else last_position + 1


def ensure_case_capacity(problem, adding):
    if problem.test_cases.count() + adding > MAX_CASES_PER_PROBLEM:
        raise ValidationError(f"A problem can have at most {MAX_CASES_PER_PROBLEM} test cases.")


def add_case(problem, case):
    """Append one unsaved TestCase to ``problem`` at the next free position."""
    with transaction.atomic():
        locked = lock_problem(problem)
        ensure_case_capacity(locked, 1)
        case.problem = locked
        case.position = next_case_position(locked)
        case.save()
    return case


def import_cases(problem, upload):
    filename, text = _decode_upload(upload)
    rows = parse_case_rows(filename, text)
    with transaction.atomic():
        locked = lock_problem(problem)
        ensure_case_capacity(locked, len(rows))
        start = next_case_position(locked)
        return TestCase.objects.bulk_create(
            [TestCase(problem=locked, position=start + index, **row) for index, row in enumerate(rows)]
        )


def case_export_records(problem):
    return [
        {
            "name": case.name,
            "input": case.input_text,
            "expected_output": case.expected_output,
            "visibility": case.visibility,
            "points": case.points,
        }
        for case in problem.test_cases.all()
    ]
