# Online Code Judge Platform

Phase 0–1 foundation for the Django online code judge.

## Run the complete development stack

Prerequisite: Docker Desktop with Compose. From this directory, run:

```powershell
docker compose up --build
```

The command builds the app, applies migrations, and starts Django, PostgreSQL, Redis, Celery, and Mailpit. Health endpoint: http://localhost:8000/health/ . Mailpit: http://localhost:8025/ .

`.env` contains local demo values and is ignored by Git. The included values are unsafe for deployment. Change secrets and set `DEBUG=False` before any shared deployment. No host Python/PostgreSQL installation is needed.

Stop with Ctrl+C. `docker compose down` preserves database data; `docker compose down -v` deletes the local database volume.

## Current scope

This is infrastructure and health scaffolding only. Authentication, problem authoring, runner, and judging features are future phases.
