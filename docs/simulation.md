# Simulation: a class takes a test

Virtual students take a timed test while virtual judges read the results, all through the website. Afterwards the script checks that every result is right (PBL 6.11, 3.4.9 and 4.7).

## Run it

You need Docker and a `.env` file (`cp .env.example .env`). From the repository folder:

```powershell
docker compose -p ocjp-sim -f compose.yaml -f compose.simulation.yaml build
docker compose -p ocjp-sim -f compose.yaml -f compose.simulation.yaml run --rm simulation --users 10
docker compose -p ocjp-sim -f compose.yaml -f compose.simulation.yaml stop
```

It uses its own project name, `ocjp-sim`, so your normal database is not touched and no ports are needed. The report is printed at the end. The exit code is 1 if a check fails. Other options: `--judges`, `--ramp` (seconds over which students arrive) and `--think` (longest pause per problem).

## What happens

Each student signs in, joins with the access code, opens two problems, autosaves, runs one on the public cases, submits both and waits for the verdicts. Of every 20 submissions, 12 are correct (Python, C++ and JavaScript), 4 are wrong in ordinary ways and 4 are malicious (memory bomb, network, huge output, fork bomb). Each problem has 2 public and 8 hidden cases. A stand-in replaces the AI model, and emails go to Mailpit.

## Results, 2026-12-27

| | 10 students | 50 students | 50 students, 8 parallel runs |
|---|---|---|---|
| Machine | Laptop (Docker with 2 GB of memory) | GitHub Actions | GitHub Actions |
| Requests, successful | 4,704, 100% | 10,745, 100% | 9,571, 100% |
| Correct verdicts | 20 of 20 | 100 of 100 | 100 of 100 |
| Lost or judged twice | 0 | 0 | 0 |
| Hidden data in student responses | 0 | 0 | 0 |
| Server errors (5xx) | 0 | 0 | 0 |
| Page response, median | 121 ms | 57 ms | 297 ms |
| Queue wait, median | 4.6 s | 33.9 s | 53.6 s |
| **Submit to verdict, median** | **109.4 s** | **44.5 s** | **59.3 s** |
| Target: median under 10 s | **not met** | **not met** | **not met** |

Full reports: [10 students](test-output/simulation-10-students-2026-12-27.md), [50 students](test-output/simulation-50-students-2026-12-27.md), [50 students with 8 parallel runs](test-output/simulation-50-students-8-parallel-2026-12-27.md).

## What this shows

- **Correctness holds under load.** Every verdict was right, including for malicious code, and nothing was lost or leaked.
- **The site stays up.** Heavy load slows judging but not the pages: with 50 students the median page took 57 ms.
- **The speed target in PBL 4.7 is not met.** With 50 students most of the time is spent waiting in the queue (33.9 of 44.5 s).
- **More parallel runs did not help.** Raising `RUNNER_MAX_PARALLEL` from 4 to 8 made it slower.
- **Likely cause:** the runner starts a new container for every test case, about 10 per submission. On the laptop one container took about 1.7 s to start, and eight at once took 7 to 9 s. Running all cases of a submission in one container is the change to try next. It affects the sandbox design, so it needs its own review.

## Limits

- Each setup was run once. Timings vary between runs, so small differences mean little.
- The laptop was busy with other programs, so its timings are worse than on an idle machine.
- Students submit within about a minute of each other, which is harder than a normal test.
- The AI is a stand-in. A real model would add load.
- "Submission received" and "test assigned" emails are not checked, because the app does not send them yet.
- The `stats` service measures CPU and memory through the Docker socket. It exists only in `compose.simulation.yaml`.

CI runs the simulation with 10 students on every push and saves the report as `simulation-report`. A missed speed target is reported but does not fail the run; a failed check does.
