# AI Usage Log

Record significant AI-assisted development interactions as they occur: date, tool, task, prompt, output summary, defects/omissions found, detection method, and correction. Entries must be real; do not fabricate examples to meet the assignment requirement.

| Date | Tool | Task/prompt | Output summary | Defect found and detection | Correction |
|---|---|---|---|---|---|
| 2026-12-13 | ChatGPT/Codex | User asked whether Phase 1 was complete after sharing the GitHub Actions result, then said “then do it.” | Reviewed the roadmap and repo; added dependency-aware `/health/`, health tests, Ruff and Django tests in CI, Compose startup/health and database-restart checks, and updated README/traceability. | Earlier response missed that the latest supplied Actions screenshot was green; the user pointed this out. Local Docker daemon is unavailable, so the new stack checks cannot be run locally yet. | Re-read the supplied current screenshot; confirmed the existing workflow passed. Expanded CI acceptance checks and left traceability pending until the updated workflow runs. |
