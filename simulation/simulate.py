"""Simulate a class taking a timed test, then check every result.

Virtual students sign in, join with the access code, open the problems, autosave, run and submit.
Virtual judges read the submissions and results pages at the same time. Everything goes through the
website over HTTP; the database is used only to create the class and to check the outcome.

Progress goes to stderr and the Markdown report to stdout. The exit code is 1 if any check fails.
"""

import argparse
import json
import os
import random
import re
import secrets
import statistics
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from datetime import timedelta
from http.cookiejar import CookieJar
from pathlib import Path

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from aijudge.models import AIReview
from assessments.models import Assessment, AssessmentProblem
from problems.models import Problem, TestCase
from problems.publishing import publish_problem
from submissions.models import Submission

BASE = os.getenv("SIM_BASE_URL", "http://web:8000")
MAILPIT = os.getenv("SIM_MAILPIT_URL", "http://mailpit:8025")
STATS = Path("/stats/stats.csv")
TARGET_MEDIAN_S = 10
POLL_S = 0.5
OPERATORS = ("+", "-")

READ = "a, b = map(int, input().split())\n"
CPP = "#include <iostream>\nint main(){{long long a,b;std::cin>>a>>b;std::cout<<(a {op} b){end};}}\n"
# name -> (language, code, verdicts that count as right). {op} is the problem's operator.
PROGRAMS = {
    "correct (Python)": ("python", READ + "print(a {op} b)\n", {"AC"}),
    "correct (C++)": ("cpp", CPP.replace("{end}", ""), {"AC"}),
    "wrong answer": ("python", READ + "print((a {op} b) + 1)\n", {"WA"}),
    "correct (JavaScript)": (
        "javascript",
        "const [a, b] = require('fs').readFileSync(0, 'utf8').trim().split(' ').map(Number);\nconsole.log(a {op} b);\n",
        {"AC"}),
    "compile error": ("cpp", "int main() {{ return missing_name; }}\n", {"CE"}),
    "runtime error": ("python", READ + "print(a // 0)\n", {"RE"}),
    "time limit": ("python", "while True:\n    pass\n", {"TLE"}),
    "malicious: memory bomb": ("python", "x = []\nwhile True:\n    x.append(' ' * 10**6)\n", {"MLE"}),
    "malicious: network": ("python", "import socket\nsocket.create_connection(('1.1.1.1', 80), timeout=1)\n", {"RE"}),
    "malicious: huge output": ("python", "while True:\n    print('x' * 1000)\n", {"OLE"}),
    "malicious: fork bomb": (
        "python", "import os\nwhile True:\n    try:\n        os.fork()\n    except OSError:\n        pass\n",
        {"TLE", "RE", "MLE"}),
}
# One full turn of the mix: 12 of 20 submissions are correct, 4 fail in ordinary ways, 4 are malicious.
MIX = [
    "correct (Python)", "wrong answer", "correct (C++)", "malicious: memory bomb", "correct (Python)",
    "compile error", "correct (JavaScript)", "correct (Python)", "malicious: network", "correct (C++)",
    "runtime error", "correct (Python)", "malicious: huge output", "correct (Python)", "correct (C++)",
    "time limit", "correct (Python)", "malicious: fork bomb", "correct (JavaScript)", "correct (Python)",
]


def log(text):
    print(text, file=sys.stderr, flush=True)


class Recorder:
    def __init__(self):
        self.lock = threading.Lock()
        self.times, self.errors, self.leaks, self.failed_requests = defaultdict(list), [], [], 0
        self.submissions = []  # dicts: id, kind of program, expected, verdict, queue_s, verdict_s
        self.markers = ()

    def request(self, label, seconds, error=None):
        with self.lock:
            self.times[label].append(seconds)
            if error:
                self.failed_requests += 1
                self.errors.append(f"{label}: {error}")

    def error(self, text):
        with self.lock:
            self.errors.append(text)

    def check_leak(self, label, body):
        found = [marker for marker in self.markers if marker in body]
        if found:
            with self.lock:
                self.leaks.append(f"{label}: {found[0]}")


class Browser:
    """A signed-in visitor with its own cookies."""

    def __init__(self, recorder, *, student):
        self.recorder, self.student = recorder, student
        self.jar = CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def call(self, label, path, *, form=None, data=None):
        headers, body = {"Referer": BASE}, None
        if form is not None or data is not None:
            token = next((cookie.value for cookie in self.jar if cookie.name == "csrftoken"), "")
            headers["X-CSRFToken"] = token
            if form is not None:
                body = urllib.parse.urlencode(form | {"csrfmiddlewaretoken": token}).encode()
            else:
                body, headers["Content-Type"] = json.dumps(data).encode(), "application/json"
        started, error, text, url = time.monotonic(), None, "", ""
        try:
            with self.opener.open(urllib.request.Request(BASE + path, data=body, headers=headers), timeout=60) as reply:
                text, url = reply.read().decode("utf-8", "replace"), reply.url
        except urllib.error.HTTPError as exc:
            text, error = exc.read().decode("utf-8", "replace"), f"HTTP {exc.code}"
        except OSError as exc:
            error = type(exc).__name__
        self.recorder.request(label, time.monotonic() - started, error)
        if self.student:
            self.recorder.check_leak(label, text)
        if error:
            raise RuntimeError(f"{label}: {error}")
        return text, url

    def login(self, email, password):
        self.call("open sign-in page", reverse("accounts:login"))
        _, url = self.call("sign in", reverse("accounts:login"), form={"email": email, "password": password})
        if not url.endswith(reverse("accounts:dashboard")):
            raise RuntimeError(f"{email} could not sign in")


class Classroom:
    """Creates the accounts, problems and test for one run."""

    def __init__(self, users, judges):
        run = secrets.token_hex(4)
        self.password, self.title = secrets.token_urlsafe(16), f"Simulation {run}"
        accounts = get_user_model().objects
        self.judges = [accounts.create_user(email=f"judge{i}.{run}@sim.local", password=self.password, role="teacher",
                                            email_verified=True).email for i in range(judges)]
        self.students = [accounts.create_user(email=f"student{i:03d}.{run}@sim.local", password=self.password,
                                              role="student", email_verified=True).email for i in range(users)]
        owner = accounts.get(email=self.judges[0])
        now = timezone.now()
        self.test = Assessment.objects.create(
            owner=owner, title=self.title, starts_at=now - timedelta(minutes=1), ends_at=now + timedelta(hours=3),
            duration_minutes=120, allowed_languages=["python", "cpp", "javascript"],
        )
        self.markers, self.problems = [], []
        for number, operator in enumerate(OPERATORS):
            self.problems.append(self.problem(owner, number, operator))
            AssessmentProblem.objects.create(assessment=self.test, problem=self.problems[-1], order=number)

    def problem(self, owner, number, operator):
        problem = Problem.objects.create(
            title=f"{self.title}: a {operator} b", statement=f"Read a and b. Print a {operator} b.", created_by=owner,
            time_limit_ms=1000, memory_limit_mb=128, marks=100, ai_weight_percent=20, reference_language="python",
            reference_solution=(READ + "print(a {op} b)\n").format(op=operator),
        )
        for index in range(10):
            hidden = index >= 2
            # Hidden values are distinctive numbers, so a leak can be found by searching any response.
            a, b = (91_730_001 + 1000 * number + index, 18_460_002 + 1000 * number + 7 * index) if hidden else (index + 5, 2)
            answer = a + b if operator == "+" else a - b
            if hidden:
                self.markers += [str(a), str(b), str(answer)]
            TestCase.objects.create(problem=problem, name=f"case {index}", input_text=f"{a} {b}\n", position=index,
                                    expected_output=f"{answer}\n", visibility="hidden" if hidden else "public")
        result = publish_problem(problem)
        if not result.published:
            raise SystemExit(f"Setup failed: {result.problems}")
        return problem


def wait_for_verdict(browser, submission_id, label):
    """Poll like the solve page does. Returns (reply, seconds until it left the queue)."""
    started, queue_s = time.monotonic(), None
    while time.monotonic() - started < 1800:
        body, _ = browser.call(label, reverse("assessments:api_submission", args=[submission_id]))
        reply = json.loads(body)
        if queue_s is None and reply["status"] != "queued":
            queue_s = time.monotonic() - started
        if reply["status"] == "finished":
            return reply, queue_s
        time.sleep(POLL_S)
    raise RuntimeError(f"submission {submission_id} had no verdict after 30 minutes")


def student(room, recorder, index, delay, think):
    try:
        time.sleep(delay)
        browser = Browser(recorder, student=True)
        browser.login(room.students[index], room.password)
        browser.call("open My tests", reverse("assessments:student_home"))
        _, url = browser.call("join the test", reverse("assessments:join"),
                              form={"access_code": room.test.access_code, "password": ""})
        match = re.search(r"/attempt/(\d+)/", url)
        if not match:
            raise RuntimeError(f"student {index} could not join")
        attempt = match.group(1)
        chooser = random.Random(index)
        for number, problem in enumerate(room.problems):
            name = MIX[(index * len(room.problems) + number) % len(MIX)]
            language, code, expected = PROGRAMS[name]
            payload = {"language": language, "code": code.format(op=OPERATORS[number], end="")}
            args = [attempt, problem.pk]
            browser.call("open a problem", reverse("assessments:solve", args=args))
            time.sleep(chooser.uniform(0, think))
            browser.call("autosave", reverse("assessments:api_draft", args=args), data=payload)
            if number == 0:
                body, _ = browser.call("run on public cases", reverse("assessments:api_run", args=args),
                                       data=payload | {"custom_input": ""})
                wait_for_verdict(browser, json.loads(body)["id"], "poll a run")
            body, _ = browser.call("submit", reverse("assessments:api_submit", args=args), data=payload)
            submission_id = json.loads(body)["id"]
            record = {"id": submission_id, "program": name, "expected": expected, "verdict": None}
            with recorder.lock:
                recorder.submissions.append(record)
            started = time.monotonic()
            reply, queue_s = wait_for_verdict(browser, submission_id, "poll a submission")
            record.update(verdict=reply["verdict"], queue_s=queue_s, verdict_s=time.monotonic() - started)
            browser.call("open history", reverse("assessments:api_submissions", args=args))
        browser.call("open the overview", reverse("assessments:attempt", args=[attempt]))
    except Exception as exc:  # noqa: BLE001 - one student's failure is a finding, not a crash
        recorder.error(f"student {index}: {exc}")


def judge(room, recorder, done):
    """Keep reading the submissions list, one submission and the standings until the students finish."""
    try:
        browser = Browser(recorder, student=False)
        browser.login(room.judges[0], room.password)
        while not done.is_set():
            browser.call("judge: submissions list", reverse("submissions:assessment_list", args=[room.test.pk]))
            browser.call("judge: standings", reverse("submissions:results", args=[room.test.pk]))
            if recorder.submissions:
                newest = recorder.submissions[-1]["id"]
                browser.call("judge: one submission", reverse("submissions:detail", args=[newest]))
            done.wait(2)
    except Exception as exc:  # noqa: BLE001
        recorder.error(f"judge: {exc}")


def release(room, recorder):
    browser = Browser(recorder, student=False)
    browser.login(room.judges[0], room.password)
    browser.call("judge: standings", reverse("submissions:results", args=[room.test.pk]))
    browser.call("judge: release results", reverse("submissions:release", args=[room.test.pk]), form={})


def until(condition, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(1)
    return condition()


def released_emails(room):
    """Recipients of this run's results emails, read from the mail catcher."""
    query = urllib.parse.urlencode({"query": f'subject:"{room.title}"', "limit": 5000})
    # Bandit B310 accepted: a load-test tool; MAILPIT is the operator's own SIM_MAILPIT_URL.
    with urllib.request.urlopen(f"{MAILPIT}/api/v1/search?{query}", timeout=30) as reply:  # nosec B310
        messages = json.load(reply)["messages"]
    return [to["Address"] for message in messages for to in message["To"]]


def stats_size():
    return STATS.stat().st_size if STATS.exists() else 0


def container_usage(skip):
    """CPU and memory samples per service since byte `skip` of the sampler's file (older bytes are earlier runs)."""
    units = {"KiB": 1 / 1024, "MiB": 1, "GiB": 1024, "B": 1 / 1024**2}
    prefix, usage = f"{os.getenv('SIM_PROJECT', 'ocjp-sim')}-", defaultdict(list)
    if not STATS.exists():
        return {}
    for sample in STATS.read_bytes()[skip:].decode().split("---\n"):
        sandboxes = [0.0, 0.0]
        for line in sample.splitlines():
            match = re.fullmatch(r"([^,]+),([\d.]+)%,([\d.]+)([KMG]?i?B) / .*", line.strip())
            if not match:
                continue
            name, cpu, memory = match[1], float(match[2]), float(match[3]) * units.get(match[4], 0)
            if name.startswith("ocjp-sbx-"):
                sandboxes[0] += cpu
                sandboxes[1] += memory
            elif name.startswith(prefix):
                service = re.sub(r"-(run-)?\w+$", "", name[len(prefix):])
                if service not in ("stats", "simulation", "mock-ai"):
                    usage[service].append((cpu, memory))
        if any(sandboxes):
            usage["sandbox containers (total)"].append(tuple(sandboxes))
    return usage


def percentile(values, share):
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(share * (len(ordered) - 1)))] if ordered else 0.0


def check_results(room, recorder, users):
    expected_total = users * len(room.problems)
    submissions = recorder.submissions
    rows = {row.pk: row for row in Submission.objects.filter(attempt__assessment=room.test, kind="submit")
            .prefetch_related("case_results")}
    reviews = {review.submission_id: review for review in AIReview.objects.filter(submission_id__in=rows)}
    wrong = [f"#{item['id']} {item['program']}: {item['verdict']}" for item in submissions
             if item["verdict"] not in item["expected"]]
    unfinished = [pk for pk, row in rows.items() if row.status != "finished"]
    # A second judging pass would leave a new generation, extra case rows or a second AI review attempt.
    twice = [pk for pk, row in rows.items() if row.judge_generation or
             (row.verdict != "CE" and row.case_results.count() != row.total_count) or
             (pk in reviews and reviews[pk].attempts != 1)]
    unreviewed = [pk for pk in rows if pk not in reviews or reviews[pk].status != "done"]
    emails = Counter(released_emails(room))
    server_errors = [error for error in recorder.errors if re.search(r"HTTP 5\d\d", error)]
    return [
        ("Every student finished", not [e for e in recorder.errors if e.startswith(("student", "judge:"))],
         f"{len(recorder.errors)} errors"),
        ("Every verdict is the expected one", not wrong and len(submissions) == expected_total,
         f"{len(submissions) - len(wrong)} of {expected_total}" + (f"; wrong: {wrong[:5]}" if wrong else "")),
        ("No submission lost", len(rows) == expected_total and not unfinished
         and set(rows) == {item["id"] for item in submissions}, f"{len(rows)} stored, {len(unfinished)} unfinished"),
        ("No submission judged twice", not twice, f"{len(twice)} found"),
        ("No hidden test data in any student response", not recorder.leaks,
         f"{len(recorder.leaks)} found" + (f": {recorder.leaks[:3]}" if recorder.leaks else "")),
        ("An AI review stored for every submission", not unreviewed, f"{len(rows) - len(unreviewed)} of {expected_total}"),
        ("One results email per student in the mail catcher", emails == Counter(room.students),
         f"{sum(emails.values())} emails for {users} students"),
        ("No server errors (5xx)", not server_errors, f"{len(server_errors)} found"),
    ]


def report(room, recorder, checks, *, users, judges, ramp, think, elapsed, skip):
    every = [value for values in recorder.times.values() for value in values]
    failed = recorder.failed_requests
    finished = [item for item in recorder.submissions if item["verdict"]]
    waits, verdicts = [item["queue_s"] for item in finished], [item["verdict_s"] for item in finished]
    median = statistics.median(verdicts) if verdicts else float("inf")
    lines = [
        f"# Simulation report: {users} students", "",
        (f"{timezone.localtime():%Y-%m-%d %H:%M %Z}. {judges} judges, students arriving over {ramp} s, up to {think} s of "
         f"thinking time per problem. The class took {elapsed:.0f} s."), "",
        "| Measure | Result |", "|---|---|",
        f"| Virtual students | {users} |", f"| Requests | {len(every)} |",
        f"| Successful requests | {100 * (len(every) - failed) / max(1, len(every)):.2f}% |",
        (f"| Page and API response time, median / 95th percentile | {statistics.median(every) * 1000:.0f} ms / "
         f"{percentile(every, .95) * 1000:.0f} ms |"),
        f"| Submissions | {len(recorder.submissions)} |",
        f"| Queue wait, median / 95th percentile | {percentile(waits, .5):.1f} s / {percentile(waits, .95):.1f} s |",
        f"| Submit to verdict, median / 95th percentile | {median:.1f} s / {percentile(verdicts, .95):.1f} s |",
        f"| Target: median under {TARGET_MEDIAN_S} s | {'**met**' if median < TARGET_MEDIAN_S else '**not met**'} |",
        "", "## Checks", "", "| Check | Result | Detail |", "|---|---|---|",
        *[f"| {name} | {'pass' if passed else '**FAIL**'} | {detail} |" for name, passed, detail in checks],
        "", "## Submissions by program", "", "| Program | Count | Verdicts | Median time to verdict |", "|---|---|---|---|",
    ]
    for name in PROGRAMS:
        items = [item for item in finished if item["program"] == name]
        if items:
            counts = ", ".join(f"{verdict} {count}" for verdict, count in Counter(i["verdict"] for i in items).items())
            lines.append(f"| {name} | {len(items)} | {counts} | {statistics.median(i['verdict_s'] for i in items):.1f} s |")
    lines += ["", "## Requests", "", "| Request | Count | Median | 95th percentile |", "|---|---|---|---|"]
    lines += [f"| {label} | {len(values)} | {statistics.median(values) * 1000:.0f} ms | {percentile(values, .95) * 1000:.0f} ms |"
              for label, values in sorted(recorder.times.items())]
    lines += ["", "## Containers", "", "100% CPU is one core.", "",
              "| Service | CPU average | CPU peak | Memory peak |", "|---|---|---|---|"]
    lines += [f"| {service} | {statistics.mean(c for c, _ in samples):.0f}% | {max(c for c, _ in samples):.0f}% | "
              f"{max(m for _, m in samples):.0f} MiB |" for service, samples in sorted(container_usage(skip).items())]
    if recorder.errors:
        lines += ["", "## Errors", "", *[f"- {error}" for error in recorder.errors[:20]]]
    print("\n".join(lines))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--users", type=int, default=10, help="virtual students (default 10)")
    parser.add_argument("--judges", type=int, default=2, help="virtual judges reading results (default 2)")
    parser.add_argument("--ramp", type=int, default=30, help="seconds over which students arrive (default 30)")
    parser.add_argument("--think", type=int, default=20, help="longest pause before working on a problem (default 20)")
    options = parser.parse_args()
    if options.users < 1 or options.judges < 1:
        parser.error("use at least 1 user and 1 judge")

    log(f"Creating {options.users} students, {options.judges} judges and a test")
    room, recorder, done = Classroom(options.users, options.judges), Recorder(), threading.Event()
    recorder.markers = tuple(room.markers)
    skip = stats_size()
    started = time.monotonic()
    judges = [threading.Thread(target=judge, args=(room, recorder, done)) for _ in range(options.judges)]
    students = [threading.Thread(target=student, args=(room, recorder, index, options.ramp * index / options.users,
                                                       options.think)) for index in range(options.users)]
    for thread in judges + students:
        thread.start()
    while any(thread.is_alive() for thread in students):
        time.sleep(5)
        finished = sum(1 for item in recorder.submissions if item["verdict"])
        log(f"{time.monotonic() - started:5.0f} s: {len(recorder.submissions)} submitted, {finished} judged, "
            f"{len(recorder.errors)} errors")
    elapsed = time.monotonic() - started
    done.set()
    for thread in judges:
        thread.join()

    log("Waiting for the AI reviews, then releasing the results")
    total = len(recorder.submissions)
    until(lambda: AIReview.objects.filter(submission__attempt__assessment=room.test).exclude(status="pending").count()
          >= total, 120)
    try:
        release(room, recorder)
    except RuntimeError as exc:
        recorder.error(f"judge: {exc}")
    until(lambda: len(released_emails(room)) >= options.users, 60)
    checks = check_results(room, recorder, options.users)
    report(room, recorder, checks, users=options.users, judges=options.judges, ramp=options.ramp, think=options.think,
           elapsed=elapsed, skip=skip)
    failures = [name for name, passed, _ in checks if not passed]
    log("All checks passed" if not failures else f"FAILED: {failures}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
