# Online Code Judge Platform

Phase 0-1 foundation for the Django online code judge.

## Run the complete development stack

Prerequisite: Docker Desktop with Compose. On the first run, create the local environment file from the example, then start the stack:

```powershell
Copy-Item .env.example .env
docker compose up --build
```

The command builds the app, applies migrations, and starts Django, PostgreSQL, Redis, Celery, and Mailpit. Health endpoint: http://localhost:8000/health/ . It reports database, Redis queue, Celery worker, and Mailpit SMTP connectivity, returning HTTP 503 if a dependency is unavailable. Mailpit: http://localhost:8025/ .

`.env` contains local demo values and is ignored by Git. The included values are unsafe for deployment. Change secrets and set `DEBUG=False` before any shared deployment. No host Python/PostgreSQL installation is needed.

Migrations run automatically when the web container starts. To run them explicitly from the container, use `docker compose run --rm web python manage.py migrate --noinput`.

Stop with Ctrl+C. `docker compose down` preserves database data; `docker compose down -v` deletes the local database volume.

## Current scope

Phase 2 adds email-based student registration, email verification, password reset, role-protected account areas, administrator account management, CSV student invitations, and audit events for account/authentication actions. Phase 3 adds a teacher-owned problem bank, problem drafts, public/hidden case authoring, case import/export, and output-comparison settings. Problem publication stays disabled until the Phase 5 sandbox runner can validate reference solutions. Timed tests and student solving are later phases.

## Accounts and roles

- Student registration: `http://localhost:8000/accounts/register/`
- Normal sign-in: `http://localhost:8000/accounts/login/`
- Separate administrator sign-in: `http://localhost:8000/admin/login/`
- Mailpit inbox for verification, invitation, and reset messages: `http://localhost:8025/`

Create the initial administrator after the stack starts:

```powershell
docker compose exec web python manage.py createsuperuser
```

The command asks for an email and password; the superuser is created with the Admin role and verified email. From the admin portal, administrators can create Teacher/Judge and Student accounts and deactivate or delete them. CSV student imports use columns `email,first_name,last_name` and send each student an invitation link to set a password.

## Problem bank (Phase 3)

Teachers open `/accounts/teacher/` and select **Open problem bank** (`/problems/`). Administrators reach it from the admin portal. From there they can:

- create, edit, archive, and restore problems;
- filter the bank by title, status, difficulty, or tag;
- add public examples and hidden cases one at a time, or import them in bulk;
- export cases.

Teachers see only their own problems. Administrators see all of them. Students have no access to these routes.

- **Case import:** UTF-8 CSV (`name,input,expected_output,visibility,points`), JSON (`{"cases": [{"name": ..., "input": ..., "expected_output": ..., "visibility": "public"|"hidden", "points": 1}]}`), or a ZIP containing exactly one `cases.csv` or `cases.json`. Limits: 2 MB, 1,000 rows per file, and 1,000 cases per problem. A file with any invalid row imports nothing.
- **Case export:** CSV, JSON, or ZIP. Exports contain hidden data and are audited.
- **Comparison modes:** exact, ignore trailing whitespace (the default, applied per line), token-by-token, and floating-point with an absolute tolerance. See `docs/phase-3-design.md` for the exact rules.

**Publishing is blocked until Phase 5.** A problem can be published only when all of these hold:

- it is a draft;
- it has a reference solution;
- it has at least 2 public and 8 hidden cases;
- the sandbox runner has run the reference solution on every case and every case passed within the limits.

The runner does not exist yet, so every publish attempt is refused with an explanation. Student solve pages are Phase 4.

The application uses a custom email-based user model. Do not change `AUTH_USER_MODEL` after production data has been created without a reviewed data migration.

## Continuous integration

GitHub Actions runs Ruff linting, Django configuration checks, Compose validation, image builds, a Compose stack startup/health smoke check, Django tests, and a PostgreSQL volume persistence check. It creates a temporary `.env` from `.env.example`; never commit the local `.env` file.
