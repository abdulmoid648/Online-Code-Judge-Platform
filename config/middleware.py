"""Friendly pages for the short plain-text errors that views return (for example HttpResponseForbidden("...")).

Responses that are already full pages, JSON, files or streams are left alone, so the API keeps its JSON errors.
"""

from django.shortcuts import render

PAGES = {400: "400.html", 403: "403.html", 404: "404.html"}
MAX_MESSAGE_CHARS = 300


class FriendlyErrorMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        template = PAGES.get(response.status_code)
        if template is None or getattr(response, "streaming", False):
            return response
        if not response.get("Content-Type", "").startswith("text/html"):
            return response
        body = response.content.decode(response.charset or "utf-8", "replace").strip()
        if "<html" in body[:500].lower() or body[:15].lower().startswith("<!doctype"):
            return response
        # The message is plain text written by our own views; the template escapes it.
        page = render(request, template, {"message": body[:MAX_MESSAGE_CHARS]}, status=response.status_code)
        for header in ("WWW-Authenticate", "Retry-After"):
            if header in response:
                page[header] = response[header]
        return page
