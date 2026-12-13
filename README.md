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

This is infrastructure and health scaffolding only. Authentication, problem authoring, runner, and judging features are future phases.

## Continuous integration

GitHub Actions runs Ruff linting, Django configuration checks, Compose validation, image builds, a Compose stack startup/health smoke check, Django tests, and a PostgreSQL volume persistence check. It creates a temporary `.env` from `.env.example`; never commit the local `.env` file.
