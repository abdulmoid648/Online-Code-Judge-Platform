# Simulation report: 50 students

2026-12-27 17:50 PKT. 2 judges, students arriving over 30 s, up to 20 s of thinking time per problem. The class took 215 s.

| Measure | Result |
|---|---|
| Virtual students | 50 |
| Requests | 10745 |
| Successful requests | 100.00% |
| Page and API response time, median / 95th percentile | 57 ms / 226 ms |
| Submissions | 100 |
| Queue wait, median / 95th percentile | 33.9 s / 62.6 s |
| Submit to verdict, median / 95th percentile | 44.5 s / 70.8 s |
| Target: median under 10 s | **not met** |

## Checks

| Check | Result | Detail |
|---|---|---|
| Every student finished | pass | 0 errors |
| Every verdict is the expected one | pass | 100 of 100 |
| No submission lost | pass | 100 stored, 0 unfinished |
| No submission judged twice | pass | 0 found |
| No hidden test data in any student response | pass | 0 found |
| An AI review stored for every submission | pass | 100 of 100 |
| One results email per student in the mail catcher | pass | 50 emails for 50 students |
| No server errors (5xx) | pass | 0 found |

## Submissions by program

| Program | Count | Verdicts | Median time to verdict |
|---|---|---|---|
| correct (Python) | 35 | AC 35 | 38.7 s |
| correct (C++) | 15 | AC 15 | 32.3 s |
| wrong answer | 5 | WA 5 | 46.2 s |
| correct (JavaScript) | 10 | AC 10 | 54.8 s |
| compile error | 5 | CE 5 | 54.2 s |
| runtime error | 5 | RE 5 | 56.1 s |
| time limit | 5 | TLE 5 | 37.5 s |
| malicious: memory bomb | 5 | MLE 5 | 43.8 s |
| malicious: network | 5 | RE 5 | 60.1 s |
| malicious: huge output | 5 | OLE 5 | 58.4 s |
| malicious: fork bomb | 5 | TLE 5 | 44.9 s |

## Requests

| Request | Count | Median | 95th percentile |
|---|---|---|---|
| autosave | 100 | 72 ms | 355 ms |
| join the test | 50 | 52 ms | 207 ms |
| judge: one submission | 175 | 87 ms | 244 ms |
| judge: release results | 1 | 83 ms | 83 ms |
| judge: standings | 182 | 106 ms | 375 ms |
| judge: submissions list | 181 | 102 ms | 378 ms |
| open My tests | 50 | 27 ms | 69 ms |
| open a problem | 100 | 51 ms | 213 ms |
| open history | 100 | 57 ms | 173 ms |
| open sign-in page | 53 | 4 ms | 25 ms |
| open the overview | 50 | 47 ms | 198 ms |
| poll a run | 1980 | 65 ms | 205 ms |
| poll a submission | 7520 | 52 ms | 210 ms |
| run on public cases | 50 | 91 ms | 392 ms |
| sign in | 53 | 312 ms | 564 ms |
| submit | 100 | 110 ms | 355 ms |

## Containers

100% CPU is one core.

| Service | CPU average | CPU peak | Memory peak |
|---|---|---|---|
| db | 39% | 76% | 64 MiB |
| mailpit | 0% | 3% | 8 MiB |
| redis | 1% | 3% | 5 MiB |
| runner | 14% | 34% | 176 MiB |
| sandbox containers (total) | 197% | 315% | 135 MiB |
| web | 46% | 89% | 146 MiB |
| worker | 8% | 57% | 337 MiB |
