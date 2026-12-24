# PBL backlog (prioritized)

**Date:** 2026-12-24 (revision 3, after Ali's review of PR #11). Built from [`pbl-audit.md`](pbl-audit.md) revision 3: every row there that is Partial, Unverified or Missing appears below at least once.

## Ownership

**Agreed** (unchanged):
- **Abdul Moied:** integrity, the leaderboard, CI scanning and ZAP.
- **Ali:** time zone, coverage, hints, load and simulation testing, and the test-case document.

Every other owner below is written **Proposed: name (not agreed)**. A proposal only balances the hours (see the totals at the end). It becomes an assignment only when both members agree.

## Rules for every code item

- Use one branch and one PR, starting from the latest `main`.
- The other member reviews the PR.
- Run the full gate before merging: Ruff, `manage.py check`, `makemigrations --check`, the full `manage.py test` in the container, and green CI.
- A new test must fail on the old code (a mutation check) before it counts as evidence.
- An evidence-only item has no branch. Its evidence (screenshots, logs, reports) goes into the final report, not the repository.
- Evidence is recorded with its date. A result is never claimed before it has been produced.

## Columns

- **Effort** is an estimate in focused hours.
- **Evidence** uses the audit's labels: Automated test passed, Runtime Docker test passed, Browser test passed, CI passed.

---

## 1. Mandatory grading blockers

These are required by the PBL and missing or defective, or they are required deliverables. They are in priority order:
1. correctness defects;
2. the agreed tasks;
3. the required tests and reports;
4. the remaining required features.

| # | Item | PBL | Owner | Effort | Branch | Acceptance test | Required evidence |
|---|---|---|---|---|---|---|---|
| B1 | **Fix the Internal Error defect**: a platform fault must be retried and never cost the student marks | 3.4.3, 3.4.11 | Proposed: Abdul Moied (not agreed) | 2.5 h | `final/internal-error-fix` | Tests: **(a)** a batch where some cases return `internal_error` is retried; if the fault persists, the submission ends as IE with no score and flagged for review, never as WA or a partial score; **(b)** an all-IE submission is retried automatically a bounded number of times and does not displace an earlier valid submission in `pick_counted`; **(c)** a runner reply with fewer results than cases ends as IE, never AC. Each test fails on the current `main` | Automated test passed; CI passed |
| B2 | **Strict AI response validation**: all required fields present with valid types and ranges | 3.6.2, 3.6.7, 6.1 | Proposed: Ali (not agreed) | 1.5 h | `final/strict-ai-validation` | Tests: a reply missing any of assessment, score, reasoning, issues, time complexity, space complexity, quality notes or confidence is rejected and retried (no defaults are filled in); wrong types and out-of-range values are rejected; JSON inside prose is rejected or, if accepted (e.g. one code fence), that rule is written down and tested on purpose; the retry, then unavailable path still works. One live run with the configured local model records whether it still produces valid replies | Automated test passed; CI passed; Runtime Docker test passed (live run with model and prompt version recorded) |
| B3 | **AI-use notice for students**: the AI judge is one input to the score and the teacher has the final say | 3.6.12, 8.3 | Proposed: Abdul Moied, with the integrity notice (not agreed) | 0.5 h | `final/ai-notice` | A test asserts the notice on the solve page and on the student results page; it reveals no AI review content before release | Automated test passed; Browser test passed |
| B4 | **CI security scanning**: pip-audit, Bandit, gitleaks, Trivy on the web and runner images; reports uploaded as artifacts; `docs/security-scanning.md` | 5.11, 1.8 | Abdul Moied (agreed) | 2.5 h | `final/ci-scanning` | The `security` job runs on the PR and fails on a seeded HIGH finding (checked once on a throwaway commit); every accepted finding has a reasoned `# nosec` comment or an ignore entry | CI passed (with downloadable report artifacts) |
| B5 | **ZAP baseline scan**, then fix the headers it flags (CSP, Permissions-Policy, COOP, Cache-Control); `docs/zap-scan.md` with a before and after alert table | 6.10, 4.1, 4.2, 9.7 | Abdul Moied (agreed) | 3 h | `final/zap-scan` | Header tests pass; the second ZAP run has no unaccepted Medium or High alerts; the solve view still works under the CSP | Runtime Docker test passed (ZAP report, dated); Automated test passed; Browser test passed (solve, run and submit under the CSP) |
| B6 | **SQL-injection and systematic XSS tests** over form and query inputs | 4.1, 6.10 | Proposed: Abdul Moied, with B5 (not agreed) | 2 h | `final/sqli-xss-tests` | Injection payloads in search, filters, login and the APIs return normal results or 400, and the data is unchanged; script payloads render escaped on every page that echoes user input (problem fields, feedback, names) | Automated test passed; CI passed |
| B7 | **Coverage** measured in CI, failing below 70% line coverage on backend code, with the report uploaded | 5.10, 6.13, 9.4 | Ali (agreed) | 2 h | `final/coverage` | CI fails when the threshold is raised above actual coverage and passes at 70%; the HTML or XML report is an artifact | CI passed (coverage artifact and the percentage in the log) |
| B8 | **Simulation test** | 6.11, 3.4.9, 4.7, 9.7 | Ali (agreed) | 8 h | `final/simulation` | See "B8 acceptance" below the table | Runtime Docker test passed (report for 10 and 50 users attached, dated); CI passed (small run) |
| B9 | **Test-case document** | 6.14, 9.4 | Ali (agreed) | 4 h | `final/test-case-doc` | See "B9 acceptance" below the table | Automated test passed (actual results copied from a real, dated run); CI passed (run link) |
| B10 | **JavaScript engine verdict tests** | 6.5, 3.4.1 | Proposed: Ali (not agreed) | 1 h | `final/js-engine-tests` | AC, WA, CE (or a syntax error mapped as documented), RE, TLE, MLE and OLE for JavaScript through the real runner, alongside the existing Python and C++ cases; the tests run (not skipped) in CI | Automated test passed; CI passed |
| B11 | **Malicious-test gaps**: disk fill, test-file search, others unaffected, compiled and JS variants | 6.6 | Proposed: Abdul Moied (not agreed) | 2.5 h | `final/malicious-tests` | Disk fill hits the tmpfs limit and gets a verdict while the runner stays healthy; a search of the filesystem for case files finds none; a normal submission judged at the same time as a fork bomb and a memory bomb still gets AC; the loop, memory and fork bombs are repeated in C++ and JavaScript. Run in the isolated runner only | Automated test passed; CI passed |
| B12 | **Maximum-size seed inputs** | 3.2.4, 9.3 | Proposed: Ali (not agreed) | 1 h | `final/seed-max-size` | `max-list` and `sort-numbers` get a hidden case with n = 10^5, and `word-count` one with 10^5 characters; every reference solution still passes within the limits through the real runner (publish gate); a seed test asserts each problem has a case at its stated maximum; seeding twice still creates no duplicates | Automated test passed; Runtime Docker test passed (re-seed on a fresh volume in a separate Compose project) |
| B13 | **Fairness experiment** for the report | 8.1 | Proposed: Ali (not agreed) | 3 h | `final/fairness-experiment` | At least 3 problems, each with correct solutions in at least 4 styles (terse, verbose, heavily commented, a second language). Run them through the live AI judge and record the agreement rate with the test verdict per style. Store raw responses, the model and the prompt version, and add a short write-up. No numbers are estimated | Runtime Docker test passed (live AI runs, dated, model and prompt version recorded) |
| B14 | **Responsible AI and Security Report** | 8.1–8.8, 3.4.7, 9.7 | Proposed: Abdul Moied writes 8.4, 8.6 and 8.7; Ali writes 8.1, 8.2 and 8.5; 8.3 jointly (not agreed) | 6 h | `final/report` | See "B14 acceptance" below the table | Every cited result exists with its date (B4, B5, B8, B13 and the test runs) |
| B15 | **AI-powered CI step**, e.g. an LLM review of the PR diff or a summary of failed builds; non-blocking; key kept in repository secrets | 5.13 | Proposed: Abdul Moied, with B4 (not agreed) | 2 h | `final/ci-ai-step` | The step runs on a PR and posts or uploads its output; it is skipped cleanly when the secret is absent (forks); no student data or secrets in the prompt | CI passed |
| B16 | **Publish images to GHCR, from `main` only, after every job passes** | 5.12 | Proposed: Abdul Moied (not agreed) | 1.5 h | `final/ci-publish` | The publish job depends on lint, tests, coverage and scanning; it is skipped on PRs and pushes a tagged image after a merge to `main` | CI passed (image visible in GHCR) |
| B17 | **Browser E2E with Playwright** | 6.9 | Proposed: Ali (not agreed) | 5 h | `final/e2e-playwright` | See "B17 acceptance" below the table | Automated test passed; CI passed (trace or video artifact) |
| B18 | **Teacher view of students' unsubmitted drafts**, during and after a test | 2.12 | Proposed: Abdul Moied (not agreed) | 2 h | `final/drafts-view` | Owner and admin can see the latest draft per student, problem and language; other teachers and students get 404 | Automated test passed; Browser test passed |
| B19 | **Results export to CSV** | 2.16 | Proposed: Ali (not agreed) | 1.5 h | `final/results-csv` | The CSV matches the gradebook including overrides; owner and admin only; cells starting with `=`, `+`, `-` or `@` are escaped | Automated test passed |
| B20 | **Per-problem status in the solve view** (not attempted / attempted / solved) | 3.3.2, 6.2 | Proposed: Ali (not agreed) | 2 h | `final/problem-status` | A unit test of the status calculation; the solve page shows the right status after AC, after WA and with no submission | Automated test passed; Browser test passed |
| B21 | **Per-problem option to stop at the first failed case** | 3.4.10 | Proposed: Abdul Moied (not agreed) | 2 h | `final/stop-first-fail` | With the option on, a failing case skips the rest (marked not run) and the score is correct; with it off, behaviour is unchanged; hidden data does not leak through the skipped rows | Automated test passed (real runner) |
| B22 | **Analytics per test and per problem** (attempts, AC rate, average score, verdict mix) | 3.5.9 | Proposed: Abdul Moied (not agreed) | 3 h | `final/analytics` | Numbers match a seeded fixture; owner and admin only | Automated test passed; Browser test passed |
| B23 | **Remaining emails, all in the background**: test assigned or reminder, submission received, account emails moved to Celery with retries | 3.7.3, 3.7.4, 3.7.6, 6.8 | Proposed: Abdul Moied (not agreed) | 4 h | `final/emails` | `mail.outbox` checks recipient, subject and content per type; a failing backend never blocks the request and is retried; no hidden data in any email | Automated test passed; Runtime Docker test passed (Mailpit) |
| B24 | **SMTP settings and email failure logging** | 3.7.1, 3.7.7 | Proposed: Ali (not agreed) | 1.5 h | `final/smtp-settings` | `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `EMAIL_USE_SSL` and the backend are read from env and listed in `.env.example`; every email type records one sent or failed entry; a test with a failing backend asserts the failed entry; staff can view the log | Automated test passed; Runtime Docker test passed (Mailpit) |
| B25 | **Admin platform settings page**: enabled languages, maximum limits, AI on or off, email settings | 2.5, 3.6.11 | Proposed: Abdul Moied (not agreed) | 4 h | `final/admin-settings` | Admin only; turning a language off hides it from the forms and rejects it in the API; turning AI off stops AI calls; limits cap the problem forms | Automated test passed; Browser test passed |
| B26 | **Friendly 404, 403 and 500 pages, and a `LOGGING` configuration with levels** | 4.5, 4.6 | Proposed: Ali (not agreed) | 1.5 h | `final/errors-logging` | With `DEBUG=False`, the custom templates render and show no stack trace; log lines carry the level and logger name | Automated test passed; Runtime Docker test passed (`docker compose logs`) |
| B27 | **Multi-stage web Dockerfile**, still non-root | 5.1 | Proposed: Abdul Moied (not agreed) | 1 h | `final/multistage-docker` | The image builds; `whoami` is not root; the full test suite passes in the new image | CI passed; Runtime Docker test passed |
| B28 | **Seed modes**: essentials only versus demo data; demo accounts only on request | 5.7, 5.8 | Proposed: Abdul Moied (not agreed) | 2 h | `final/seed-modes` | The essentials mode creates the admin and settings only; demo users only with the demo flag; a missing admin password refuses in every mode (with a test); both modes are safe to run twice | Automated test passed; Runtime Docker test passed |
| B29 | **Window focus loss and fullscreen exit** in the integrity log, with the notice updated | 3.8.1, 3.8.2 | Abdul Moied (agreed, integrity) | 1.5 h | `final/integrity-focus-fullscreen` | `solve.js` records `window` `blur` and `focus` (clicking into another window while the page stays visible) as kinds separate from `visibilitychange`, plus fullscreen exit. Tests: the API accepts each new kind and rejects unknown kinds; the per-batch and per-problem limits still apply; the teacher activity table counts each kind; the notice names both; no student page or API shows the counts | Automated test passed; CI passed; Browser test passed (clicking into another window and leaving fullscreen each appear in the teacher's table) |
| B30 | **Optional penalty per wrong attempt** (the platform must offer it) | 3.5.3 | Proposed: Ali (not agreed) | 1.5 h | `final/attempt-penalty` | With a penalty set, the score drops per earlier wrong attempt and never goes below 0; off by default; IE attempts never count as wrong (see B1) | Automated test passed |
| B31 | **`.env.example` lists every setting** | 5.3 | Proposed: Ali (not agreed) | 0.5 h | `final/env-example` | A test or CI check lists every `os.getenv` key in the code and fails if one is missing from `.env.example` (currently `DEMO_ALLOW_SEED` and four `RUNNER_*` keys) | Automated test passed; CI passed |
| B32 | **Deliverables checklist** for submission | 9.1–9.8 | Proposed: both (not agreed) | 1 h | none (evidence only) | Each of the eight PBL deliverables has a link or attachment: repo, README, seed, test suite and coverage and test-case document, a CI run link, the AI log, the report with ZAP and simulation reports, the demo script | All the evidence above, dated |
| B33 | **Add the missing AI usage log entries**: the live AI-judge run (2026-12-16), the parser fix `5cbade4` (2026-12-16) and the PR #9 review fixes (2026-12-23) | 1.7, 7.1, 9.6 | Proposed: Abdul Moied, whose sessions these were (not agreed) | 1 h | `final/ai-log-entries` | Each entry has the log's required fields, written from the session record, the commits and the PR reviews only: the real date, tool, task and prompt summary, output, what was wrong and how it was found, and the correction. Nothing invented; anything not recorded is marked "not recorded". The entry count in the audit is updated to match | The log entries themselves, each traceable to a commit, a PR or a dated session |

### B8 acceptance (simulation test, PBL 6.11)

- **One command** against the Compose stack. The number of virtual users is a parameter (run at 10 and 50), and a small size runs in CI.
- **Each virtual student:**
  - logs in and joins the test with the access code;
  - opens problems and autosaves;
  - runs code on the public cases, then submits.
- **The submissions are a fixed, realistic mix:** AC, WA, CE, RE, TLE and some malicious code.
- **Judges browse at the same time:** simulated judge users view submissions and the results page (and the standings, if the optional leaderboard exists).
- **The run checks results, not just traffic:**
  - every final verdict matches the expected verdict;
  - no hidden input or expected output appears in any response;
  - no submission is lost or judged twice;
  - an AI review is stored for every submission (a mocked provider is fine);
  - the expected emails appear in Mailpit.
- **The report gives:**
  - the number of users and requests, and the success rate;
  - queue wait and time to verdict (median and 95th percentile);
  - errors;
  - CPU and memory use of the containers;
  - a short analysis.
- **Pass:** at 50 users the median submit-to-verdict time is under 10 s, and the site returns no 5xx.

### B9 acceptance (test-case document, PBL 6.14)

- **One table** with the columns ID, requirement covered (the PBL section), steps, expected result, actual result, and pass or fail.
- **Every automated test module** is represented. The manual browser checks appear as their own rows, with their dates.
- **AI-generated rows are marked**, each with what was corrected.
- **Actual results** come from one named, dated test run or CI run. A row that has not been run says "not run"; it is never filled in.

### B14 acceptance (Responsible AI and Security Report, PBL 8)

- **Three to five pages**, with one section for each of 8.1–8.7.
- **Fairness:** the B13 results, with the agreement rate per style.
- **Test-case reliability:** the assistant failure (2026-12-16, about 22:29–22:35 +0500) and its fix `5cbade4` (2026-12-16 22:36 +0500), and why expected outputs come from the reference solution.
- **Transparency and oversight:** the B3 notice, the disagreement flag (V10) and teacher overrides.
- **Privacy:** the exact prompt fields, with one redacted sample prompt, and the test that keeps hidden data out.
- **Academic integrity:** the limits on hints (if built), on AI feedback and on monitoring.
- **Threat model:** a table of attack, control and the test or smoke check that proves it, including the runner's Docker socket risk.
- **Security audit:** the B4 and B5 findings with what was fixed or accepted.
- **Attached:** the ZAP and simulation reports.
- **Every claim cites a dated result.**

### B17 acceptance (browser E2E, PBL 6.9)

- **Playwright drives a real browser** against the Compose stack through the whole journey:
  1. the admin creates a judge and a student;
  2. the judge creates a problem with public and hidden cases, and a test;
  3. the student joins, runs and submits code;
  4. the verdict appears;
  5. the judge releases the results;
  6. the student sees them.
- **The run also asserts** that no hidden data shows on the student pages during the journey.
- **It runs locally and in CI**, with the trace kept as an artifact.

## 2. Implemented features needing verification or evidence

The code exists, but the audit has no evidence beyond reading it, or the earlier evidence does not cover the whole requirement.

| # | Item | PBL | Owner | Effort | Branch | Acceptance test | Required evidence |
|---|---|---|---|---|---|---|---|
| V1 | **Browser check of integrity**: two students submit near-identical code, run the similarity check, compare side by side, view activity counts, see the notice | 3.8.1, 3.8.2, similarity | Abdul Moied (agreed, integrity) | 0.5 h | none (evidence only) | The match appears above the threshold; paste, blur and focus counts appear on the teacher's submission page; nothing of this appears to the student | Browser test passed (screenshots, dated) |
| V2 | **Live re-check of the AI test-case assistant** after the parser fix `5cbade4` | 3.6.4, 8.2 | Proposed: Abdul Moied, who ran the failing check (not agreed) | 0.5 h | none (evidence only) | With the local model, "Suggest" returns inputs; outputs come from the reference solution; the teacher approves | Runtime Docker test passed; Browser test passed |
| V3 | **Audit log tests for release, override and rejudge** (login, account change, email verification, password reset and CSV import are already tested in `accounts/tests.py`) | 2.8 | Proposed: Abdul Moied (not agreed) | 1 h | `final/audit-log-tests` | Releasing results, overriding a mark, rejudging one submission and rejudging a whole problem each create exactly one `AuditEvent` with the right actor, target and action; the log is visible to admin only | Automated test passed; Browser test passed (Django admin list) |
| V4 | **AI feedback shown to students after release**, when allowed | 3.5.6 | Proposed: Ali (not agreed) | 1 h | `final/ai-feedback-tests` | The student sees AI feedback only when released and `show_ai_feedback` is on; the raw response is never shown | Automated test passed |
| V5 | **Prompt-injection behaviour test**, mocked and live | 3.6.9 | Proposed: Abdul Moied (not agreed) | 1.5 h | `final/injection-tests` | A mocked model that obeys the injection is still validated or flagged; a live run with injection comments does not give full marks to wrong code | Automated test passed; Runtime Docker test passed (live run logged, dated) |
| V6 | **Time zone shown correctly** in the forms | 2.10 | Ali (agreed, time zone) | 0.5 h | none (evidence only) | A test created at 10:00 Asia/Karachi opens at 10:00 local time on the student side | Browser test passed |
| V7 | **Student timer verification** | 3.3.3 | Proposed: Ali, with V6 (not agreed) | 1 h | none (evidence only; a fix branch only if a defect is found) | The countdown matches the server deadline within 2 s; reloading keeps the right value; changing the computer's clock doesn't change it; at zero the editor closes and the attempt ends | Browser test passed (screenshots, dated) |
| V8 | **Auto-submit by the scheduler** with the browser closed | 3.3.8 | Proposed: Ali (not agreed) | 0.5 h | none (evidence only) | In the Compose stack, save a draft, close the browser before the deadline, wait for Celery beat, and find exactly one judged submission per saved problem | Runtime Docker test passed (worker log, dated) |
| V9 | **Production-mode verification** (`DEBUG=False`) | 5.15, 5.8 | Proposed: Abdul Moied (not agreed) | 1.5 h | none (evidence only; a fix branch only if a defect is found) | In a separate Compose project with its own volumes, run with `DEBUG=False`, a real `SECRET_KEY` and `ALLOWED_HOSTS`. Check that: static files load; login, solve and submit work; the secure-cookie behaviour over plain HTTP is documented; a 404 shows no debug page; the seed refuses without the opt-in and without an admin password | Runtime Docker test passed (dated) |
| V10 | **Disagreement flag and the remaining mocked AI cases** | 3.5.5, 6.7 | Proposed: Abdul Moied (not agreed) | 1 h | `final/ai-disagreement-tests` | Tests: AC with "likely incorrect" is flagged; a failure with confident "likely correct" is flagged; a correct and a wrong solution are each reviewed as expected; a distinct rate-limit error falls back to the tests only | Automated test passed; CI passed |
| V11 | **Browser check of the shared style** on a laptop screen, including the solve view | 4.8 | Proposed: both, each checking their own pages (not agreed) | 1 h | none (evidence only) | Every page in the URL list renders without broken layout at 1366×768 and in a narrow window | Browser test passed (screenshots, dated) |
| V12 | **Endpoint sweep**: every URL tested for success, failure and wrong role | 6.3 | Ali (agreed, part of coverage, B7) | 2 h | `final/coverage` | The coverage report shows every view executed; a missing wrong-role test is added for each gap | Automated test passed; CI passed |
| V13 | **Leak-test completeness check** | 6.4, 3.2.3 | Proposed: Abdul Moied (not agreed) | 1 h | `final/leak-test-sweep` | A test lists every student-accessible URL pattern and fails if one is not exercised by the leak test (the integrity-events API included) | Automated test passed; CI passed |
| V14 | **Seed reference solutions checked through the real engine** in the test suite | 6.12 | Proposed: Ali, author of `tests_seed.py` (not agreed) | 1.5 h | `final/seed-real-engine` | Every seeded reference solution passes all of its cases on the real runner, including the B12 maximum-size cases | Automated test passed; CI passed |
| V15 | **Worker concurrency set through env**; a restart with submissions in flight loses none | 3.4.8 | Proposed: Ali, with B8 (not agreed) | 1.5 h | `final/worker-resilience` | `CELERY_CONCURRENCY` changes the worker count; restarting the worker mid-run leaves every submission judged exactly once | Runtime Docker test passed; Automated test passed (recovery) |
| V16 | **Browser check of CSV student import and rejudge** | 2.4, 2.13 | Proposed: Ali (not agreed) | 0.5 h | none (evidence only) | Imported students can log in; a rejudge produces a new result | Browser test passed |
| V17 | **README troubleshooting section and a fresh-clone run on another machine** | 5.14, 9.2 | Proposed: Ali, using his own clone (not agreed) | 1 h | `final/readme-troubleshooting` | The README steps alone take a fresh clone to a seeded, working stack | Runtime Docker test passed (on Ali's machine, dated) |
| V18 | **AI tool comparison and prompt evolution moved into the repository** | 7.3, 7.4, 9.6 | Proposed: Abdul Moied, who wrote them (not agreed) | 1 h | `final/ai-docs` | Both sections are in `docs/` with real results only, matching the Assignment 2 report and its dates | Runtime Docker test passed (results recorded 2026-12-16) |
| V19 | **Live demo rehearsal**, including malicious code contained and a released score seen as a student | 9.8, 2.19 | Proposed: both (not agreed) | 1 h | none (evidence only) | The full demo script runs end to end on a fresh seed without errors | Browser test passed |
| V20 | **Retry and stuck-job recovery tests** | 3.4.8, 3.4.11 | Proposed: Ali, with V15 (not agreed) | 1.5 h | `final/retry-recovery-tests` | Tests run with eager mode off for the task under test (or call the task and assert it raises Celery's `Retry`): a runner outage retries with backoff up to `MAX_RUNNER_RETRIES`, then gives IE without a score; `requeue_stuck_submissions` re-queues queued or running submissions older than the cutoff exactly once and leaves fresh and finished ones alone. Each test fails when the retry or the requeue is removed | Automated test passed; CI passed |
| V21 | **Admin access tests for tests and submissions** | 2.7 | Proposed: Ali (not agreed) | 1 h | `final/admin-access-tests` | An admin can list and open every test (assessment) and every student's submissions, including ones owned by other teachers; a teacher still gets 404 for another teacher's test | Automated test passed; CI passed |
| V22 | **Whole-problem rejudge test** | 2.13 | Proposed: Abdul Moied (not agreed) | 0.5 h | `final/rejudge-problem-test` | `rejudge_problem` starts a new generation for every submission of the problem, leaves other problems alone, is owner and admin only, and is audited (V3) | Automated test passed; CI passed |
| V23 | **Flag on hard-coded code that passes every test** | 3.6.3 | Proposed: Abdul Moied, with V10 (not agreed) | 1 h | `final/ai-flag-accepted-tests` | Mocked: an Accepted submission whose AI review sets `hard_coded` is flagged for review and shown to the teacher. Live: a solution that special-cases every test input (so it gets AC) is run through the judge, and the result is recorded as it is, flagged or not | Automated test passed; CI passed; Runtime Docker test passed (live run, dated, model and prompt version recorded) |

## 3. Lower-priority improvements

These are optional in the PBL or already partly met. Finishing them improves the grade only a little, and none of them blocks submission.

| # | Item | PBL | Owner | Effort | Branch | Acceptance test | Required evidence |
|---|---|---|---|---|---|---|---|
| L1 | **Leaderboard** (**Optional** in the PBL): `Assessment.show_leaderboard` in `assessments/models.py` plus a migration, exposed in the form; ranking from `gradebook()`; masked names | 3.5.8, 2.15 | Abdul Moied (agreed) | 2.5 h | `final/leaderboard` | Tests cover: ordering and shared ranks on ties; an override changes the rank; a student is refused before release or when the switch is off; other students are masked; no hidden-case data appears | Automated test passed; CI passed; Browser test passed |
| L2 | **AI hints** (**Optional** in the PBL): a per-test limit, every hint logged, never revealing hidden cases or the full solution | 3.6.5 | Ali (agreed) | 4 h | `final/hints` | Tests: the limit is enforced; hints are logged; the prompt has no hidden data; works with AI off; a student can't read another student's hints | Automated test passed; CI passed; Browser test passed |
| L3 | **Few-shot examples** in the judge prompt as a new version (`judge_v4`), compared with v3 | 3.6.6 | Proposed: Abdul Moied (not agreed) | 2 h | `final/judge-few-shot` | v4 is versioned in the repo; the validation tests pass; a live comparison against v3 is recorded | Automated test passed; Runtime Docker test passed |
| L4 | **A "failed" status in the admin queue monitor** for platform faults | 2.6 | Proposed: Ali (not agreed) | 1 h | `final/queue-failed-status` | Submissions ending in IE after retries (B1) are listed as failed | Automated test passed; Browser test passed |
| L5 | **UI polish** from the V11 review | 4.8 | Proposed: both (not agreed) | 2 h | `final/ui-polish` | Issues found in V11 are fixed; no template tests break | Browser test passed |

Note: in the approved plan, the leaderboard was Abdul Moied's next task. It is now non-blocking, so whether it stays next or moves after B1–B6 is for Abdul Moied to decide.

---

## Hours per owner

| Owner | Agreed items | Proposed items (not agreed) | Total if the proposals are accepted |
|---|---|---|---|
| Abdul Moied | 10 h (B4, B5, B29, V1, L1) | 46.5 h | 56.5 h |
| Ali | 20.5 h (B7, B8, B9, V6, V12, L2) | 36 h | 56.5 h |

The proposed hours count half of each shared item (B14, B32, V11, V19, L5) for each member.
