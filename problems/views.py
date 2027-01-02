import csv
import io
import json
import zipfile
from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Count, Q
from django.http import HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from accounts.audit import record_event
from accounts.views import role_required
from assessments.rendering import render_markdown
from problems.forms import ProblemForm, TestCaseForm
from problems.models import MAX_STATEMENT_CHARS, Problem, ProblemValidation, TestCase
from problems.publishing import publication_blockers
from problems.services import CASE_EXPORT_FIELDS, add_case, case_export_records, import_cases
from problems.tasks import validate_and_publish

VALIDATION_STALE_AFTER = timedelta(minutes=10)

teacher_or_admin = role_required("teacher", "admin")
form_methods = require_http_methods(["GET", "POST"])


def _get_owned_problem(request, pk):
    """Return the problem if the user owns it or is an administrator, otherwise None.

    Teachers never see problems (or hidden cases) authored by someone else.
    """
    problem = get_object_or_404(Problem, pk=pk)
    if request.user.role != "admin" and problem.created_by_id != request.user.pk:
        return None
    return problem


def _forbidden():
    return HttpResponseForbidden("You do not have permission to access this problem.")


def _mark_changed(problem):
    """Record that cases changed. A published problem must be validated again before reuse."""
    updates = {"updated_at": timezone.now()}
    if problem.status == Problem.Status.PUBLISHED:
        updates["status"] = Problem.Status.DRAFT
    Problem.objects.filter(pk=problem.pk).update(**updates)
    return "status" in updates


@teacher_or_admin
@require_POST
def markdown_preview(request):
    """The statement as students will see it: the same renderer and sanitizer as the solve view."""
    return JsonResponse({"html": render_markdown(request.POST.get("text", "")[:MAX_STATEMENT_CHARS])})


@teacher_or_admin
@require_GET
def problem_list(request):
    problems = Problem.objects.select_related("created_by").annotate(
        public_cases=Count("test_cases", filter=Q(test_cases__visibility=TestCase.Visibility.PUBLIC)),
        hidden_cases=Count("test_cases", filter=Q(test_cases__visibility=TestCase.Visibility.HIDDEN)),
    )
    if request.user.role != "admin":
        problems = problems.filter(created_by=request.user)
    filters = {
        "q": request.GET.get("q", "").strip()[:200],
        "status": request.GET.get("status", ""),
        "difficulty": request.GET.get("difficulty", ""),
        "tag": request.GET.get("tag", "").strip()[:40],
    }
    if filters["q"]:
        problems = problems.filter(title__icontains=filters["q"])
    if filters["status"] in Problem.Status.values:
        problems = problems.filter(status=filters["status"])
    if filters["difficulty"] in Problem.Difficulty.values:
        problems = problems.filter(difficulty=filters["difficulty"])
    if filters["tag"]:
        problems = problems.filter(tags__contains=[filters["tag"]])
    return render(
        request,
        "problems/problem_list.html",
        {
            "problems": problems,
            "filters": filters,
            "status_choices": Problem.Status.choices,
            "difficulty_choices": Problem.Difficulty.choices,
        },
    )


@teacher_or_admin
@form_methods
@never_cache
def problem_create(request):
    form = ProblemForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        problem = form.save(commit=False)
        problem.created_by = request.user
        problem.save()
        record_event("problem_created", actor=request.user, target=problem)
        messages.success(request, "Problem draft created.")
        return redirect("problems:detail", pk=problem.pk)
    return render(request, "problems/problem_form.html", {"form": form, "title": "Create problem"})


@teacher_or_admin
@require_GET
@never_cache
def problem_detail(request, pk):
    problem = _get_owned_problem(request, pk)
    if problem is None:
        return _forbidden()
    test_cases = problem.test_cases.all()
    return render(
        request,
        "problems/problem_detail.html",
        {
            "problem": problem,
            "test_cases": test_cases,
            "public_count": sum(case.visibility == TestCase.Visibility.PUBLIC for case in test_cases),
            "hidden_count": sum(case.visibility == TestCase.Visibility.HIDDEN for case in test_cases),
            "validation": problem.validations.first(),
            "suggestions": problem.suggestions.filter(status__in=["pending", "failed"])[:20],
        },
    )


@teacher_or_admin
@form_methods
@never_cache
def problem_edit(request, pk):
    problem = _get_owned_problem(request, pk)
    if problem is None:
        return _forbidden()
    was_published = problem.status == Problem.Status.PUBLISHED
    form = ProblemForm(request.POST or None, instance=problem)
    if request.method == "POST" and form.is_valid():
        problem = form.save(commit=False)
        if was_published:
            problem.status = Problem.Status.DRAFT
        problem.save()
        record_event("problem_updated", actor=request.user, target=problem)
        if was_published:
            messages.warning(request, "Problem saved and returned to draft; it must be validated again.")
        else:
            messages.success(request, "Problem saved.")
        return redirect("problems:detail", pk=problem.pk)
    return render(request, "problems/problem_form.html", {"form": form, "title": "Edit problem", "problem": problem})


@teacher_or_admin
@require_POST
def problem_archive(request, pk):
    problem = _get_owned_problem(request, pk)
    if problem is None:
        return _forbidden()
    if problem.status != Problem.Status.ARCHIVED:
        problem.status = Problem.Status.ARCHIVED
        problem.save(update_fields=["status", "updated_at"])
        record_event("problem_archived", actor=request.user, target=problem)
    messages.success(request, "Problem archived.")
    return redirect("problems:list")


@teacher_or_admin
@require_POST
def problem_restore(request, pk):
    problem = _get_owned_problem(request, pk)
    if problem is None:
        return _forbidden()
    if problem.status == Problem.Status.ARCHIVED:
        problem.status = Problem.Status.DRAFT
        problem.save(update_fields=["status", "updated_at"])
        record_event("problem_restored", actor=request.user, target=problem)
        messages.success(request, "Problem restored as a draft.")
    return redirect("problems:detail", pk=problem.pk)


@teacher_or_admin
@require_POST
def problem_publish(request, pk):
    problem = _get_owned_problem(request, pk)
    if problem is None:
        return _forbidden()
    blockers = publication_blockers(problem)
    if blockers:
        record_event("problem_publish_attempted", actor=request.user, target=problem,
                     details={"published": False, "queued": False})
        for reason in blockers:
            messages.error(request, f"Not published: {reason}")
        return redirect("problems:detail", pk=problem.pk)
    stale_before = timezone.now() - VALIDATION_STALE_AFTER
    if problem.validations.filter(
        status__in=[ProblemValidation.Status.PENDING, ProblemValidation.Status.RUNNING], created_at__gt=stale_before
    ).exists():
        messages.info(request, "Validation is already running for this problem.")
        return redirect("problems:detail", pk=problem.pk)
    validation = ProblemValidation.objects.create(
        problem=problem, requested_by=request.user, problem_updated_at=problem.updated_at
    )
    record_event("problem_publish_attempted", actor=request.user, target=problem,
                 details={"published": False, "queued": True, "validation_id": validation.pk})
    validate_and_publish.delay(validation.pk)
    messages.info(request, "Validation started: the reference solution is running in the sandbox.")
    return redirect("problems:detail", pk=problem.pk)


@teacher_or_admin
@form_methods
@never_cache
def case_create(request, pk):
    problem = _get_owned_problem(request, pk)
    if problem is None:
        return _forbidden()
    form = TestCaseForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            add_case(problem, form.save(commit=False))
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            if _mark_changed(problem):
                messages.warning(request, "Problem returned to draft; it must be validated again.")
            messages.success(request, "Test case added.")
            return redirect("problems:detail", pk=problem.pk)
    return render(request, "problems/case_form.html", {"form": form, "problem": problem, "title": "Add test case"})


@teacher_or_admin
@form_methods
@never_cache
def case_edit(request, pk, case_pk):
    problem = _get_owned_problem(request, pk)
    if problem is None:
        return _forbidden()
    case = get_object_or_404(TestCase, pk=case_pk, problem=problem)
    form = TestCaseForm(request.POST or None, instance=case)
    if request.method == "POST" and form.is_valid():
        form.save()
        if _mark_changed(problem):
            messages.warning(request, "Problem returned to draft; it must be validated again.")
        messages.success(request, "Test case updated.")
        return redirect("problems:detail", pk=problem.pk)
    return render(request, "problems/case_form.html", {"form": form, "problem": problem, "title": "Edit test case"})


@teacher_or_admin
@require_POST
def case_delete(request, pk, case_pk):
    problem = _get_owned_problem(request, pk)
    if problem is None:
        return _forbidden()
    case = get_object_or_404(TestCase, pk=case_pk, problem=problem)
    case.delete()
    if _mark_changed(problem):
        messages.warning(request, "Problem returned to draft; it must be validated again.")
    messages.success(request, "Test case deleted.")
    return redirect("problems:detail", pk=problem.pk)


@teacher_or_admin
@form_methods
@never_cache
def case_import(request, pk):
    problem = _get_owned_problem(request, pk)
    if problem is None:
        return _forbidden()
    status = 200
    if request.method == "POST":
        uploaded = request.FILES.get("file")
        if uploaded is None:
            messages.error(request, "Choose a CSV, JSON, or ZIP file.")
            status = 400
        else:
            try:
                cases = import_cases(problem, uploaded)
            except ValidationError as exc:
                messages.error(request, " ".join(exc.messages))
                status = 400
            else:
                _mark_changed(problem)
                record_event(
                    "problem_cases_imported", actor=request.user, target=problem, details={"count": len(cases)}
                )
                messages.success(request, f"Imported {len(cases)} test cases.")
                return redirect("problems:detail", pk=problem.pk)
    return render(request, "problems/case_import.html", {"problem": problem}, status=status)


@teacher_or_admin
@require_GET
@never_cache
def case_export(request, pk):
    problem = _get_owned_problem(request, pk)
    if problem is None:
        return _forbidden()
    export_format = request.GET.get("format", "json").lower()
    if export_format not in {"csv", "json", "zip"}:
        return HttpResponse("format must be csv, json, or zip", status=400, content_type="text/plain")
    records = case_export_records(problem)
    # Exports contain hidden inputs and expected outputs: keep an audit trail of who took them.
    record_event(
        "problem_cases_exported",
        actor=request.user,
        target=problem,
        details={"format": export_format, "count": len(records)},
    )
    if export_format == "csv":
        output = io.StringIO(newline="")
        writer = csv.DictWriter(output, fieldnames=CASE_EXPORT_FIELDS)
        writer.writeheader()
        writer.writerows(records)
        response = HttpResponse(output.getvalue(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="problem-{problem.pk}-cases.csv"'
        return response
    payload = json.dumps({"cases": records}, ensure_ascii=False, indent=2)
    if export_format == "json":
        response = HttpResponse(payload, content_type="application/json; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="problem-{problem.pk}-cases.json"'
        return response
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("cases.json", payload)
    response = HttpResponse(buffer.getvalue(), content_type="application/zip")
    response["Content-Disposition"] = f'attachment; filename="problem-{problem.pk}-cases.zip"'
    return response
