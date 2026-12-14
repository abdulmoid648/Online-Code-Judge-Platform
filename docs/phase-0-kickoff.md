# Phase 0 kickoff and closeout

This note records the Phase 0 decisions already in project documents and the remaining checks. The work split below is a proposal for the two members to confirm; it is not evidence that Ali has accepted or completed his tasks.

## Team and product foundation

- Team: Abdul Moied Farooq (M1) and Ali Ateeq (M2), as listed in `proposal.docx`.
- Product: Online Code Judge Platform, as scoped by `PBL.docx` and `proposal.docx`.
- Proposed stack: Django and PostgreSQL; Django templates/HTMX, Tailwind, and CodeMirror; Celery with Redis; Docker Compose; Mailpit; GitHub Actions.
- Runner choice: self-hosted runner service in Compose. Runner design and sandbox security are Phase 5 work; no student code is sent to an external judge.
- Requirement inventory: `docs/requirements-traceability.md` maps the PBL requirements to phases, proposed owners, and verification evidence.

## Git and review workflow

1. Keep `main` as the integration branch; do not commit directly to it.
2. Create a short-lived branch such as `phase-2/authentication` or `phase-3/problem-authoring`.
3. Keep each PR focused and runnable. The other member reviews the design, tests, and security boundary before merge.
4. Each member authors meaningful commits and reviews work. Rotate primary ownership for major feature slices so both members understand the system.
5. Record acceptance evidence and update the traceability row before calling a phase complete.

The current `phase-1/acceptance-checks` branch contains the foundation and CI work. Its updated workflow still needs a successful Actions run before its acceptance status changes.

## Proposed first assignments

| Member | First task | Review / evidence |
|---|---|---|
| M1 — Abdul Moied Farooq | Maintain the Django health endpoint and its unit tests; fix any failures from the current CI run. | Commit the code and explain how each dependency health check works. |
| M2 — Ali Ateeq | Independently clone `phase-1/acceptance-checks`, follow the README, run the Compose stack, and review the workflow/Compose changes. Report exact commands and results; open a focused fix PR if needed. | This is the clean-checkout acceptance evidence and first independent review. |
| Both | Confirm the proposed stack, ownership, branch/PR rules, and whether optional integrity monitoring is in scope. | Record any changes in this note and the traceability matrix. |

These are proposed assignments. Phase 0 remains open until both members confirm them and M2 completes the independent setup/review.

## Clean-checkout verification checklist

Run from a fresh clone on a machine with Docker Desktop and Compose available:

```powershell
git clone https://github.com/abdulmoid648/Online-Code-Judge-Platform.git
cd Online-Code-Judge-Platform
git switch --track origin/phase-1/acceptance-checks
Copy-Item .env.example .env
docker compose up --build --wait
Invoke-RestMethod http://localhost:8000/health/
```

Expected health response has `status: ok` and `database`, `queue`, `worker`, and `mail` checks set to `ok`. Open `http://localhost:8025/` to confirm Mailpit is reachable. Then stop the stack with `docker compose down`; the named database volume remains unless `-v` is supplied.

Record the tester, date, exact command results, and any fixes below. Do not check these boxes based on a CI image build alone.

- [ ] M2 completed the clean-clone setup and confirmed the app/health endpoint.
- [ ] M2 reviewed the Phase 1 pull request; review comments were resolved.
- [ ] Both members confirmed the stack and proposed first assignments.
- [ ] A successful CI run includes lint, Django checks/tests, Compose startup, health, and persistence checks.
- [ ] A repository secret scan completed; `.env` is not tracked.

### Verification record

| Tester | Date | Commands/results | Issues and corrections |
|---|---|---|---|
| Pending | Pending | Pending | Pending |
