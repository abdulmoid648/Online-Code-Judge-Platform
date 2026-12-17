from django.contrib import admin
from django.shortcuts import redirect
from django.urls import include, path

from config.health import health


def home(request):
    return redirect("accounts:dashboard" if request.user.is_authenticated else "accounts:login")


urlpatterns = [
    path("", home, name="home"),
    path("health/", health, name="health"),
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("problems/", include("problems.urls")),
    path("tests/", include("assessments.urls")),
    path("submissions/", include("submissions.urls")),
    path("ai/", include("aijudge.urls")),
]
