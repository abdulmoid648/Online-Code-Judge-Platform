from accounts.emails import queue_email


def send_results_released(assessment, student):
    """Tell a student their results are ready. Never includes scores or test data."""
    body = (
        f"Hello,\n\nResults for \"{assessment.title}\" have been released.\n"
        f"Sign in to the Code Judge and open My tests to see your score and feedback.\n"
    )
    return queue_email("results", student.email, f"Results released: {assessment.title}", body)
