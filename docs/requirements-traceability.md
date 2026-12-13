# Requirements traceability

| Requirement | Phase | Verification | Status |
|---|---:|---|---|
| Clean start using one Docker Compose command | 1 | CI starts the Compose stack and waits for healthy services | Pending next CI run |
| Django, PostgreSQL, Redis/Celery, and Mailpit development services | 1 | Compose config validation and stack startup | Pending next CI run |
| Database, queue, worker, and Mailpit health endpoint | 1 | Django tests plus HTTP smoke check | Pending next CI run |
| Database data survives service restart | 1 | CI writes a probe row, restarts PostgreSQL, and reads it back | Pending next CI run |
| CI installs dependencies, lints, tests, and builds the image | 1 | GitHub Actions job | Pending next CI run |
| Health-aware database migrations on a fresh stack | 1 | Compose startup smoke check | Pending next CI run |
| Ten seeded problems | 8 | Seed verification test | Planned |
| At least eight hidden cases per problem | 8 | Count test and leak tests | Planned |
| Five genuine AI mistake/fix examples | Throughout | Dated AI usage log evidence | Planned |
| Simulation verifies verdicts, privacy, no duplicates/loss, AI, email, performance | 9 | Simulation report | Planned |
| At least 70% backend coverage | 9 | CI coverage artifact/threshold | Planned |
