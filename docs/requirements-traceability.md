# PBL Requirements Traceability Matrix

This matrix maps the requirements in `PBL.docx` to the development roadmap, a proposed owner, and objective verification evidence. Requirement IDs use the PBL section number as their prefix. Rows marked **Planned** or **In progress** are not evidence of implementation or passing tests.

## Ownership proposal

The proposal names **Abdul Moied Farooq (M1)** and **Ali Ateeq (M2)**. The assignments below are a working proposal based on work area, not a claim that the team has approved the split. The non-owner reviews the change; ownership should rotate for major feature slices so both members can explain the system. Confirm the assignments at the start of each phase and show both members' work through commits and pull-request reviews.

## Status definitions

- **Present** — artifact or decision is present in the repository; this does not imply all acceptance checks passed.
- **In progress** — implementation or evidence is incomplete.
- **Planned** — assigned to a future roadmap phase and not implemented yet.
- **Needs team evidence** — depends on team confirmation, a review, a run, or a final deliverable.

## Project rules and foundation

| ID | PBL requirement | Phase | Proposed owner | Verification / evidence | Status |
|---|---|---:|---|---|---|
| PR-01 | Team has exactly two students; named members are Abdul Moied Farooq and Ali Ateeq. | 0 | Both | Proposal names both members; instructor/team confirmation if required. | Present in proposal; confirm team status |
| PR-02 | Select a web stack and frontend approach. | 0 | Both | `proposal.docx` and `docs/phase-0-kickoff.md` record Django, PostgreSQL, Django templates/HTMX, Tailwind, and CodeMirror; both members confirm. | Present in proposal; team confirmation pending |
| PR-03 | Use a real database. | 1 | M1 | Compose starts PostgreSQL; integration tests use it; health check confirms connectivity. | In progress |
| PR-04 | Start the complete system with one `docker compose up` command; Docker is the only host prerequisite. | 1, 5 | M2 | Clean-machine README walkthrough and Compose end-to-end smoke test; verify all required services become ready. | In progress |
| PR-05 | Run student code on a self-hosted execution engine in Compose; never send it to a public compiler or paid execution API. | 5 | M2 | Architecture review, network-policy test, and runner integration tests show code stays in the local runner. | Done (Phase 5): only the `runner` service has the Docker socket and runs code in local containers with `--network none`; web/worker call it over the internal network. Smoke test 2026-12-16 shows network blocked |
| PR-06 | Use Git branches and pull requests, with meaningful commits from both members. | 0, throughout | Both | Git history and PRs show contributions and peer reviews from both named members. | Branch/PR workflow documented; current history is M1-only, M2 evidence pending |
| PR-07 | Record every significant AI development interaction and verify/correct AI output. | Throughout | Both | Dated entries in `docs/AI_USAGE_LOG.md`, linked to actual work and corrections. | In progress; log started |
| PR-08 | Keep credentials out of Git; use environment variables and `.env.example`. | 0–1 | M2 | `git ls-files` confirms `.env` is not tracked; focused key/private-key pattern scan returned no matches; complete repository secret scanner and clean setup are still required. | Partial; dedicated scan pending |

## Roles, authentication, problems, tests, and student experience

| ID | PBL requirement | Phase | Proposed owner | Verification / evidence | Status |
|---|---|---:|---|---|---|
| UR-01 | Enforce Admin, Teacher/Judge, and Student permissions on the server. | 2 | M1 | Role/permission tests cover allowed and denied server requests, including direct URL/API access. | In progress; tests pass in GitHub Actions (CI #7, `5eb8a1a`, 2026-12-14); manual browser acceptance pending |
| UR-02 | Admin has a separate sign-in page. | 2 | M1 | Authentication integration and browser test verifies separate route and access rules. | In progress; tests pass in GitHub Actions (CI #7, `5eb8a1a`, 2026-12-14); manual browser acceptance pending |
| UR-03 | Admin creates, edits, deactivates, and deletes teachers and students. | 2 | M1 | Admin account lifecycle API/UI tests cover each operation and authorization. | In progress; tests pass in GitHub Actions (CI #7, `5eb8a1a`, 2026-12-14); manual browser acceptance pending |
| UR-04 | Admin bulk-imports students from CSV. | 2 | M1 | CSV import tests cover valid rows, invalid rows, duplicates, and unauthorized access. | In progress; tests pass in GitHub Actions (CI #7, `5eb8a1a`, 2026-12-14); manual browser acceptance pending |
| UR-05 | Admin controls enabled languages and maximum time/memory limits. | 2, 5 | M1 | Settings tests prove limits/language allowlist are enforced by API and runner. | Planned |
| UR-06 | Admin controls AI and email settings. | 2, 7–8 | M1 | Settings tests verify toggles and configuration behavior; secrets remain server-side. | Planned |
| UR-07 | Admin monitors queued/running/failed jobs, worker status, and runner health. | 5–6 | M2 | Dashboard/API integration test reports queue, worker, and runner states, including failures. | Planned |
| UR-08 | Admin views all problems, tests, submissions, and important audit events. | 6 | M1 | Staff-role API/UI tests and audit-event tests cover the admin views. | Planned |
| UR-09 | Teacher creates, edits, publishes, and archives problems, public examples, and hidden cases. | 3 | M1 | Teacher workflow integration tests cover draft/edit/publish/archive and case management. | Done: draft/edit/archive/restore/cases accepted 2026-12-14; publishing now validates through the real runner (Phase 5, `judge.tests.RealRunnerPublishTests` passing 2026-12-16) |
| UR-10 | Teacher creates timed tests with selected problems, open/close times, duration, languages, submission limits, scoring, access code/password, and student assignment or code-based joining. | 4 | M1 | API and end-to-end tests cover configuration, assignment, code/password joining, and boundary cases. | Planned |
| UR-11 | Staff can view student code and hidden-test details; students cannot access hidden details. | 3, 6 | M2 | Hidden-data leak tests exercise every student endpoint/page, errors, and failed hidden submissions. | In progress; Phase 3 route matrix (anonymous/student/other teacher on every problem route, incl. error responses) passes locally; submission surfaces are Phase 4-6 |
| UR-12 | Teacher can view unsubmitted student drafts during and after a test. | 4, 6 | M1 | Role-aware API and browser tests verify draft visibility to staff and privacy from other students. | Planned |
| UR-13 | Teacher can rejudge a submission/problem, override marks, and write feedback. | 6 | M1 | Integration tests verify idempotent rejudge, override audit events, and feedback permissions. | Planned |
| UR-14 | Teacher controls result/standings release and exports results to CSV. | 6 | M1 | Release-gating and CSV tests verify students cannot view unreleased results. | Planned |
| UR-15 | Student registers or is invited by email and logs in. | 2, 8 | M1 | Account lifecycle and email integration/end-to-end tests. | Planned |
| UR-16 | Student sees assigned/available tests and joins with an access code when required. | 4 | M1 | Student API/browser tests cover assignment, code validation, and denied joins. | Planned |
| UR-17 | Student solves problems, runs public cases, and submits against public and hidden cases. | 4–5 | M1 (workflow), M2 (runner) | End-to-end solve-to-judge flow plus runner integration tests. | Planned |
| UR-18 | Student sees only their own submission history and released results/feedback. | 6 | M1 | Cross-student access tests and release-visibility end-to-end tests. | Planned |
| AUTH-01 | Email/password login with securely hashed passwords. | 2 | M1 | Authentication tests verify hash storage and successful/failed login behavior. | In progress; tests pass in GitHub Actions (CI #7, `5eb8a1a`, 2026-12-14); manual browser acceptance pending |
| AUTH-02 | Email verification and forgot/reset password flows. | 2, 8 | M1 | Token-expiry, single-use, recipient, and email-content tests. | In progress; tests pass in GitHub Actions (CI #7, `5eb8a1a`, 2026-12-14); manual browser acceptance pending |
| AUTH-03 | Secure sessions and rate limiting or lockout after repeated failed logins. | 2 | M2 | Session/CSRF tests plus login throttling tests at the configured threshold. | In progress; tests pass in GitHub Actions (CI #7, `5eb8a1a`, 2026-12-14); manual browser acceptance pending |
| PROB-01 | Problem fields: title, Markdown statement, input/output formats, constraints, difficulty, tags, time/memory limits, marks, per-language starter code, and draft/published status. | 3 | M1 | Model/API validation tests and teacher authoring workflow. | In progress; model/form/UI with limits pass locally (2026-12-14); Markdown is stored as source, safe rendering for students is Phase 4; CI pending |
| PROB-02 | At least two public examples per problem; students can see their input and expected output. | 3-4, 8 | M1 | Seed verification counts examples; student-page/API tests verify public examples render. | In progress; public cases supported and publish gate requires >= 2; student solve surface is Phase 4 |
| PROB-03 | At least eight hidden cases per problem, including edge and maximum-size cases; hidden input/expected output never reaches student surfaces or the sandbox. | 3, 5, 8-9 | M2 | Per-problem seed count/quality checks; exhaustive leak tests over student APIs/pages/errors; runner filesystem inspection. | In progress; hidden cases owner/admin-only with leak tests; runner receives stdin only, never expected output, and the sandbox reads input from stdin without writing it to disk (smoke test 2026-12-16); student-surface leak suite is Phase 9 |
| PROB-04 | Programs use standard input and standard output. | 5 | M2 | Per-language runner tests provide stdin and capture stdout. | Done (Phase 5): runner passes each case on stdin and returns stdout; verified in Python, C++, JavaScript (smoke test and real-runner publish tests 2026-12-16) |
| PROB-05 | Output comparison modes: exact, ignore trailing whitespace by default, token-by-token, and floating-point tolerance. | 3, 5 | M2 | Unit tests for every mode, edge cases, and configured tolerance. | In progress; all four modes and edge cases unit-tested and passing locally (2026-12-14); runner integration is Phase 5 |
| PROB-06 | Each test case has a point weight; judge chooses whether public cases count toward score. | 3, 6 | M1 | Scoring unit tests cover weighted cases with public scoring on/off. | In progress; points and public-case scoring setting stored; score calculation is Phase 6 |
| PROB-07 | Add test cases individually or upload ZIP, JSON, or CSV in bulk. | 3 | M1 | Import tests cover each format, malformed input, limits, and authorization. | In progress; single-case UI and bounded CSV/JSON/ZIP import/export with malformed-input, limit, round-trip, and authorization tests passing locally (2026-12-14); CI pending |
| PROB-08 | Before publication, run the judge's reference solution against every case within limits. | 3, 5 | M2 | Publish-guard integration test uses real runner and blocks on any failing/over-limit case. | Done (Phase 5): publish queues a Celery validation that runs the reference solution in the real sandbox and publishes only if every case passes and the problem is unchanged; `judge.tests.RealRunnerPublishTests` pass 2026-12-16 |
| PROB-09 | Reusable question bank supports reuse of problems across tests. | 3–4 | M1 | Database/API test attaches a reusable problem to multiple tests without duplicating cases. | In progress; owner-scoped problem bank with filters; attaching problems to tests is Phase 4 |
| SOLVE-01 | Split solve layout, statement/public examples, syntax-highlighted editor, language selector, and per-language starter code. | 4 | M1 | Browser tests verify layout, editor language selection, and starter-code loading. | Planned |
| SOLVE-02 | Show test problem list with not-attempted/attempted/solved status and server-clock countdown. | 4 | M1 | Timer/status unit tests and browser tests across reload and time boundaries. | Planned |
| SOLVE-03 | Run button supports public tests and optional custom input, showing input, expected/actual output, verdict, time/memory, compile/runtime errors. | 4–5 | M1 (UI), M2 (runner) | API and browser tests for public/custom runs and all displayed fields. | Planned |
| SOLVE-04 | Submit judges all cases and returns verdict/pass count/time/memory/errors without revealing hidden input or expected output. | 5–6 | M2 | Submission integration tests and hidden-data leak assertions for every failure type. | Planned |
| SOLVE-05 | Show queued/running/finished submission status through polling or WebSockets. | 4–5 | M1 | Queue integration and browser tests verify state transitions and recovery. | Planned |
| SOLVE-06 | Autosave per problem/language, restore after reload, and automatically submit saved work when time expires. | 4 | M1 | Persistence/browser tests cover switching, reload, expiry, and single automatic submission. | Planned |
| SOLVE-07 | Enforce run-per-minute, per-problem submission limit, and one in-progress submission per student/problem. | 4–5 | M2 | API concurrency and rate-limit tests verify limits cannot be bypassed by direct requests. | Planned |

## Execution engine, scoring, and AI features

| ID | PBL requirement | Phase | Proposed owner | Verification / evidence | Status |
|---|---|---:|---|---|---|
| RUN-01 | Support at least three listed languages, including Python and at least one compiled language. | 5 | M2 | Runner language matrix and integration tests for Python plus two other supported languages. | Done (Phase 5): Python 3.12, C++17 (g++), JavaScript (Node.js) run in the sandbox; real-runner publish tests pass in all three 2026-12-16 |
| RUN-02 | Queue submissions; compile if needed; run each case in a sandbox; collect stdout/stderr/exit code/time/memory; compare outside sandbox; store results. | 5 | M2 (runner), M1 (queue/data) | End-to-end worker/runner tests verify persisted measurements/verdicts and comparison boundary. | Planned |
| RUN-03 | Correct verdicts: Accepted, Wrong Answer, Compilation Error, Runtime Error, Time Limit Exceeded, Memory Limit Exceeded, Output Limit Exceeded, Internal Error. | 5 | M2 | Per-language verdict mapping tests; internal faults retry and are never attributed to students. | Planned |
| RUN-04 | Enforce wall/CPU time, memory, output, process-count, and compile-time limits. | 5 | M2 | Adversarial runner tests confirm each configured resource limit and verdict. | Done (Phase 5): CPU (RLIMIT_CPU) and wall timers, cgroup memory, 1 MiB output cap in the launcher, `--pids-limit 64`, 15 s compile limit; smoke test 2026-12-16 produced TLE/MLE/OLE and contained a fork bomb; engine test suite is Phase 9 |
| RUN-05 | Every run uses a fresh disposable container, no network, non-root, read-only root plus small writable workspace, resource/process limits, and dropped capabilities. | 5 | M2 | Container configuration review and malicious-code tests inspect identity, mounts, capabilities, limits, network, and cleanup. | Planned |
| RUN-06 | Student code cannot access host, database, application secrets, or test files; hidden inputs/expected outputs stay outside sandbox and enter only through stdin. | 5 | M2 | Threat model, hidden-case filesystem inspection, and malicious read/secret/network tests. | Planned |
| RUN-07 | Web app has no Docker socket; document/reduce runner container-control risk. | 5 | M2 | Compose mount inspection plus threat model for runner control boundary. | Done (Phase 5): Compose mounts the socket only into `runner`; runner requires a 32+ char bearer token, validates every request, caps concurrency, and reaps sandbox containers; residual risk recorded for the threat model (Phase 10) |
| RUN-08 | Queue concurrency is configurable; retry internal errors; recover stuck work; preserve submissions across restart; overload slows judging without crashing web. | 5, 9 | M1 | Worker retry/restart/idempotency integration tests and load simulation. | Planned |
| RUN-09 | Judge chooses stop at first failed case or run all cases. | 3, 5 | M2 | Runner behavior tests for both settings and stored per-case results. | Planned |
| SCORE-01 | Support partial weighted score and all-or-nothing score. | 6 | M1 | Unit tests for full, partial, zero, and weighted outcomes. | Planned |
| SCORE-02 | Judge chooses best or last submission and optional wrong-attempt penalty. | 6 | M1 | Scoring tests across submission order and penalties. | Planned |
| SCORE-03 | Combine execution and AI scores using per-problem weights, including AI disabled/0% mode. | 6–7 | M1 | Score-combination tests validate weight boundaries and AI-off behavior. | Planned |
| SCORE-04 | Flag strong disagreement between execution and AI for teacher review. | 6–7 | M1 | Integration tests for pass/AI-flag and fail/AI-positive disagreement paths. | Planned |
| SCORE-05 | Show AI feedback to students only after release and if judge permits. | 6–7 | M1 | Release and per-test setting authorization tests. | Planned |
| SCORE-06 | Teacher can override any score and add feedback; students see results only after release. | 6 | M1 | Audit and role/access integration tests. | Planned |
| SCORE-07 | Optional switchable leaderboard and analytics: acceptance, average score, distribution, common verdicts. | 6 | M1 | Analytics calculation tests and visibility/toggle tests. | Planned |
| AI-01 | After execution, send approved problem context, constraints, marking notes, code/language, and limited execution summary to an LLM; never send hidden inputs/expected outputs. | 7 | M1 | Mock-provider contract tests inspect complete payload and assert hidden data/identity are absent. | Planned |
| AI-02 | AI judge returns validated JSON with assessment, score, reasoning, issues, time/space complexity, readability/quality, and confidence. | 7 | M1 | Schema and value validation tests for valid, malformed, and invalid responses. | Planned |
| AI-03 | AI checks hard-coded/public-example special cases, ignored constraints, inefficient approaches, and cheating attempts; flags concerns even if tests pass. | 7 | M1 | Mocked-provider scenario tests for each issue and teacher-review flag. | Planned |
| AI-04 | Teacher AI test assistant proposes edge inputs; expected outputs come from reference solution; teacher approves before adding. | 7 | M2 | Tests verify generated expected values are discarded, reference runner computes outputs, and cases require approval. | Planned |
| AI-05 | Optional student hints are limited and logged. | Optional after 7 | M1 | If included: usage-limit, logging, and no-full-solution tests. | In progress: `assessments/hints.py`, `assessments/tests_hints.py`; review and browser check pending |
| AI-06 | Use documented prompting approaches (CLEAR, few-shot, role/instruction) and version prompt templates. | 7 | M1 | Versioned prompt files and prompt review against course method. | Planned |
| AI-07 | Validate AI output, retry invalid output, then mark unavailable. | 7 | M1 | Mock-provider tests for malformed/invalid output and bounded retry/unavailable state. | Planned |
| AI-08 | AI outage/slow/rate limit never blocks execution verdict; bounded retries; score on execution only and flag manual review if AI unavailable. | 7 | M1 | Mock timeout/provider/rate-limit integration tests assert execution result persists and review flag set. | Planned |
| AI-09 | Treat student code as untrusted prompt input and test prompt injection. | 7 | M1 | Mocked injection tests assert system instructions/data boundaries and expected review behavior. | Planned |
| AI-10 | Audit model, prompt version, and raw response; never send names/emails; admin can switch AI features off/on. | 2, 7 | M1 | Audit/privacy payload tests and admin toggle tests. | Planned |

## Email, integrity, security, reliability, and usability

| ID | PBL requirement | Phase | Proposed owner | Verification / evidence | Status |
|---|---|---:|---|---|---|
| EMAIL-01 | Configure SMTP through environment variables. | 1, 8 | M2 | `.env.example` and settings tests; no credentials committed. | In progress |
| EMAIL-02 | Send invitation/welcome, verification, reset, test assignment/reminder, submission receipt, and result-release emails. | 8 | M2 | Fake-transport tests verify each recipient, subject, body, and trigger. | Planned |
| EMAIL-03 | Send email in background with retries; failures do not block user actions; log sent/failed messages. | 8 | M2 | Queue/fake-transport tests simulate transient/permanent failure and inspect logs. | Planned |
| EMAIL-04 | Include Mailpit or MailHog in Compose for development/demo. | 1 | M2 | Compose startup and SMTP/HTTP health smoke test. | In progress |
| INT-01 | Recommended: record tab switches, focus loss, paste, fullscreen exit; show events to judge and notify students. | Optional (after 6) | M1 | If implemented: browser event and notice tests; avoid claiming monitoring if not present. | Not committed to scope |
| SEC-01 | Protect against OWASP Top 10, including SQL injection, XSS, CSRF, broken access control, and insecure direct object references. | 2, 9 | M2 | Security tests, dependency/static analysis, ZAP report, and documented fixes. | Planned |
| SEC-02 | Validate input, set security headers, and keep API keys server-side. | 2, 7 | M2 | Validation/header tests and secret/config review. | Planned |
| REL-01 | Health endpoint reports database, queue, and runner status; use structured logs and friendly error pages. | 1, 5, 8 | M2 | Health integration checks for each dependency; log/error-page tests. | In progress; `/health/` reports database, queue, worker, runner and mail (runner check added Phase 5, verified ok on the running stack 2026-12-16); structured logs/error pages Phase 8 |
| PERF-01 | At 50 concurrent students, remain responsive with median typical submission-to-verdict under 10 seconds. | 9 | M2 | 50-user simulation report includes median/p95, request success, queue/verdict times, and resource use. | Planned |
| UX-01 | Responsive interface, especially usable on a laptop. | 4, 10 | M1 | Browser checks at supported viewport sizes and documented usability review. | Planned |

## Containerization, DevOps, and seed data

| ID | PBL requirement | Phase | Proposed owner | Verification / evidence | Status |
|---|---|---:|---|---|---|
| DEV-01 | Multi-stage web Dockerfile and non-root application user. | 1 | M2 | Dockerfile review and container inspection confirm final image uses non-root user. | In progress; current Dockerfile is not multi-stage |
| DEV-02 | Compose includes web, database, judge worker, runner, and mail catcher; Redis is optional; runner uses prebuilt language images. | 1, 5 | M2 | `docker compose config`, clean-stack smoke test, and runner image review. | Done for services: Compose has web, db, worker, runner, redis, mailpit; `up --build --wait` healthy on the isolated project 2026-12-16; clean fresh-project test is Phase 9 |
| DEV-03 | Named database volume and service health checks. | 1 | M2 | Compose config plus CI restart persistence test and service health output. | In progress |
| DEV-04 | `.env.example` lists every configuration setting. | 1, 5–8 | M2 | Compare settings/config reads against `.env.example`; automated missing-setting check. | In progress; more settings will be added with features |
| DEV-05 | Migrations are explicit, documented, and run from a container. | 1 | M1 | README migration command and clean-database migration smoke test. | In progress; startup currently auto-runs migrations |
| SEED-01 | Provide a container-runnable seed command for a fresh database. | 8 | M1 | Seed command integration test from empty database. | Planned |
| SEED-02 | Seed admin, at least 2 judges, at least 10 students, at least 10 problems, 2 public and 8 hidden cases/problem, starter code for every language, reference solutions, ready-to-use test with code/assignments, and varied sample submissions. | 8 | M1 | Seed completeness test counts and validates all required records and relationships. | Planned |
| SEED-03 | Seed is idempotent and supports essentials-only seeding separately from opt-in demo data. | 8 | M1 | Run twice and compare counts; test essentials and explicit demo modes separately. | Planned |
| SEED-04 | No hard-coded default passwords; admin credentials come from environment; production seed refuses missing admin password; demo accounts require explicit opt-in. | 8 | M2 | Seed safety tests and repository secret scan. | Planned |
| CI-01 | CI runs on every push and PR: install, lint, all tests, coverage threshold, dependency/image vulnerability scans, then build. | 1, 9 | M2 | Required CI workflow and successful run artifact for each check. | In progress; current branch adds lint/test/smoke, scans and coverage remain planned |
| CI-02 | Publish image only from main after all checks pass. | 9 | M2 | Workflow condition and release test/review; no publish from PR/feature branches. | Planned |
| CI-03 | Include at least one AI-powered pipeline step. | 9 | M1 | Workflow configuration and safe test/review of AI step. | Planned |
| DOC-01 | README enables clean setup, run, test, and troubleshooting from scratch. | 1, 10 | M1 | Clean-checkout walkthrough by the other member; record commands/results and fix gaps. | In progress |

## Testing requirements

| ID | PBL requirement | Phase | Proposed owner | Verification / evidence | Status |
|---|---|---:|---|---|---|
| TEST-01 | Unit tests for output comparisons, verdict mapping, scoring, timer/test status, permissions, and AI response validation. | 3–7 | M2 | Named unit-test suites and CI test report. | In progress; Phase 2 auth/role tests added, remaining suites planned |
| TEST-02 | Integration/API tests cover every endpoint, success/failure, wrong-role access, and students cannot reach staff features or read another student's code/submissions. | 2–6 | M2 | Endpoint inventory cross-linked to API tests; cross-user/role denial tests. | In progress; Phase 2 route tests added, remaining endpoints planned |
| TEST-03 | Hidden-test leak test covers every student endpoint/page, errors, and failed-hidden results. | 3, 5, 9 | M2 | Automated payload/page scans seeded with unique hidden markers. | Planned |
| TEST-04 | Every supported language produces Accepted, Wrong Answer, Compilation Error, Runtime Error, TLE, MLE, and OLE in runner tests. | 5 | M2 | Language-by-verdict test matrix; unsupported verdicts explicitly documented if platform constraints prevent a case. | Planned |
| TEST-05 | Malicious tests: infinite loop, fork/process bomb, memory bomb, huge output, host/env reads, network, disk fill, test-file discovery/read; platform survives and submissions remain isolated. | 5, 9 | M2 | Adversarial sandbox suite and machine-readable results for each attack. | Planned |
| TEST-06 | Mocked AI tests: valid/malformed/invalid JSON, timeout, provider failure, rate limit, prompt injection; AI judge correct/wrong/hard-coded-public/disagreement scenarios. No real provider in tests. | 7 | M1 | Mock-provider test report and assertion that no live provider is configured. | Planned |
| TEST-07 | Fake email transport tests verify recipient/subject/content for each type and failure behavior. | 8 | M2 | Email test report and Mailpit smoke evidence. | Planned |
| TEST-08 | Browser end-to-end journey: admin creates judge/student; teacher creates problem/cases/test; student runs/submits; judge releases; student sees result. | 4, 6, 9 | M1 | Playwright/Cypress/Selenium run artifact in CI. | Planned |
| TEST-09 | Security tests include ZAP baseline, findings/fixes, XSS, SQL injection, access control, and rate limiting. | 2, 9 | M2 | ZAP report, regression tests, and security findings disposition. | Planned |
| TEST-10 | Configurable concurrent simulation executes realistic accepted/wrong/compile/runtime/TLE/malicious mix while judge users inspect submissions/standings. | 9 | M2 | One-command simulation script with configurable virtual-user count. | Planned |
| TEST-11 | Simulation validates verdicts, hidden-data privacy, no lost/duplicate jobs, an AI result per submission (mock allowed), expected emails, and reports users/requests/success/queue wait/verdict median+p95/errors/container CPU+memory and analysis. | 9 | M2 | Machine-readable report plus short analysis attached to deliverables. | Planned |
| TEST-12 | Seed test verifies all records, each reference solution against its cases through real runner, and idempotency. | 5, 8 | M1 | Seed verification suite uses real execution service and double-run counts. | Planned |
| TEST-13 | Backend line coverage is at least 70%, reported automatically in CI. | 9 | M2 | Coverage artifact and enforced CI threshold. | Planned |
| TEST-14 | Test-case document includes ID, requirement, steps, expected/actual result, pass/fail; identifies AI-generated tests and corrections. | 10 | M1 | Completed test-case document cross-linked to this matrix. | Planned |
| TEST-15 | All tests run in CI and inside the container. | 9 | M2 | CI job list and container test command; verify same suite runs in both contexts. | Planned |

## AI usage, responsible AI/security report, and final deliverables

| ID | PBL requirement | Phase | Proposed owner | Verification / evidence | Status |
|---|---|---:|---|---|---|
| LOG-01 | AI usage log records date, tool, task/prompt, output summary, errors/omissions, and corrections. | Throughout | Both | `docs/AI_USAGE_LOG.md` contains a real entry for each significant use. | In progress |
| LOG-02 | Log contains at least five genuine AI mistakes/insecure/hallucinated-code examples, with detection and fixes. | Throughout, review in 10 | Both | Five dated, independently verifiable entries linked to code/tests/commits. | Planned; do not fabricate examples |
| LOG-03 | Compare at least two AI tools on the same task and record conclusion. | 10 | Both | Reproducible side-by-side log entry with same prompt/task and judged outputs. | Planned |
| LOG-04 | Record AI judge prompt evolution and results on sample submissions. | 7, 10 | M1 | Versioned prompts plus sample-result table and analysis. | Planned |
| REPORT-01 | Responsible AI/security report is 3–5 pages and covers fairness across styles/languages/comments/verbosity with measured agreement. | 10 | M1 | Report includes controlled samples, agreement metrics, and limitations. | Planned |
| REPORT-02 | Report explains AI test-case reliability, detection of bad/missing edge cases, and reference-computed expected outputs. | 10 | M2 | Report links test-assistant examples to reference-run evidence. | Planned |
| REPORT-03 | Report covers transparency, student notice, teacher oversight/override, disagreement flags, integrity limits, and privacy including hidden-data exclusion. | 10 | M1 | Data-flow description, notice/override evidence, payload tests, and limitations. | Planned |
| REPORT-04 | Report includes sandbox threat model, controls, ZAP/static-analysis findings, and fixes. | 5, 9–10 | M2 | Threat/control table and security scan reports with dispositions. | Planned |
| DEL-01 | Deliver repository link and commit history evidencing both members' contributions. | 10 | Both | Repository URL, branch/PR history, and contributor review. | Needs team evidence |
| DEL-02 | Deliver Compose-running system and full setup README. | 10 | M2 | Clean-machine startup and demo evidence. | Planned |
| DEL-03 | Deliver seed command/data with ten complete problems, demo users, ready test, and sample submissions. | 8, 10 | M1 | Seed verification output and demonstration walkthrough. | Planned |
| DEL-04 | Deliver automated tests, coverage report, and test-case document. | 9–10 | M2 | CI artifacts and completed test-case table. | Planned |
| DEL-05 | Deliver CI configuration and successful-run link. | 9–10 | M2 | Required checks pass on main/PR; link recorded in final README/report. | In progress |
| DEL-06 | Deliver AI Usage Log. | Throughout, final in 10 | Both | Reviewed log meets all required content and examples. | In progress |
| DEL-07 | Deliver Responsible AI/Security Report with ZAP and simulation reports attached. | 10 | Both | Final report and referenced evidence artifacts. | Planned |
| DEL-08 | Final live demo includes a malicious submission safely contained. | 10 | Both | Demo checklist, captured verdict, and evidence sandbox remained healthy. | Planned |

## Phase 0–1 gate status

| Gate | Evidence needed | Current status |
|---|---|---|
| Every PBL requirement is mapped to a phase, proposed owner, and verification evidence. | This matrix. | Mapped; owner proposal is recorded in `docs/phase-0-kickoff.md` and awaits both members' confirmation. |
| Both members agree on stack, workflow, ownership, and first assignments. | Team kickoff record and task assignments. | Decisions and proposed assignments are documented; M2 confirmation is pending. |
| Both members can clone, install/use agreed tooling, run the app, and explain their tasks. | Other-member clean-checkout walkthrough. | M2 verification has not been recorded. Local Docker daemon is unavailable in this environment. |
| No secrets are tracked. | `git ls-files` and secret scan. | `.env` is not tracked; `.env.example` is tracked; focused credential-pattern scan found no matches. A dedicated repository secret scanner remains pending. |
| Phase 1 stack, migrations, health checks, tests, lint, and image build pass. | Updated GitHub Actions run and clean Compose smoke test. | Implementation is on `phase-1/acceptance-checks`; confirm the latest Actions run and clean Compose walkthrough. |

Do not mark Phase 0 or Phase 1 complete until the corresponding gate evidence is recorded and both members review the result.

## Phase 2 gate status

| Gate | Evidence needed | Current status |
|---|---|---|
| Email-based accounts, verification, password reset, and separate staff sign-in work. | `accounts` app tests and a Compose/Mailpit check. | Tests pass in GitHub Actions (CI #7, `5eb8a1a`). Manual Mailpit/browser check pending. |
| Roles are enforced on server routes; admin account lifecycle and CSV import are restricted to administrators. | Role denial tests, admin form/action tests, and CSV validation tests. | Tests pass in GitHub Actions (CI #7, `5eb8a1a`). |
| Login throttling covers both normal and Django admin sign-in; sessions/CSRF/security headers are configured. | Repeated-failure tests against both sign-in routes and session/security-header tests. | Tests pass in GitHub Actions (CI #7, `5eb8a1a`). |
| Important account and authentication actions are audited. | Audit-event assertions for login, registration, email verification, password reset, account changes, and CSV imports. | Audit assertions pass in GitHub Actions (CI #7, `5eb8a1a`). |
| Initial administrator can be created safely. | Run `docker compose exec web python manage.py createsuperuser` on a fresh database and verify Admin role/verified email. | Command is documented; requires a working Docker engine and manual execution. |

Phase 2 local verification on 2026-12-14: clean namespaced Compose stack started and migrated; Django system check passed; `makemigrations --check --dry-run` reported no changes; all 20 Django tests passed. GitHub Actions CI #7 passed on `phase-2/accounts-security` at commit `5eb8a1a` ("Pin Ruff and fix import order", 2026-12-14). Ruff 0.17.7 (the version CI's unpinned `pip install ruff` now installs) reports I001 import-order findings in committed Phase 2 files `accounts/signals.py`, `accounts/urls.py`, and `accounts/views.py`, so Abdullah added commit `5eb8a1a` on the Phase 2 branch, which sorts those imports, adds `ruff.toml`, and pins Ruff 0.17.7 in CI. Manual browser acceptance of Phase 2 is still pending.

## Phase 3 gate status

| Gate | Evidence needed | Current status |
|---|---|---|
| Teachers can create/edit problem drafts with formats, limits, difficulty/tags, marks, comparison rules, starter code, and reference solution. | Model/form/browser workflow and validation tests. | Automated tests pass locally and in CI on merge (PR #2). HTTP walkthrough against the running stack passed (2026-12-14). |
| Teachers can add/edit/delete and import/export public/hidden cases without cross-role or cross-owner disclosure. | Case CRUD/import/export tests and wrong-role/wrong-owner denial checks. | Tests pass locally (2026-12-14): route matrix for anonymous users, students, and other teachers (403/302, no hidden strings, no state change); malformed imports return 400; exports round-trip. Confirmed again over HTTP on the running stack (2026-12-14). |
| Each comparison mode behaves as specified. | Unit tests for exact, trim, tokens, and float, including edge cases. | Tests pass locally (2026-12-14). |
| Publishing cannot bypass reference-solution validation. | Publish attempts before the runner exists stay draft and report the missing runner; the gate blocks on any failing/over-limit case. | Fail-closed in production (`UnavailableRunner`); gate logic tested with a fake runner. **Real-runner publication acceptance is blocked on Phase 5.** |

Phase 3 local verification on 2026-12-14 (Claude Code, isolated Compose project `ocjp-phase2-test`): image rebuilt; `manage.py check` reported no issues; `makemigrations --check --dry-run` reported no changes; `manage.py test` ran 60 tests, OK; Ruff 0.17.7 (throwaway `python:3.12-slim` container) passed. The Phase 3 changes are uncommitted on `phase-3/problem-authoring`.

M2 review: Abdullah reported on 2026-12-14 that Ali (M2) reviewed and confirmed the Phase 3 work. The review was verbal; no written PR review is on record yet. Add the PR link when one exists.

Phase 3 was merged to `main` via PR #1 (Phase 2) and PR #2 (Phase 3), merge commit `d145a12`.

Running-stack walkthrough on 2026-12-14 (Claude Code, `ocjp-phase2-test`, `DEBUG=True` dev server): a script inside the web container drove real HTTP requests with throwaway accounts, then deleted them. 16/16 checks passed:
- teacher sign-in and the problem-bank link;
- create form (empty tags) and creating a draft;
- adding a public and a hidden case;
- JSON import, plus a malformed import rejected with 400;
- CSV export;
- publish refused, with the problem staying draft;
- archive, then restore;
- student gets 403 on the bank, detail, export, and edit pages, with no hidden input/output in any response;
- another teacher gets 403;
- anonymous visitor redirected to sign-in;
- audit events recorded.

This was a scripted HTTP check, not a visual review of the pages. Abdullah separately confirmed student sign-in and the student area in a browser.

**Phase 3 status: accepted for everything that does not depend on the runner.** The remaining gate item, publishing only after the reference solution passes every case through the real runner, is re-tested in Phase 5.