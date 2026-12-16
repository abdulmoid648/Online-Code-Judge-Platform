# Phase 3 design: problems and test-case authoring

## Scope

Phase 3 builds a reusable question bank and the teacher authoring workflow.

- **`Problem`** holds the Markdown statement source, input/output formats, constraints, difficulty, tags, time/memory limits, marks, per-language starter code, reference language/solution, comparison mode/tolerance, the public-case scoring setting, the author, and the lifecycle status (`draft`, `published`, `archived`).
- **`TestCase`** rows belong to one problem and store input, expected output, public/hidden visibility, points, and order.

Problems are reusable records that later timed tests (Phase 4) will reference. This phase adds no timed tests and no student submissions.

Roles:

- Teachers create, edit, archive, and restore their own problems. They never see another teacher's problems.
- Administrators review and manage every problem.

The problem bank list filters by title, status, difficulty, and tag. It counts public and hidden cases in the database rather than loading case data.

Supported languages for the reference solution and starter code are Python, C++17, and JavaScript (`problems/languages.py`). The Phase 5 runner must support them before any problem is published. Admin-controlled enabling of languages (UR-06) will filter this list later.

## Limits and validation

| Item | Limit |
|---|---|
| Time limit | 100–10,000 ms |
| Memory limit | 32–1,024 MB |
| Marks | 1–1,000 |
| Case points | 1–1,000 |
| Float tolerance | 0–1 (absolute) |
| Statement | 20,000 characters |
| Input format, output format, constraints | 5,000 characters each |
| Reference solution and each starter code | 64 KB each |
| Tags | 20 tags, 40 characters each |
| Case input and expected output | 1,000,000 characters each |
| Cases per problem | 1,000 |

Case input and expected output keep leading and trailing whitespace exactly. Line endings are normalized to LF, because browsers submit CRLF and a program running on Linux prints LF. An empty expected output is allowed (a program that prints nothing).

## Hidden-case boundary

Every problem and case page, edit/delete action, and export endpoint requires the teacher or administrator role. A teacher must also own the problem. Students get 403 on every route; anonymous users are redirected to sign-in. A case id that belongs to a different problem returns 404.

No student-facing problem or case endpoint exists in this phase. Templates rely on Django autoescaping. Pages and exports that contain hidden data are sent with `Cache-Control: no-store`.

Audit events cover the following, recording ids and counts only, never case contents:

- problem created, updated, archived, restored;
- publish attempted, with the outcome;
- cases imported;
- cases exported (the export contains hidden data).

## Case import and export

Import accepts UTF-8 CSV or JSON, or a ZIP containing exactly one `cases.csv` or `cases.json` (it may sit inside a folder).

- **Limits:** the upload may be at most 2 MB, and at most 1,000 rows. The decompressed ZIP member is size-checked while it is read, rather than trusting its header. ZIP members are never extracted to disk.
- **Rejected with a validation message, never a server error:** encrypted or unsupported ZIPs, malformed CSV, CSV fields over 128 KB (use JSON for very large cases), invalid or too deeply nested JSON, non-UTF-8 files, and points that are not whole numbers from 1 to 1,000.
- **Atomic:** every row is validated before anything is written. Insertion then happens in one transaction, with the problem row locked so concurrent adds cannot claim the same case position.
- **Export:** CSV, JSON, or ZIP (containing `cases.json`). Exports include hidden data, so they require owner/admin authorization. Exports re-import into another problem without changes.

## Output comparison

`problems/comparison.py` runs in the trusted judge process, never inside the sandbox. All modes first convert CRLF/CR line endings to LF.

- **exact:** identical text.
- **trim (default):** trailing spaces/tabs on every line and trailing blank lines are ignored. Leading whitespace and blank lines between content still matter.
- **tokens:** whitespace-separated token lists must be identical.
- **float:** like tokens, but two plain decimal tokens (`-1`, `2.50`, `.5`, `1e-9`) match when their absolute difference is within the tolerance. Every other token, including `nan`/`inf`/`1_000`, is compared as exact text. Arithmetic overflow from extreme exponents counts as a mismatch, never an exception.

## Publication gate (blocked until Phase 5)

`problems/publishing.py` implements the gate and the runner contract. Publishing requires:

1. draft status;
2. a reference solution;
3. at least 2 public and at least 8 hidden cases (PBL 3.2; PROB-02/03);
4. the reference solution run on every case through the runner, with `status == "ok"` and accepted output under the problem's comparison mode.

The runner receives only language, source, stdin, and limits. Expected outputs never leave the judge process.

`get_reference_runner()` currently returns `UnavailableRunner`, which executes nothing and raises `RunnerUnavailable`. **Every real publish attempt is therefore refused until the Phase 5 sandbox runner replaces it.** Do not substitute in-process execution in the web or worker container.

Automated tests use a fake runner that returns canned results (it does not execute code). They show that the gate:

- publishes when every case passes;
- blocks on a single wrong or over-limit case;
- applies the comparison mode.

Editing a published problem or any of its cases returns it to draft, so it must be validated again. Publication acceptance must be repeated with the real runner in Phase 5.

## Known limitations and follow-ups

- Markdown statements are stored as source and shown to teachers as preformatted text. Rendering for students (Phase 4) needs a sanitizing Markdown renderer.
- If a teacher account is deleted, `created_by` becomes null and only administrators can manage that teacher's problems.
- CSV exports are not protected against spreadsheet formula injection. They are only given to the owning teacher or an administrator; open them as text, or use JSON.
- Phase 4 must decide whether returning a published problem to draft is allowed while it belongs to an open timed test.
- The teacher UI has no case reordering; cases keep insertion order.

## Acceptance evidence (2026-12-14, Claude Code, isolated Compose project `ocjp-phase2-test`)

Commands:

- `docker compose -p ocjp-phase2-test up --build --wait`
- `exec web python manage.py check`: no issues.
- `exec web python manage.py makemigrations --check --dry-run`: no changes detected.
- `exec web python manage.py test`: 60 tests, OK (20 accounts, 40 problems).
- Ruff 0.17.7, run in a throwaway `python:3.12-slim` container: all checks passed.

Merged to `main` via PR #2 (merge `d145a12`). The HTTP walkthrough on the running stack passed 16/16 checks (see the traceability matrix).

Still open: real-runner publication validation (Phase 5).

M2 review: Abdullah reported on 2026-12-14 that Ali (M2) reviewed and confirmed this work. The review was verbal; no written PR review is on record yet.
