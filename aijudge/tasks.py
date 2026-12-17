import logging

from celery import shared_task

from aijudge.assistant import create_suggestions
from aijudge.service import review_submission

logger = logging.getLogger(__name__)


@shared_task(acks_late=True)
def ai_review_submission(submission_id):
    review = review_submission(submission_id)
    logger.info("AI review for submission %s: %s", submission_id, review.status)


@shared_task
def suggest_test_inputs(problem_id, user_id, count=5):
    created = create_suggestions(problem_id, user_id, count=count)
    logger.info("AI suggested %s inputs for problem %s", created, problem_id)
