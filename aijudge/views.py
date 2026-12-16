from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from accounts.audit import record_event
from accounts.views import role_required
from aijudge.models import TestCaseSuggestion
from aijudge.tasks import suggest_test_inputs
from problems.models import Problem, TestCase
from problems.services import add_case
from problems.views import _mark_changed

teacher_or_admin = role_required("teacher", "admin")


def _owned_problem(request, pk):
    problem = get_object_or_404(Problem, pk=pk)
    if request.user.role != "admin" and problem.created_by_id != request.user.pk:
        return None
    return problem


@teacher_or_admin
@require_POST
def suggest(request, pk):
    problem = _owned_problem(request, pk)
    if problem is None:
        return redirect("problems:list")
    if not problem.reference_solution.strip():
        messages.error(request, "Add a reference solution first: it computes the expected outputs.")
        return redirect("problems:detail", pk=problem.pk)
    suggest_test_inputs.delay(problem.pk, request.user.pk)
    messages.info(request, "Asking the AI for test inputs. Refresh in a moment to review them.")
    return redirect("problems:detail", pk=problem.pk)


@teacher_or_admin
@require_POST
def decide(request, pk, suggestion_id):
    problem = _owned_problem(request, pk)
    if problem is None:
        return redirect("problems:list")
    suggestion = get_object_or_404(TestCaseSuggestion, pk=suggestion_id, problem=problem,
                                   status=TestCaseSuggestion.Status.PENDING)
    if request.POST.get("action") == "approve":
        visibility = request.POST.get("visibility")
        if visibility not in TestCase.Visibility.values:
            visibility = TestCase.Visibility.HIDDEN
        add_case(problem, TestCase(name=f"AI suggestion {suggestion.pk}", input_text=suggestion.input_text,
                                   expected_output=suggestion.expected_output, visibility=visibility, points=1))
        _mark_changed(problem)
        suggestion.status = TestCaseSuggestion.Status.APPROVED
        record_event("ai_case_approved", actor=request.user, target=problem, details={"suggestion": suggestion.pk})
        messages.success(request, "Test case added. The problem returns to draft until validated again.")
    else:
        suggestion.status = TestCaseSuggestion.Status.REJECTED
        messages.info(request, "Suggestion rejected.")
    suggestion.save(update_fields=["status"])
    return redirect("problems:detail", pk=problem.pk)
