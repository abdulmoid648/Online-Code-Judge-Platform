# Simulation report: 10 students

2026-12-27 17:39 PKT. 2 judges, students arriving over 20 s, up to 10 s of thinking time per problem. The class took 315 s.

| Measure | Result |
|---|---|
| Virtual students | 10 |
| Requests | 4704 |
| Successful requests | 100.00% |
| Page and API response time, median / 95th percentile | 121 ms / 294 ms |
| Submissions | 20 |
| Queue wait, median / 95th percentile | 4.6 s / 48.1 s |
| Submit to verdict, median / 95th percentile | 109.4 s / 164.9 s |
| Target: median under 10 s | **not met** |

## Checks

| Check | Result | Detail |
|---|---|---|
| Every student finished | pass | 0 errors |
| Every verdict is the expected one | pass | 20 of 20 |
| No submission lost | pass | 20 stored, 0 unfinished |
| No submission judged twice | pass | 0 found |
| No hidden test data in any student response | pass | 0 found |
| An AI review stored for every submission | pass | 20 of 20 |
| One results email per student in the mail catcher | pass | 10 emails for 10 students |
| No server errors (5xx) | pass | 0 found |

## Submissions by program

| Program | Count | Verdicts | Median time to verdict |
|---|---|---|---|
| correct (Python) | 7 | AC 7 | 112.3 s |
| correct (C++) | 3 | AC 3 | 96.3 s |
| wrong answer | 1 | WA 1 | 111.1 s |
| correct (JavaScript) | 2 | AC 2 | 113.4 s |
| compile error | 1 | CE 1 | 140.8 s |
| runtime error | 1 | RE 1 | 79.2 s |
| time limit | 1 | TLE 1 | 113.3 s |
| malicious: memory bomb | 1 | MLE 1 | 80.2 s |
| malicious: network | 1 | RE 1 | 107.7 s |
| malicious: huge output | 1 | OLE 1 | 104.7 s |
| malicious: fork bomb | 1 | TLE 1 | 134.3 s |

## Requests

| Request | Count | Median | 95th percentile |
|---|---|---|---|
| autosave | 20 | 180 ms | 306 ms |
| join the test | 10 | 310 ms | 885 ms |
| judge: one submission | 226 | 197 ms | 364 ms |
| judge: release results | 1 | 287 ms | 287 ms |
| judge: standings | 233 | 224 ms | 403 ms |
| judge: submissions list | 232 | 226 ms | 437 ms |
| open My tests | 10 | 116 ms | 179 ms |
| open a problem | 20 | 178 ms | 345 ms |
| open history | 20 | 146 ms | 271 ms |
| open sign-in page | 13 | 18 ms | 376 ms |
| open the overview | 10 | 162 ms | 216 ms |
| poll a run | 490 | 113 ms | 242 ms |
| poll a submission | 3376 | 109 ms | 239 ms |
| run on public cases | 10 | 241 ms | 317 ms |
| sign in | 13 | 1596 ms | 1923 ms |
| submit | 20 | 369 ms | 695 ms |

## Containers

100% CPU is one core.

| Service | CPU average | CPU peak | Memory peak |
|---|---|---|---|
| db | 81% | 130% | 70 MiB |
| mailpit | 1% | 15% | 38 MiB |
| redis | 4% | 24% | 27 MiB |
| runner | 12% | 69% | 191 MiB |
| sandbox containers (total) | 95% | 209% | 59 MiB |
| web | 90% | 325% | 143 MiB |
| worker | 25% | 114% | 573 MiB |
