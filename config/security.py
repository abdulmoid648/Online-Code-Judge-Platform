"""Security headers on every response (PBL 4.2), and the per-request nonce that lets our few inline scripts run.

Content-Security-Policy allows scripts and styles only from this site or with this request's nonce, so an
injected <script>, onclick="..." or style="..." does nothing even if a template ever failed to escape something.
"""

import secrets

PERMISSIONS_POLICY = ", ".join(
    f"{feature}=()" for feature in ("camera", "microphone", "geolocation", "payment", "usb", "interest-cohort")
) + ", fullscreen=(self)"


def content_security_policy(nonce, *, admin=False):
    return "; ".join((
        "default-src 'self'",
        f"script-src 'self' 'nonce-{nonce}'",
        # Django's admin has no inline scripts, but its change list has a <style> block without our nonce and its
        # bundled jQuery writes style attributes, so only the admin keeps inline styles.
        "style-src 'self' 'unsafe-inline'" if admin else f"style-src 'self' 'nonce-{nonce}'",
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
        response.setdefault("Content-Security-Policy",
                            content_security_policy(request.csp_nonce, admin=request.path.startswith("/admin/")))
        response.setdefault("Permissions-Policy", PERMISSIONS_POLICY)
        # Cross-Origin-Opener-Policy: same-origin comes from Django's SecurityMiddleware.
        response.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        # Every script, style and image is served from this site, so nothing cross-origin needs to load.
        response.setdefault("Cross-Origin-Embedder-Policy", "require-corp")
        user = getattr(request, "user", None)
        # Signed-in pages can hold code, marks and personal data: never keep them in a shared cache.
        if user is not None and user.is_authenticated and "Cache-Control" not in response:
            response["Cache-Control"] = "private, no-store"
        return response


def csp_nonce(request):
    """Template context: {{ csp_nonce }} for <script nonce="..."> and <style nonce="...">."""
    return {"csp_nonce": getattr(request, "csp_nonce", "")}
