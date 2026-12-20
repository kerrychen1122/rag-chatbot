"""Security headers on every response, telling the browser to apply stricter rules to this site.

- Content-Security-Policy: only this site's own scripts, styles and connections run. Even if someone
  managed to put a <script> or an inline event handler into a page, the browser would not run it.
  There are no inline scripts or style attributes in the pages for this reason.
- X-Frame-Options / frame-ancestors: no other site may show these pages in a frame (clickjacking).
- X-Content-Type-Options: a file is used as the type the server says, never guessed (no uploaded
  text turning into a page or a script).
- Referrer-Policy: links to other sites are not told which page they came from.
- Permissions-Policy: only the microphone (voice input) may be used, and only by this site.
- Strict-Transport-Security: with HTTPS_ONLY, browsers use HTTPS for this site from then on.
"""

from __future__ import annotations

from . import config

CONTENT_SECURITY_POLICY = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self'",
    "img-src 'self' data: blob:",
    "media-src 'self' blob:",  # spoken answers are played from a blob: URL
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])


def security_headers() -> list[tuple[bytes, bytes]]:
    headers = [
        (b"content-security-policy", CONTENT_SECURITY_POLICY.encode()),
        (b"x-frame-options", b"DENY"),
        (b"x-content-type-options", b"nosniff"),
        (b"referrer-policy", b"same-origin"),
        (b"permissions-policy", b"camera=(), geolocation=(), payment=(), microphone=(self)"),
        (b"cross-origin-opener-policy", b"same-origin"),
    ]
    if config.HTTPS_ONLY:
        headers.append((b"strict-transport-security", b"max-age=31536000"))
    return headers


class SecurityHeaders:
    """Outermost ASGI middleware: adds the headers to every response, errors and redirects included.
    A header the route already set (e.g. its own X-Content-Type-Options) is kept, not duplicated."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                current = list(message.get("headers") or [])
                present = {name.lower() for name, _ in current}
                message["headers"] = current + [h for h in security_headers() if h[0] not in present]
            await send(message)

        await self.app(scope, receive, send_with_headers)
