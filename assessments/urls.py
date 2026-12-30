from django.urls import path

from assessments import views

app_name = "assessments"
urlpatterns = [
    path("", views.student_home, name="student_home"),
    path("join/", views.join, name="join"),
    path("<int:pk>/start/", views.start_assigned, name="start_assigned"),
    path("attempt/<int:attempt_id>/", views.attempt_overview, name="attempt"),
    path("attempt/<int:attempt_id>/finish/", views.finish_attempt, name="finish"),
    path("attempt/<int:attempt_id>/problem/<int:problem_id>/", views.solve, name="solve"),
    path("attempt/<int:attempt_id>/problem/<int:problem_id>/draft/", views.api_draft, name="api_draft"),
    path("attempt/<int:attempt_id>/problem/<int:problem_id>/events/", views.api_events, name="api_events"),
    path("attempt/<int:attempt_id>/problem/<int:problem_id>/hints/", views.api_hints, name="api_hints"),
    path("attempt/<int:attempt_id>/problem/<int:problem_id>/run/", views.api_run, name="api_run"),
    path("attempt/<int:attempt_id>/problem/<int:problem_id>/submit/", views.api_submit, name="api_submit"),
    path("attempt/<int:attempt_id>/problem/<int:problem_id>/submissions/", views.api_submissions,
         name="api_submissions"),
    path("submission/<int:submission_id>/", views.api_submission, name="api_submission"),
    path("submission/<int:submission_id>/view/", views.submission_page, name="submission"),
    path("manage/", views.manage_list, name="manage_list"),
    path("manage/new/", views.manage_create, name="manage_create"),
    path("manage/<int:pk>/", views.manage_detail, name="manage_detail"),
    path("manage/<int:pk>/edit/", views.manage_edit, name="manage_edit"),
]
