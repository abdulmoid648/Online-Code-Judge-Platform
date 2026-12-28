# Security scanning (PBL 4.4)

The `security` job in `.github/workflows/ci.yml` runs on every push and pull request. It fails the build on any new finding, and it uploads its reports as the `security-reports` artifact.

| Tool | What it checks | Fails on |
|---|---|---|
| pip-audit 2.7.3 | `requirements.txt` against the PyPI advisory database | any known vulnerability |
| Bandit 1.8.0 | Python code (not tests or migrations) | medium or high severity |
| gitleaks 8.21.2 | every commit in the history | any secret |
| Trivy 0.58.1 | the web and runner images | HIGH or CRITICAL with a fix available |

## Running the scans locally

There is no Python on the host here, so each tool runs in a container. Run these from the repository root (Git Bash on Windows needs `MSYS_NO_PATHCONV=1`):

```sh
# pip-audit and Bandit
docker run --rm -v "$PWD:/src:ro" -w /src python:3.12-slim sh -c \
  "pip install -q pip-audit==2.7.3 bandit==1.8.0 && pip-audit -r requirements.txt && \
   bandit -q -r . -ll -x './.git,*/migrations/*,*/tests*.py'"

# gitleaks, the whole history
docker run --rm -v "$PWD:/repo:ro" zricethezav/gitleaks:v8.21.2 detect --source /repo --redact

# Trivy, after building the two images
docker build -t ocjp-web:ci . && docker build -t ocjp-runner:ci ./runner
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock aquasec/trivy:0.58.1 \
  image --severity HIGH,CRITICAL --ignore-unfixed ocjp-web:ci
```

## Findings (first local run, 2026-12-28)

| Tool | Finding | Where | Decision |
|---|---|---|---|
| pip-audit | none | | |
| gitleaks | none (51 commits) | | |
| Bandit | B310: `urlopen` would also follow `file://` | `aijudge/providers.py`, `judge/runner_client.py` (2) | **Fixed.** `settings.py` refuses a `RUNNER_URL` or `AI_BASE_URL` that isn't `http://` or `https://`, which `config/tests_url_schemes.py` tests. The calls are then marked `# nosec B310`. |
| Bandit | B310: `urlopen` | `simulation/simulate.py` | **Accepted.** A load-test tool; the URL is the operator's own `SIM_MAILPIT_URL`. |
| Bandit | B308, B703: `mark_safe` | `assessments/rendering.py` | **Accepted.** It wraps only nh3's allowlist-sanitized output. `assessments/tests.py` checks that a `<script>` in a problem statement is not rendered. |
| Bandit | B108: `/tmp` | `runner/sandbox/launch.py`, `runner/service.py` (2) | **Accepted.** A private tmpfs that each single-use sandbox container gets for itself, not a shared host directory. |
| Bandit | B104: binds `0.0.0.0` | `runner/service.py` | **Accepted.** It binds inside the runner container. Compose publishes no port for it, so only the internal network reaches it, and every request needs the token. |
| Trivy | HIGH Debian package CVEs with fixes (openssl, libzstd1, passwd/login.defs) | web image | **Fixed.** They came from a stale local `python:3.12-slim`. Rebuilt on a freshly pulled base (Debian 13.8): 0 HIGH/CRITICAL. CI now builds with `--pull`, so it always scans the current base. |
| Trivy | 30 Go standard-library CVEs (29 HIGH, 1 CRITICAL) in the `docker` CLI binary | runner image | **Fixed.** The runner copied the binary from `docker:27-cli`; it now uses `docker:29.10.2-cli`, giving 0 HIGH/CRITICAL. A locked-down sandbox started through the new CLI ran correctly against this machine's engine (29.10.1, API 1.40–1.57). |

Every accepted finding has a `# Bandit Bxxx accepted:` comment above the line, giving the reason, and a `# nosec Bxxx` naming that one test only, so a new issue on the same line would still be reported.
