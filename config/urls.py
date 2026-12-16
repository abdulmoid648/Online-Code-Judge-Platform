from django.contrib import admin
from django.urls import include, path

from config.health import health

urlpatterns = [
    path("health/", health, name="health"),
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("problems/", include("problems.urls")),
    path("tests/", include("assessments.urls")),
    path("submissions/", include("submissions.urls")),
    path("ai/", include("aijudge.urls")),
]
