"""Security headers on every response (PBL 4.2), and the per-request nonce that lets our few inline scripts run.

Content-Security-Policy allows scripts only from this site or with this request's nonce, so an injected
<script> or onclick="..." does not run even if a template ever failed to escape something.
"""

import secrets

PERMISSIONS_POLICY = ", ".join(
    f"{feature}=()" for feature in ("camera", "microphone", "geolocation", "payment", "usb", "interest-cohort")
) + ", fullscreen=(self)"


def content_security_policy(nonce):
    return "; ".join((
        "default-src 'self'",
        f"script-src 'self' 'nonce-{nonce}'",
        # Inline style attributes are kept for simplicity; styles cannot run code.
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data:",
        "font-src 'self'",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ))


class SecurityHeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.csp_nonce = secrets.token_urlsafe(16)
        response = self.get_response(request)
        # The Django admin ships its own inline scripts without our nonce, so it gets no script rule.
        if not request.path.startswith("/admin/"):
            response.setdefault("Content-Security-Policy", content_security_policy(request.csp_nonce))
        response.setdefault("Permissions-Policy", PERMISSIONS_POLICY)
        # Cross-Origin-Opener-Policy: same-origin comes from Django's SecurityMiddleware.
        response.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        user = getattr(request, "user", None)
        # Signed-in pages can hold code, marks and personal data: never keep them in a shared cache.
        if user is not None and user.is_authenticated and "Cache-Control" not in response:
            response["Cache-Control"] = "private, no-store"
        return response


def csp_nonce(request):
    """Template context: {{ csp_nonce }} for <script nonce="...">."""
    return {"csp_nonce": getattr(request, "csp_nonce", "")}
