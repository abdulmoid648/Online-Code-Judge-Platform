# PBL requirements audit

**Date:** 2026-12-24 (revision 3: revision 2 corrected after Ali's review of PR #11). **Source of requirements:** the instructor's `PBL.docx` (Online Code Judge Platform). **Repository state:** `main` at `a5597d1` (PR #9 merged).

This audit checks every PBL requirement against the repository and against evidence that has actually been produced.

**Previous and current verification.**
- **Current verification (2026-12-24):** code inspection only. Docker Desktop was not running, so nothing was executed for this audit. Every **Code inspected** label refers to this inspection, and **(2026-12-24)** marks the findings added in revision 2.
- **Previous verification:** every other label refers to evidence recorded earlier, with its date. None of it was repeated for this audit.

## How to read this

**Status**
- **Complete**: implemented, with at least one form of evidence beyond reading the code.
- **Unverified**: implemented in code, but nothing has exercised it yet. Never counted as complete.
- **Partial**: some of the requirement is implemented or verified; the gap is described.
- **Missing**: not implemented.
- **Optional** (a marker, not a status): the PBL calls the feature optional. It is still counted under its status but is **not a grading blocker**.

**Evidence labels**
- **Code inspected**: the implementation was read on 2026-12-24; nothing ran it.
- **Automated test passed**: covered by a Django test that passed in the Docker container. Previous verification: the last full run was 171 tests, OK, 0 skipped, on 2026-12-23 (branch `final/integrity`, merged into `main`). The runner-backed engine and malicious tests skip when the runner is unreachable; that run reported no skips.
- **Runtime Docker test passed**: exercised against the running Compose stack, outside the test suite. Previous verification:
  - sandbox smoke test, 2026-12-16;
  - seed run twice by Abdul Moied, 2026-12-16, and by Ali (date not recorded);
  - `/health` check;
  - live AI-judge run with `llama3.2:1b`, 2026-12-16.
- **Browser test passed**: checked by hand in a browser by Abdul Moied. Previous verification: a click-through and problem create and publish, both on 2026-12-16 (dates are in Pakistan time, +0500; revision 2 wrongly dated the problem check 2026-12-18).
- **CI passed**: the GitHub Actions workflow (lint, Django checks, `docker compose up --wait`, full test suite, `/health`, restart check) was green on the PR that merged it (latest: PR #9).
- **Evidence missing**: nothing has been produced yet.

A requirement may carry several labels. An item with only **Code inspected** is at most **Unverified**.

One exception, stated openly: for process and documentation requirements (1.1, 1.6, 1.7, 7.1, 7.2, 9.1, 9.6) the deliverable *is* the document or the Git history. Inspecting it is the verification, so **Code inspected** is enough for them to count as Complete, but only when the inspection shows the requirement is actually met.

---

## 1. Project rules

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 1.1 | Team of exactly two | Complete | Code inspected (Git history): commits from both members (Ali: `aa02d66`, `2f316c7`) |
| 1.2 | Real database (PostgreSQL) | Complete | Runtime Docker test passed (2026-12-16); CI passed |
| 1.3 | Whole system starts with `docker compose up`, only Docker on the host | Complete | Runtime Docker test passed (2026-12-16); CI passed (`up --wait`) |
| 1.4 | Execution self-hosted, no public compiler | Complete | Code inspected; Runtime Docker test passed (sandbox smoke test 2026-12-16) |
| 1.5 | Option A own sandboxed runner, or B documented and tested | Complete | Runtime Docker test passed (2026-12-16); Automated test passed (`judge/tests_engine.py`, 2026-12-23) |
| 1.6 | Git with commits from every member, branches and PRs | Complete | Code inspected (GitHub, 2026-12-24): PRs #1–#11 on feature branches; commits from both members. Ali authored PRs #8 and #10, which were merged without a review. Ali submitted formal reviews on PR #7 (comment) and PR #9 (changes requested, then approved); on PR #6 he left a comment, not a review. The PBL asks for commits, branches and PRs, not reviews, so the status stays Complete |
| 1.7 | Every significant AI use logged | Partial | Code inspected (2026-12-24): `docs/AI_USAGE_LOG.md` has **13 entries** (revision 2 wrongly said 20). Not logged: the live AI-judge run with `llama3.2:1b` (2026-12-16), the assistant parser fix `5cbade4` (2026-12-16), and the fixes made after Ali's review of PR #9 (2026-12-23) |
| 1.8 | No secrets in the repo; `.env.example` | Partial | Code inspected (`.env` and course files gitignored). **Evidence missing:** no secret scan has been run (gitleaks is planned in CI scanning) |

## 2. Roles

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 2.1 | Access control enforced on the server | Complete | Automated test passed (role and permission tests in every app, 2026-12-23); CI passed |
| 2.2 | Admin has a separate login page | Complete | Code inspected (`RoleRestrictedAdminSite` at `/admin/`); Browser test passed (admin signed in, 2026-12-16) |
| 2.3 | Admin creates, edits, deactivates and deletes teachers and students | Complete | Automated test passed (2026-12-23); Browser test passed (2026-12-16) |
| 2.4 | Admin bulk-imports students from CSV | Complete | Automated test passed (`accounts/tests.py`, 2026-12-23). Not tried in the browser |
| 2.5 | Admin controls platform settings: enabled languages, max time and memory limits, AI on or off, email settings | Partial | Code inspected: these are environment variables only; **no settings page or model** |
| 2.6 | Admin monitors queued, running and failed submissions, worker status, runner health | Partial | Browser test passed (queue page, 2026-12-16). Gap: there is no "failed" status (platform faults end as the Internal Error verdict) |
| 2.7 | Admin views all problems, tests and submissions | Partial | Problems: Automated test passed (`test_admin_can_review_and_manage_problem_bank`, `test_owner_and_admin_see_hidden_cases`, 2026-12-23); the admin-only queue page is also tested. **Evidence missing:** no test that an admin can view every test (assessment) or every student's submissions |
| 2.8 | Admin views an audit log (logins, account changes, releases, overrides, rejudges) | Partial | Automated test passed (`accounts/tests.py`, 2026-12-23): login succeeded and failed, email verified, password reset, account created, updated, deactivated and deleted, and students imported from CSV. Code inspected: events are viewed in the Django admin. **Evidence missing:** no test of the release, override and rejudge events, and no browser check of the admin list |
| 2.9 | Teacher creates, edits, publishes and archives problems with public and hidden cases | Complete | Automated test passed (2026-12-23); Browser test passed (create and publish, 2026-12-16) |
| 2.10 | Teacher creates a test: problems, window, duration, languages, submission limits, scoring mode, access code and password, assignment | Complete | Automated test passed (`assessments/tests.py` and the time zone test from PR #10, 2026-12-23) |
| 2.11 | Teacher views all submissions with code, verdict, per-case results, AI assessment; staff see hidden details | Complete | Automated test passed (2026-12-23); Browser test passed (2026-12-16) |
| 2.12 | Teacher sees students' unsubmitted drafts during and after a test | Missing | Code inspected: no staff view of `Draft` |
| 2.13 | Teacher rejudges a submission or a whole problem | Partial | One submission: Automated test passed (`test_rejudge_starts_a_new_generation`, 2026-12-23). **Evidence missing:** no test of `rejudge_problem` (a whole problem), and neither was tried in the browser |
| 2.14 | Teacher overrides marks and writes feedback | Complete | Automated test passed (2026-12-23); Browser test passed (override to 90, 2026-12-16) |
| 2.15 | Teacher decides when results and standings are released | Partial | Results: Automated test passed (2026-12-23), Browser test passed (2026-12-16). Standings exist only with the optional leaderboard (3.5.8), so this gap is **non-blocking** |
| 2.16 | Teacher exports results to CSV | Missing | Code inspected: only test cases can be exported |
| 2.17 | Student registers or is invited by email, then logs in | Complete | Automated test passed (`accounts/tests.py`, 2026-12-23) |
| 2.18 | Student sees assigned and available tests, joins with an access code | Complete | Automated test passed (2026-12-23); Browser test passed (2026-12-16) |
| 2.19 | Student sees own history, and results and feedback after release | Complete | Automated test passed (2026-12-23); Browser test passed (history, 2026-12-16). The released score as seen by the student was not screenshotted |

## 3.1 Authentication and accounts

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 3.1.1 | Email and password login, hashed passwords | Complete | Automated test passed (2026-12-23) |
| 3.1.2 | Email verification, forgot and reset password by email | Complete | Automated test passed (`mail.outbox` checks, 2026-12-23) |
| 3.1.3 | Secure sessions, rate limiting or lockout after failed logins | Complete | Automated test passed (Redis-backed throttle, also through the admin login, 2026-12-23) |

## 3.2 Problems and test cases

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 3.2.1 | Problem fields: title, Markdown statement, I/O format, constraints, difficulty, tags, limits, marks, starter code per language, status | Complete | Automated test passed (2026-12-23); Browser test passed (2026-12-16) |
| 3.2.2 | At least two public cases, visible in the solve view | Complete | Automated test passed (publish gate, 2026-12-23); Browser test passed (2026-12-16) |
| 3.2.3 | Hidden cases never reach a student: API, page source, JS, errors, logs, sandbox files | Complete | Automated test passed (`submissions/tests_leak.py`, `tests_integrity.py`, 2026-12-23); Runtime Docker test passed (sandbox gets input through stdin only, 2026-12-16); Browser test passed (hidden rows show the verdict only, 2026-12-16). See 6.4 for the coverage gap in the leak test |
| 3.2.4 | At least eight hidden cases per problem, incl. edge and **maximum-size inputs** | Partial | Eight hidden cases: Automated test passed (publish gate requires 2 + 8, 2026-12-23). Maximum size, Code inspected (2026-12-24): in `assessments/seed_problems.py`, `max-list` and `sort-numbers` go up to n = 20,000 against a stated limit of 10^5, and `word-count` reaches about 80,000 characters against 10^5. The other seven problems reach their stated maximum |
| 3.2.5 | stdin and stdout only | Complete | Runtime Docker test passed (2026-12-16) |
| 3.2.6 | Comparison modes: exact, trailing whitespace (default), token, float tolerance | Complete | Automated test passed (`problems/tests.py`, 2026-12-23) |
| 3.2.7 | Weight per case; judge chooses whether public cases count | Complete | Automated test passed (`submissions/tests.py` scoring, 2026-12-23) |
| 3.2.8 | Cases added one by one or in bulk (zip, JSON, CSV) | Complete | Automated test passed (2026-12-23); single case Browser test passed (2026-12-16) |
| 3.2.9 | Reference solution must pass every case within limits before publishing | Complete | Automated test passed (real-runner publish tests, 2026-12-23); Browser test passed (2026-12-16) |
| 3.2.10 | Reusable question bank | Complete | Automated test passed (2026-12-23); Runtime Docker test passed (2026-12-18: after the filters were reported as broken, each filter was queried as judge1 against the running stack and returned the expected problems; the empty browser result had been correct for the filters chosen). No confirming browser check is recorded |

## 3.3 Student solve view

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 3.3.1 | Split layout, CodeMirror with highlighting, language selector loading starter code | Complete | Browser test passed (2026-12-16) |
| 3.3.2 | Problem list with status per problem (not attempted, attempted, solved) | Missing | Code inspected: the header lists problem numbers only |
| 3.3.3 | Countdown timer driven by the server clock | Partial | Server deadline: Automated test passed (2026-12-23). Client: Code inspected (2026-12-24): `solve.js` counts down from the server's remaining seconds using `performance.now()`. Browser test passed (2026-12-16) only showed that the timer is visible. **Evidence missing:** no browser check that it matches the server deadline, survives a reload, or reaches zero and ends the attempt |
| 3.3.4 | Run: public cases plus custom input; input, expected, actual, verdict, time, memory, errors | Complete | Automated test passed (2026-12-23); Browser test passed (Run AC 2/2 and WA 0/2, 2026-12-16) |
| 3.3.5 | Submit: overall verdict, passed count, time, memory, errors; a failed hidden case shows the verdict only | Complete | Automated test passed (leak test, 2026-12-23); Browser test passed (#9 AC 10/10, #11 WA 1/10, 2026-12-16) |
| 3.3.6 | Live status: queued, running, finished | Complete | Browser test passed ("Running", then the result, 2026-12-16) |
| 3.3.7 | Autosave per problem and language, restored on reload | Complete | Automated test passed (2026-12-23); Browser test passed ("Saved" shown, 2026-12-16) |
| 3.3.8 | Saved work submitted automatically when time expires, even with the browser closed | Partial | Automated test passed (the sweeper called twice after the deadline gives one submission per problem, 2026-12-23). Code inspected: the worker runs Celery beat (`-B`) every minute. **Evidence missing:** no runtime check that an attempt expiring in the Compose stack, with the browser closed, is submitted by the scheduler |
| 3.3.9 | Rate limits: runs per minute, submissions per problem, one in progress | Complete | Automated test passed (2026-12-23) |

## 3.4 Code execution engine

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 3.4.1 | At least three languages incl. Python and a compiled one | Complete | Runtime Docker test passed (Python, C++ and JavaScript, 2026-12-16); Automated test passed (Python and C++ only, 2026-12-23; see 6.5) |
| 3.4.2 | Queue, worker, runner flow; comparison outside the sandbox | Complete | Automated test passed (2026-12-23); Runtime Docker test passed (2026-12-16) |
| 3.4.3 | All eight verdicts, incl. Internal Error retried and never blamed on the student | Partial | Seven student verdicts: Automated test passed (`judge/tests_engine.py`, Python and C++, 2026-12-23); Browser test passed (AC, WA, TLE, 2026-12-16). Internal Error: see the defect in 3.4.11 |
| 3.4.4 | Limits: wall and CPU time, memory, output size, processes, compile time | Complete | Runtime Docker test passed (smoke test, 2026-12-16); Automated test passed (2026-12-23) |
| 3.4.5 | Sandbox: fresh container, no network, non-root, read-only root with tmpfs, limits, capabilities dropped, no host, DB, secrets or case files, removed after run | Complete | Runtime Docker test passed (smoke test, 2026-12-16: uid 65534, read-only, network blocked, no socket or `.env`, 0 leftover containers); Automated test passed (malicious tests, 2026-12-23) |
| 3.4.6 | Hidden inputs and expected outputs never inside the sandbox | Complete | Runtime Docker test passed (input never written to `/tmp`, 2026-12-16); Automated test passed (`test_runner_never_receives_expected_outputs`, 2026-12-23) |
| 3.4.7 | Web app has no Docker socket; runner risk documented | Partial | Code inspected (only `runner` mounts the socket). **Evidence missing:** the risk write-up belongs in the report (8.6), which is not written |
| 3.4.8 | Workers: configurable concurrency, retries, stuck-job recovery, no lost submissions on restart | Partial | Retries and recovery: Code inspected (2026-12-24): `judge_submission` retries `RunnerUnavailable`, and `requeue_stuck_submissions` re-queues stuck work. **Evidence missing:** tests run Celery eagerly (`CELERY_TASK_ALWAYS_EAGER = TESTING`), so the retry branch is never exercised (`test_compile_error_and_runner_failure` covers only the final Internal Error), and no test calls `requeue_stuck_submissions`. Revision 2 wrongly said these tests passed. Concurrency: Code inspected, the Celery default, not configurable through env. Restart survival: CI passed (database restart check), not with submissions in flight |
| 3.4.9 | Heavy load slows judging, does not crash the site | Unverified | **Evidence missing** (needs the simulation test, 6.11) |
| 3.4.10 | Per problem: stop at the first failed case or run all | Missing | Code inspected |
| 3.4.11 | **Defect:** Internal Error is scored against the student and not retried | Partial | Code inspected (2026-12-24), `submissions/tasks.py` `judge_submission`. For a whole-runner outage the code retries `RunnerUnavailable` up to `MAX_RUNNER_RETRIES`, then gives IE without a score. Only that final IE result has a test (`test_compile_error_and_runner_failure`, Automated test passed, 2026-12-23); because tests run Celery eagerly, **the retry itself has no test evidence**. Three gaps: **(a)** when the runner reports `internal_error` for some cases only, those cases are not retried; they count as failed in `execution_score`, so the student loses marks for a platform fault, and the overall verdict is the first non-AC case, which may be WA; **(b)** when every case is IE, `exec_score` and `final_score` stay empty, the gradebook counts the submission as 0, and nothing re-judges it automatically; **(c)** `zip(cases, batch.runs, strict=False)` silently drops cases when the runner returns fewer results than cases, so a short batch is scored on the cases that ran. **Evidence missing:** no test of the retry, or of (a), (b) or (c) |

## 3.5 Scoring and results

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 3.5.1 | Partial or all-or-nothing | Complete | Automated test passed (2026-12-23) |
| 3.5.2 | Best or last submission counts | Complete | Automated test passed (2026-12-23) |
| 3.5.3 | Optional penalty per wrong attempt | Missing | Code inspected. Optional for the judge to use, but the platform must offer it |
| 3.5.4 | Final score combines tests and AI with per-problem weights | Complete | Automated test passed (2026-12-23) |
| 3.5.5 | Strong disagreement flagged for review | Partial | Runtime Docker test passed (the live run flagged #7, 2026-12-16). Code inspected: `needs_review()` in `aijudge/service.py`. **Evidence missing:** no automated test of the disagreement rule itself (the existing tests cover the AI flags and AI unavailability, not AC with "likely incorrect" or a failure with confident "likely correct") |
| 3.5.6 | AI feedback shown to students after release, if allowed | Unverified | Code inspected (`show_ai_feedback`). **Evidence missing** |
| 3.5.7 | Override and feedback; results only after release | Complete | Automated test passed (2026-12-23); Browser test passed (2026-12-16) |
| 3.5.8 | Leaderboard the judge can switch on and off (**Optional**) | Missing | Evidence missing. Non-blocking. Planned: Abdul Moied, Task 2 |
| 3.5.9 | Analytics per test and problem | Missing | Code inspected |

## 3.6 AI judge and AI features

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 3.6.1 | Background AI review with statement, constraints, marking notes, code, language, summary only | Complete | Automated test passed (`test_prompt_has_no_hidden_data_or_identity`, 2026-12-23); Runtime Docker test passed (live run, 2026-12-16) |
| 3.6.2 | Structured JSON with all the required fields: assessment, score, reasoning, issues, time complexity, space complexity, quality notes, confidence | Partial | The AI output schema requires assessment, score, reasoning, issues, time complexity, space complexity, quality notes and confidence. The current implementation accepts incomplete responses and fills missing fields with defaults. Code inspected (2026-12-24): `validate()` in `aijudge/service.py` rejects only a missing or invalid `assessment` or `score`; a missing `reasoning`, `issues`, `complexity.time`, `complexity.space`, `quality_notes` or `confidence` becomes an empty value (confidence 0.5). Previous verification: Automated test passed (validation, 2026-12-23); Runtime Docker test passed (2026-12-16). See also 3.6.7 |
| 3.6.3 | Looks for hard-coding, ignored constraints, inefficiency, cheating; flags even when tests pass | Partial | Automated test passed (`test_hard_coded_flag_marks_for_review`, mocked, 2026-12-23), but the mocked submission is Wrong Answer. Runtime Docker test passed (v3 flagged the hard-coded sample, 2026-12-16), but that sample was Wrong Answer with 5 of 10 cases passed (seed run, 2026-12-16), so it did not pass every test. **Evidence missing:** no test or recorded run shows a flag on hard-coded code that passes every test case (Accepted) |
| 3.6.4 | AI test-case assistant: AI proposes inputs only, outputs from the reference solution, teacher approves | Partial | Automated test passed (2026-12-23). The live run in the browser **failed** on 2026-12-16, about 22:29–22:35 +0500 (no inputs were parsed); it was fixed in `5cbade4` (2026-12-16 22:36 +0500) with a unit test. Revision 2 wrongly dated the failure 2026-12-18. **Live re-check: Evidence missing** |
| 3.6.5 | AI hints with a limit and logging (**Optional**) | Missing | Evidence missing. Non-blocking. Planned: Ali (hints) |
| 3.6.6 | Prompts designed with course techniques (CLEAR, few-shot, role) and versioned in the repo | Partial | Code inspected: versioned (`judge_v1`–`v3`, `suggest_v1`) with role and instructions; **no few-shot examples** |
| 3.6.7 | Response validated (shape and values); retry on invalid; then unavailable | Partial | Retry and unavailable: Automated test passed (2026-12-23); Runtime Docker test passed (v3 invalid three times, then unavailable, 2026-12-16). **Validation is not strict**, Code inspected (2026-12-24), `validate()` in `aijudge/service.py`: a reply missing `reasoning`, `complexity`, `quality_notes` or `confidence` is accepted, with defaults filled in (confidence 0.5); JSON embedded in surrounding prose is extracted and accepted (tested on purpose: `test_json_wrapped_in_prose_is_accepted`); unknown keys are ignored |
| 3.6.8 | AI down: execution verdict still produced, tests-only score, flagged | Complete | Automated test passed (2026-12-23) |
| 3.6.9 | Resists prompt injection in student code, with tests | Partial | Automated test passed (injection text in the mocked prompt; identity stripped, 2026-12-23). **Evidence missing:** no test of how the model behaves against an injection, mocked or live |
| 3.6.10 | Model name, prompt version and raw response stored; no names or emails sent | Complete | Automated test passed (2026-12-23) |
| 3.6.11 | Admin switches AI features on or off | Partial | Code inspected: the `AI_ENABLED` environment variable, not an admin setting |
| 3.6.12 | Students are told that AI is used in judging (from 8.3) | Missing | Code inspected (2026-12-24): no student page mentions the AI judge. The integrity notice covers monitoring and similarity only |

## 3.7 Email

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 3.7.1 | SMTP settings through environment variables | Partial | Runtime Docker test passed (Mailpit received mail, 2026-12-16). Code inspected (2026-12-24): only `EMAIL_HOST`, `EMAIL_PORT` and `DEFAULT_FROM_EMAIL` are read. There is no `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS` or `EMAIL_USE_SSL`, and the backend is fixed, so a real SMTP provider can't be configured |
| 3.7.2 | Invitation or welcome, verification, reset | Complete | Automated test passed (2026-12-23) |
| 3.7.3 | Test assigned or reminder email | Missing | Code inspected |
| 3.7.4 | Submission received confirmation | Missing | Code inspected |
| 3.7.5 | Results released | Complete | Automated test passed (2026-12-23); Browser test passed (Mailpit, 2026-12-16) |
| 3.7.6 | All email in the background with retries; failure never blocks | Partial | Results email: Celery with retries, Automated test passed (2026-12-23). Account emails: sent inline in `accounts/views.py`; failure is caught and audited, not retried |
| 3.7.7 | Log of sent and failed emails | Partial | Code inspected (2026-12-24): results emails record `results_email_sent` and `results_email_failed` audit events; a failed verification email records `verification_email_failed`. Not logged: sent account emails, password-reset emails, and any failure outside those paths. The log is readable only in the Django admin audit list. **Evidence missing:** no test of the failure log entries |
| 3.7.8 | Mail catcher in Compose | Complete | Runtime Docker test passed (2026-12-16); Browser test passed (Mailpit, 2026-12-16) |

## 3.8 Integrity monitoring

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 3.8.1 | Record tab switches, focus loss, paste and fullscreen exit; show them to the judge | Partial | Tab switches and paste: Automated test passed (`tests_integrity.py`, 22 tests, 2026-12-23); CI passed (PR #9). Code inspected (2026-12-24): `solve.js` listens only to `visibilitychange`, so it records the page being hidden or shown (logged as "blur" and "focus"). Two gaps: **window focus loss is not recorded** (no `window` `blur` or `focus` listener, so clicking into another window beside the test page goes unnoticed), and **fullscreen exit is Missing**. Browser test: Evidence missing |
| 3.8.2 | Students told clearly | Complete | Automated test passed (notice on the solve page, 2026-12-23). Browser test: Evidence missing. Must be extended when fullscreen monitoring is added |
| (extra) | Code similarity between students | Complete | Automated test passed (2026-12-23); CI passed (PR #9). Browser test: Evidence missing |

## 4. Non-functional

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 4.1 | OWASP Top 10: SQLi, XSS, CSRF, access control, IDOR | Partial | Automated test passed (CSRF, access control, IDOR via 404 on others' attempts, some XSS escaping; 2026-12-23). **Evidence missing:** no SQL-injection tests, no ZAP scan |
| 4.2 | Security headers | Partial | Code inspected (nosniff, frame deny, referrer policy, cookie flags). **CSP, Permissions-Policy: Missing** |
| 4.3 | API keys on the server only | Complete | Code inspected; Automated test passed (no token in the sandbox env, 2026-12-23) |
| 4.4 | `/health` reports database, queue and runner | Complete | Runtime Docker test passed (2026-12-16); CI passed |
| 4.5 | Structured logging with levels | Partial | Code inspected: module loggers used; **no `LOGGING` configuration** |
| 4.6 | Friendly error pages | Missing | Code inspected: no 404/500 templates |
| 4.7 | 50 concurrent students, median submit-to-verdict under 10 s | Unverified | **Evidence missing** (simulation test) |
| 4.8 | Clean, responsive UI; solve view good on a laptop | Unverified | Code inspected (shared stylesheet, 2026-12-18). Browser test of the new style: Evidence missing |

## 5. Containerization and DevOps

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 5.1 | Web Dockerfile multi-stage and non-root | Partial | Non-root: Code inspected, Runtime Docker test passed (2026-12-16). **Multi-stage: Missing** |
| 5.2 | Compose: web, DB, worker, runner, mail catcher; prebuilt language images | Complete | Runtime Docker test passed (2026-12-16); CI passed |
| 5.3 | Named volumes, health checks, `.env.example` listing every setting | Partial | Volumes and health checks: CI passed (`up --wait`, restart check). `.env.example`, Code inspected (2026-12-24): five settings the code reads are missing from it: `DEMO_ALLOW_SEED`, `RUNNER_MAX_BODY_BYTES`, `RUNNER_MAX_REQUESTS`, `RUNNER_OUTPUT_LIMIT_BYTES`, `RUNNER_SANDBOX_IMAGE` |
| 5.4 | Migrations an explicit documented step run from the container | Complete | Code inspected (README); Runtime Docker test passed (2026-12-16) |
| 5.5 | Seed contents: admin, 2 judges, 10 students, 10 problems (2 + 8 cases, starter code, reference), a ready test, sample submissions | Complete | Runtime Docker test passed (seed on 2026-12-16; all 10 problems published through the sandbox); Automated test passed (`assessments/tests_seed.py`, fake runner, 2026-12-23). Maximum-size inputs: see 3.2.4 |
| 5.6 | Seed safe to run twice | Complete | Runtime Docker test passed (Abdul Moied 2026-12-16; Ali, date not recorded); Automated test passed (2026-12-23) |
| 5.7 | Seed only the essentials separately from demo data | Missing | Code inspected (only `--no-samples`) |
| 5.8 | No hard-coded passwords; admin from env; refuse production without an admin password; demo only on request | Partial | Code inspected (2026-12-24): the seed requires `DEMO_ADMIN_PASSWORD`, `DEMO_TEACHER_PASSWORD` and `DEMO_STUDENT_PASSWORD` in every mode, and with `DEBUG=False` it refuses unless `DEMO_ALLOW_SEED=true`. Automated test passed for the `DEBUG=False` refusal and the opt-in (2026-12-23). **Gaps:** demo accounts are always created when seeding; no test of the missing-password refusal |
| 5.9 | CI on push and PR: install, lint, tests | Complete | CI passed |
| 5.10 | CI: coverage threshold | Missing | Evidence missing. Planned: Ali (coverage) |
| 5.11 | CI: dependency and image vulnerability scan | Missing | Evidence missing. Planned: Abdul Moied (CI scanning) |
| 5.12 | CI: build the image; publish only from `main` | Partial | Build: CI passed. **Publish: Missing** |
| 5.13 | CI: at least one AI-powered step | Missing | Evidence missing. Not assigned |
| 5.14 | README to set up, run, test and troubleshoot | Partial | Code inspected (setup, run, test). **Evidence missing:** a troubleshooting section, and a fresh-clone run on another machine |
| 5.15 | Production mode (`DEBUG=False`) works | Unverified | Code inspected (2026-12-24): `SECRET_KEY` guard, secure session and CSRF cookies when `DEBUG=False`. The test suite runs with `DEBUG=False`, but only through Django's test client. **Evidence missing:** no runtime check of the Compose stack with `DEBUG=False` (static files served, login works, error pages, seed refusal) |

## 6. Testing

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 6.1 | Unit: comparison, verdicts, scoring, permissions, AI validation | Complete | Automated test passed (2026-12-23); CI passed. The strictness gap in AI validation is in 3.6.7 |
| 6.2 | Unit: timer and test-status calculation | Partial | Automated test passed (deadline, 2026-12-23). Per-problem status does not exist (3.3.2) |
| 6.3 | Integration: every endpoint, success, failure, wrong role; no reading others' code | Partial | Automated test passed for many endpoints (2026-12-23). **Evidence missing:** no sweep proving every endpoint is covered |
| 6.4 | Hidden-case leak test over every student endpoint and page, incl. error responses | Partial | Automated test passed (2026-12-23); CI passed. Code inspected (2026-12-24): `submissions/tests_leak.py` checks a hand-written list of pages and APIs (run, draft, submit, submission detail, error responses). The integrity-events API is checked separately in `tests_integrity.py`. **Evidence missing:** no check that the list covers every student URL, so a new student endpoint is not caught automatically |
| 6.5 | Engine verdicts for every supported language | Partial | Automated test passed for Python and C++ (`test_every_verdict_in_python_and_cpp`, 2026-12-23). **JavaScript: Evidence missing** in the suite; only the runtime smoke test (2026-12-16) exercised it |
| 6.6 | Malicious: loop, fork bomb, memory bomb, huge output, host files and env, network, disk fill, test-file search; others unaffected | Partial | Automated test passed for the first six, **in Python only** (`MaliciousCodeTests`, 2026-12-23). **Evidence missing:** disk fill; a search for test-case files; a check that another student's submission running at the same time is unaffected; and any malicious test in C++ or JavaScript |
| 6.7 | AI tests with a mocked LLM: valid, malformed JSON, invalid values, timeout, provider error, rate limit, injection; correct, wrong, hard-coded, disagreement | Partial | Automated test passed (`aijudge/tests.py`, 2026-12-23): valid, malformed, invalid values, timeout and "rate limited" (as a generic `ProviderError`), hard-coded flag, injection text in the prompt. **Evidence missing:** a distinct rate-limit response, a correct versus a wrong solution, and the test-versus-AI disagreement flag (3.5.5) |
| 6.8 | Email tests with fake transport: recipient, subject, content per type; failure | Partial | Automated test passed for account and results emails (2026-12-23). **Evidence missing:** failure behaviour and the missing email types |
| 6.9 | E2E with Playwright, Cypress or Selenium covering the full journey | Partial | Automated test passed (`config/tests_e2e.py`, 2026-12-23), but with Django's test client, **not a browser tool** |
| 6.10 | Security: ZAP baseline with findings; automated XSS, SQLi, access control, rate limit | Partial | Access control and rate limit: Automated test passed (2026-12-23). **Evidence missing:** ZAP, SQLi and systematic XSS tests |
| 6.11 | Simulation: N virtual users, realistic verdict mix, judges browsing, result checks, report, one command, small CI run | Missing | Evidence missing. Planned: Ali (load and simulation); the scope must cover the full PBL list (see backlog B5) |
| 6.12 | Seed tests incl. reference solutions through the real engine | Partial | Automated test passed (fake runner, 2026-12-23). **Real-engine check: Evidence missing** in the test suite; seen at runtime only (2026-12-16) |
| 6.13 | 70% line coverage reported in CI | Missing | Evidence missing. Planned: Ali |
| 6.14 | Test-case document with AI-generated rows marked | Missing | Evidence missing. Planned: Ali |
| 6.15 | All tests run in CI and the container | Complete | CI passed; Automated test passed (2026-12-23) |

## 7. AI usage log

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 7.1 | Running AI log with the required fields | Partial | Code inspected (2026-12-24): `docs/AI_USAGE_LOG.md` has 13 entries with the required fields (date, tool, task and prompt, output, defect and detection, correction). It is not kept up to date: the live AI-judge run (2026-12-16), the parser fix `5cbade4` (2026-12-16) and the PR #9 review fixes (2026-12-23) are missing (see 1.7) |
| 7.2 | At least five real AI mistakes, detected and fixed | Complete | Code inspected (2026-12-24): at least nine log entries record a real AI defect with its detection and fix: admin sign-in bypassing the throttle (entry 3), the import position (5), stripped case text (6), the runner output-limit hang (8), the fake test runner (9), the seed code strings and the URL namespace (10), the unused `noqa` (11), the time zone (12) and the grouping query (13). Revision 2 also listed the assistant parser, which is not in the log |
| 7.3 | Comparison of two AI tools on one task | Partial | Code inspected: done in the Assignment 2 report (7.4); not yet in the repository log |
| 7.4 | AI judge prompt evolution with results | Partial | Runtime Docker test passed (live judge runs, 2026-12-16), written up in the Assignment 2 report (7.5); not yet in the repository |

## 8. Responsible AI and Security Report

A short report (three to five pages). Nothing has been written yet, so every row is Missing.

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 8.1 | Fairness: does the AI judge favour styles, languages, comment habits or verbose code? Test correct solutions in different styles and measure agreement with the test results | Missing | Evidence missing. No fairness experiment has been run |
| 8.2 | Reliability of AI-generated test cases; why expected outputs come from the reference solution | Missing | Evidence missing. Source material: the failed live assistant run (2026-12-16, about 22:29–22:35 +0500) and the `5cbade4` fix (2026-12-16 22:36 +0500) |
| 8.3 | Transparency and oversight: AI is one input, students are told, disagreements flagged, teacher overrides everything | Missing | Evidence missing. Depends on 3.6.12 (no student notice yet) and 3.5.5 |
| 8.4 | Privacy: exactly what is sent to the AI provider and how hidden data is kept out | Missing | Evidence missing. Source material: `test_prompt_has_no_hidden_data_or_identity` |
| 8.5 | Academic integrity: how hints, AI feedback and monitoring are limited | Missing | Evidence missing |
| 8.6 | Sandbox threat model: each attack and the control that stops it, incl. the runner's Docker socket risk | Missing | Evidence missing. Source material: the smoke test (2026-12-16) and the malicious tests |
| 8.7 | Security audit: ZAP and static-analysis findings and fixes | Missing | Evidence missing. Depends on the ZAP scan and CI scanning |
| 8.8 | Report length three to five pages, with the ZAP and simulation reports attached | Missing | Evidence missing |

## 9. Deliverables

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 9.1 | Repository link with both members' commit history | Complete | Code inspected (GitHub history) |
| 9.2 | The running system via `docker compose up`, and a README with full setup instructions | Partial | Runtime Docker test passed (2026-12-16); CI passed. The README gaps are in 5.14 |
| 9.3 | Seed command and data: ten problems with full test sets and reference solutions, demo accounts, a ready test, sample submissions | Partial | Runtime Docker test passed (2026-12-16). The maximum-size gap is in 3.2.4, and essentials-only seeding in 5.7 |
| 9.4 | Automated test suite, coverage report, test-case document | Partial | Test suite: Automated test passed (2026-12-23). **Coverage report and test-case document: Evidence missing** (6.13, 6.14) |
| 9.5 | CI pipeline configuration and a link to a successful run | Complete | CI passed (PR #9) |
| 9.6 | AI usage log | Partial | Code inspected (2026-12-24): the log exists with 13 entries, but entries are missing (1.7, 7.1) and the 7.3 and 7.4 parts are not in it yet |
| 9.7 | Responsible AI and Security Report, with the ZAP and simulation reports attached | Missing | Evidence missing (section 8, 6.10, 6.11) |
| 9.8 | Final live demo, including malicious code safely contained | Partial | Browser test passed (an infinite loop gave TLE, 2026-12-16). The demo itself has not been rehearsed |

## Summary

| Status | Count |
|---|---|
| Complete | 64 |
| Partial | 53 |
| Unverified | 5 |
| Missing | 28 |
| **Total** | **150** |

Two of the Missing rows are optional in the PBL and non-blocking: 3.5.8 (leaderboard) and 3.6.5 (hints).

**Changes from revision 1** (after the independent review):
- Reclassified as Partial: 3.2.4, 3.3.3, 3.3.8, 3.4.3, 3.5.5, 3.6.2, 3.6.7, 3.7.1, 5.3, 6.4, 6.7.
- Moved from Missing to Partial: 3.7.7 (some sent and failed events are logged).
- 5.8 re-described: passwords are required in every mode.
- Added: 3.4.11 (Internal Error defect), 3.6.12 (AI notice), 5.15 (production mode), and the full rows for sections 8 and 9.
- Marked optional and non-blocking: the leaderboard and hints.

**Changes from revision 2** (after Ali's review of PR #11, 2026-12-24; each point checked against the repository and Git history before it was changed):
- Reclassified Complete → Partial: 1.7, 7.1, 9.6 (the AI log has 13 entries, not 20; three significant AI uses are not logged); 2.7 (admin access to tests and submissions untested); 2.13 (`rejudge_problem` untested); 3.6.3 (no flag shown on hard-coded code that passes every test).
- Reclassified Unverified → Partial: 2.8 (login, account and CSV-import events are tested; release, override and rejudge are not).
- Removed false "Automated test passed" claims: retries and stuck-job recovery in 3.4.8 and 3.4.11.
- Corrected 1.6: Ali reviewed PRs #7 and #9; on #6 he only commented; #8 and #10 were merged without a review.
- Corrected dates: the assistant failure in 3.6.4 and 8.2 was on 2026-12-16, before the `5cbade4` fix (2026-12-16 22:36 +0500), not 2026-12-18. The problem create and publish browser check (legend, 2.9, 3.2.1, 3.2.8, 3.2.9) was also on 2026-12-16, not 2026-12-18.
- Corrected the evidence type in 3.2.10: the filters were checked against the running stack, not in the browser.
- Corrected 7.2: the list of logged mistakes now names only entries that are in the log.
- Added the window focus-loss gap to 3.8.1 alongside fullscreen exit.

The prioritized backlog for the gaps is in [`pbl-backlog.md`](pbl-backlog.md).
