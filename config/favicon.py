"""The site icon at the root of the site, where browsers look for it. Public: no sign-in needed."""

from pathlib import Path

from django.conf import settings
from django.http import HttpResponse
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_safe

FOLDER = Path(settings.BASE_DIR) / "accounts" / "static"
CONTENT_TYPES = {"svg": "image/svg+xml", "png": "image/png", "ico": "image/x-icon"}


@require_safe
@cache_control(public=True, max_age=86400)
def favicon(request, extension):
    return HttpResponse((FOLDER / f"favicon.{extension}").read_bytes(), content_type=CONTENT_TYPES[extension])
