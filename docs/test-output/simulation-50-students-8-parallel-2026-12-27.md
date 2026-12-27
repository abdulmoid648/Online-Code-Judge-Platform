# Simulation report: 50 students

2026-12-27 17:59 PKT. 2 judges, students arriving over 30 s, up to 20 s of thinking time per problem. The class took 255 s.

| Measure | Result |
|---|---|
| Virtual students | 50 |
| Requests | 9571 |
| Successful requests | 100.00% |
| Page and API response time, median / 95th percentile | 297 ms / 844 ms |
| Submissions | 100 |
| Queue wait, median / 95th percentile | 53.6 s / 80.4 s |
| Submit to verdict, median / 95th percentile | 59.3 s / 87.4 s |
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
| correct (Python) | 35 | AC 35 | 59.1 s |
| correct (C++) | 15 | AC 15 | 52.2 s |
| wrong answer | 5 | WA 5 | 69.5 s |
| correct (JavaScript) | 10 | AC 10 | 60.1 s |
| compile error | 5 | CE 5 | 64.5 s |
| runtime error | 5 | RE 5 | 60.5 s |
| time limit | 5 | TLE 5 | 54.2 s |
| malicious: memory bomb | 5 | MLE 5 | 67.5 s |
| malicious: network | 5 | RE 5 | 61.5 s |
| malicious: huge output | 5 | OLE 5 | 65.2 s |
| malicious: fork bomb | 5 | TLE 5 | 57.9 s |

## Requests

| Request | Count | Median | 95th percentile |
|---|---|---|---|
| autosave | 100 | 407 ms | 1179 ms |
| join the test | 50 | 345 ms | 1143 ms |
| judge: one submission | 149 | 306 ms | 1267 ms |
| judge: release results | 1 | 102 ms | 102 ms |
| judge: standings | 156 | 378 ms | 1003 ms |
| judge: submissions list | 155 | 368 ms | 1213 ms |
| open My tests | 50 | 107 ms | 610 ms |
| open a problem | 100 | 278 ms | 929 ms |
| open history | 100 | 214 ms | 737 ms |
| open sign-in page | 53 | 27 ms | 186 ms |
| open the overview | 50 | 137 ms | 753 ms |
| poll a run | 1531 | 359 ms | 901 ms |
| poll a submission | 6873 | 275 ms | 776 ms |
| run on public cases | 50 | 478 ms | 982 ms |
| sign in | 53 | 660 ms | 2247 ms |
| submit | 100 | 564 ms | 1206 ms |

## Containers

100% CPU is one core.

| Service | CPU average | CPU peak | Memory peak |
|---|---|---|---|
| db | 58% | 98% | 100 MiB |
| mailpit | 0% | 6% | 11 MiB |
| redis | 1% | 3% | 5 MiB |
| runner | 20% | 33% | 186 MiB |
| sandbox containers (total) | 154% | 283% | 220 MiB |
| web | 51% | 82% | 150 MiB |
| worker | 12% | 62% | 315 MiB |
