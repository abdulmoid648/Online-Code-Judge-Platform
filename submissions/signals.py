from celery.signals import worker_ready


@worker_ready.connect
def recover_after_restart(**kwargs):
    """When a worker starts, re-queue jobs a crashed worker left behind and close expired attempts."""
    from submissions.tasks import requeue_stuck_submissions, sweep_expired_attempts

    requeue_stuck_submissions.delay(older_than_s=60)
    sweep_expired_attempts.delay()
