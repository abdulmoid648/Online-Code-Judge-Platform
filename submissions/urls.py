from django.urls import path

from submissions import views

app_name = "submissions"
urlpatterns = [
    path("queue/", views.queue_status, name="queue"),
    path("test/<int:pk>/", views.assessment_submissions, name="assessment_list"),
    path("test/<int:pk>/results/", views.results, name="results"),
    path("test/<int:pk>/results.csv", views.results_csv, name="results_csv"),
    path("test/<int:pk>/analytics/", views.analytics, name="analytics"),
    path("test/<int:pk>/drafts/", views.drafts, name="drafts"),
    path("test/<int:pk>/similarity/", views.similarity, name="similarity"),
    path("test/<int:pk>/leaderboard/", views.leaderboard, name="leaderboard"),
    path("test/<int:pk>/release/", views.release, name="release"),
    path("test/<int:pk>/problem/<int:problem_id>/rejudge/", views.rejudge_problem, name="rejudge_problem"),
    path("<int:submission_id>/", views.submission_detail, name="detail"),
    path("<int:submission_id>/rejudge/", views.rejudge, name="rejudge"),
    path("<int:submission_id>/override/", views.override, name="override"),
]
