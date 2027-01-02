# Online Code Judge Platform

**Group members**

| Name | Roll number | GitHub |
|---|---|---|
| Abdul Moied Farooq | 54182 | abdulmoid648 |
| Ali Ateeq | 53488 | aliateeq70 |

An online judge for timed programming tests. Teachers write problems with public examples and hidden test cases, check a reference solution in the sandbox before publishing, and run timed tests. Students join a test with an access code, solve problems in a split editor view, and get verdicts from an execution engine that runs every program in a fresh, locked-down Docker container. An optional AI judge reviews each submission (quality, complexity, hard-coding) and contributes a teacher-weighted share of the score.

**Supported languages:** Python 3.12, C++17 (g++), JavaScript (Node.js).

## Quick start (only Docker is needed)

```powershell
git clone https://github.com/abdulmoid648/Online-Code-Judge-Platform.git
cd Online-Code-Judge-Platform
Copy-Item .env.example .env          # macOS/Linux: cp .env.example .env
docker compose up --build
```

This starts the web app (http://localhost:8000), PostgreSQL, Redis, the Celery judge worker (with its one-minute scheduler), the sandbox runner, and Mailpit (http://localhost:8025). Wait until `docker compose ps` shows every service healthy.

| Task | Command |
|---|---|
| Start | `docker compose up --build` (add `-d` to run in the background) |
| Migrate | `docker compose exec web python manage.py migrate` (also runs automatically on start) |
| Seed demo data | `docker compose exec web python manage.py seed --demo` (safe to run again; nothing is duplicated) |
| Seed a real deployment | `docker compose exec web python manage.py seed`: only the administrator (`ADMIN_EMAIL`, `ADMIN_PASSWORD`) and the problem bank; works with `DEBUG=False`, where `ADMIN_PASSWORD` must be set and must not be a demo password. Demo accounts need `--demo`. |
| Run all tests | `docker compose exec web python manage.py test` |
| Health | http://localhost:8000/health/ (database, queue, worker, runner, mail) |
| Stop | `docker compose down` (keeps data; `down -v` deletes the database volume) |

## Demo accounts (created by `seed --demo`)

Passwords come from `.env.example` and are demo-only values for a local stack.

| Role | Email | Password (`.env.example` key) |
|---|---|---|
| Admin | `admin@judge.local` | `Demo-Admin-Pass-2026` (`DEMO_ADMIN_PASSWORD`) |
| Judges | `judge1@judge.local`, `judge2@judge.local` | `Demo-Judge-Pass-2026` (`DEMO_TEACHER_PASSWORD`) |
| Students | `student01@judge.local` ... `student10@judge.local` | `Demo-Student-Pass-2026` (`DEMO_STUDENT_PASSWORD`) |

The seed also creates 10 published problems (each with 2 public and 8 hidden cases, starter code in all three languages, and a reference solution validated in the sandbox), the **Demo Test** (access code `DEMO2026`, open for 30 days, all students assigned), and sample submissions (accepted, wrong answer, compilation error, time limit, and a hard-coded solution).

## Where things are

- Sign in: http://localhost:8000/accounts/login/ . Separate admin sign-in: http://localhost:8000/admin/login/ .
- **Admin:** `/accounts/admin/` - manage accounts (create, edit, deactivate, delete), CSV invitations, audit log, **submission queue status** (`/submissions/queue/`).
- **Teacher:** `/accounts/teacher/` - problem bank (`/problems/`): problems, public/hidden cases, import/export, AI test-case assistant, *Validate and publish* (runs the reference solution in the sandbox). Tests (`/tests/manage/`): create a test (problems, window, duration, access code, password, assigned students), view all submissions, rejudge, override marks with feedback, release results (emails students).
- **Student:** `/tests/` - join with an access code, split solve view (statement and examples left, editor right), language selector with starter code, countdown, autosave, Run (public examples and custom input), Submit (all cases), live status, history, and released results.

## How judging works

1. Run/Submit creates a submission and queues a Celery task.
2. The worker sends the code and each test's input (never the expected output) to the **runner** service over the internal network.
3. The runner is the only service with the Docker socket. For each compile and each test it starts a fresh container with: no network, user 65534 (non-root), read-only root filesystem, a 64 MB `/tmp`, memory and swap limit, 64 processes, 1 CPU, all capabilities dropped, `no-new-privileges`, a CPU-time and wall-clock limit, and a 1 MiB output cap. Code and input arrive on stdin; hidden input is never written to a file.
4. The worker compares output (exact, trimmed, token, or float tolerance) and assigns one of: Accepted, Wrong Answer, Compilation Error, Runtime Error, Time Limit Exceeded, Memory Limit Exceeded, Output Limit Exceeded, Internal Error.
5. Scoring: partial (points of passed hidden cases) or all-or-nothing, then `final = marks x ((1 - w) x tests + w x AI score)` with the AI weight `w` set per problem by the teacher. If the AI is unavailable, the score uses the tests only and the submission is flagged for review.
6. When time runs out, the latest saved draft of each problem is submitted automatically by the worker, even if the browser is closed.

Students only ever receive submission data through `submissions/serializers.py`; hidden cases show their verdict and nothing else.

## AI judge (optional local LLM)

The AI judge uses any OpenAI-compatible endpoint. To run it locally with Ollama:

```powershell
# in .env set AI_ENABLED=True
docker compose --profile ai up -d
docker compose exec ollama ollama pull qwen2.5-coder:1.5b
```

Prompt templates are versioned in `aijudge/prompts/` (`judge_v1.md`, `judge_v2.md`, `judge_v3.md`; choose with `AI_JUDGE_PROMPT_VERSION`). The AI receives only the statement, constraints, marking notes, the code (emails removed) and an execution summary; it never receives hidden test data or the student's identity. Replies are schema-validated with up to two retries. With `AI_ENABLED=False` (the default) every submission is still judged and scored on its test cases.

### AI hints

A teacher can allow up to 20 AI hints per student in a test (**AI hints per student** on the test form; 0, the default, turns them off). The limit covers the whole test, not each problem. The model receives only the statement and the student's own code (emails removed), never the reference solution, marking notes or test cases, and a reply that contains code is refused. Every request is stored with the code at that moment, and the teacher sees it on the submission page. A hint that could not be written does not count. The rules are in `assessments/hints.py`, the prompt in `aijudge/prompts/hint_v1.md`.

## Configuration

Every setting is listed in `.env.example`. `.env` is ignored by Git. Change `SECRET_KEY`, `RUNNER_TOKEN` and the demo passwords, and set `DEBUG=False`, before any shared deployment.

## Tests

`docker compose exec web python manage.py test` runs everything: comparison modes, verdict mapping, scoring, permissions, hidden-data leaks, AI response validation with a mocked LLM, the publish gate and engine checks against the real runner (Python, C++, JavaScript), deadline auto-submit, and the end-to-end journey. The latest saved output is in `docs/test-output/`.

To measure coverage (settings in `.coveragerc`; the sandbox runner is a separate service and is not included):

```powershell
docker compose exec web sh -c "coverage run manage.py test && coverage report"
```

CI runs the same command, fails below 70% line coverage, and uploads the report as the `coverage-report` artifact.

To simulate a whole class taking a test, see `docs/simulation.md`.

## Documentation

- `docs/simulation.md` - load simulation: how to run it and the results.
- `docs/requirements-traceability.md` - requirement-by-requirement status and evidence.
- `docs/test-cases.md` - test cases with expected and actual results.
- `docs/AI_USAGE_LOG.md` - AI usage log.
- `docs/design-system.md` - the shared look: colour tokens, base templates, partials and which page uses what.
- `docs/phase-3-design.md` - problem authoring and comparison rules.
