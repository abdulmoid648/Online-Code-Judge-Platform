import logging

from celery import shared_task
from django.db import transaction
from django.utils import timezone

from accounts.audit import record_event
from problems.models import Problem, ProblemValidation
from problems.publishing import publish_problem

logger = logging.getLogger(__name__)


@shared_task(acks_late=True)
def validate_and_publish(validation_id):
    """Run the reference solution in the sandbox and publish the problem if every case passes.

    Idempotent: a validation that already finished is left alone, so a redelivered message
    after a worker crash does nothing twice.
    """
    with transaction.atomic():
        validation = ProblemValidation.objects.select_for_update().filter(pk=validation_id).first()
        if validation is None or validation.status not in {
            ProblemValidation.Status.PENDING,
            ProblemValidation.Status.RUNNING,
        }:
            return
        validation.status = ProblemValidation.Status.RUNNING
        validation.save(update_fields=["status"])

    problem = Problem.objects.get(pk=validation.problem_id)
    result = publish_problem(problem, expected_updated_at=validation.problem_updated_at)
    if result.published:
        status = ProblemValidation.Status.PASSED
    elif result.case_results or result.failed_cases:
        status = ProblemValidation.Status.FAILED
    else:
        status = ProblemValidation.Status.ERROR
    messages = list(result.problems)
    if result.failed_cases:
        messages.append("Failing cases: " + ", ".join(result.failed_cases))
    ProblemValidation.objects.filter(pk=validation.pk).update(
        status=status, case_results=result.case_results, messages=messages, finished_at=timezone.now()
    )
    record_event(
        "problem_validation_finished",
        actor=validation.requested_by,
        target=problem,
        details={"published": result.published, "failed_case_count": len(result.failed_cases), "status": status},
    )
    logger.info("validation %s for problem %s finished: %s", validation.pk, problem.pk, status)
