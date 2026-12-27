import logging

from celery import shared_task

from assessments.hints import generate_hint

logger = logging.getLogger(__name__)


@shared_task(acks_late=True)
def write_hint(hint_id):
    logger.info("hint %s: %s", hint_id, generate_hint(hint_id).status)
