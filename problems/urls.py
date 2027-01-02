from django.urls import path

from problems import views

app_name = "problems"
urlpatterns = [
    path("", views.problem_list, name="list"),
    path("new/", views.problem_create, name="create"),
    path("preview/", views.markdown_preview, name="preview"),
    path("<int:pk>/", views.problem_detail, name="detail"),
    path("<int:pk>/edit/", views.problem_edit, name="edit"),
    path("<int:pk>/archive/", views.problem_archive, name="archive"),
    path("<int:pk>/restore/", views.problem_restore, name="restore"),
    path("<int:pk>/publish/", views.problem_publish, name="publish"),
    path("<int:pk>/cases/new/", views.case_create, name="case_create"),
    path("<int:pk>/cases/import/", views.case_import, name="case_import"),
    path("<int:pk>/cases/export/", views.case_export, name="case_export"),
    path("<int:pk>/cases/<int:case_pk>/edit/", views.case_edit, name="case_edit"),
    path("<int:pk>/cases/<int:case_pk>/delete/", views.case_delete, name="case_delete"),
]
