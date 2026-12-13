import base64
import binascii
import hashlib
import logging
import secrets

from anyio import to_thread
from starlette.datastructures import Headers
from starlette.responses import HTMLResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send
from starlette.websockets import WebSocketClose

from . import config
from .fhir import FhirResponse, Issue, operation_outcome
from .passwords import check_format, verify_password

log = logging.getLogger(__name__)

# Browsers show their login prompt on this header and resend the credentials
# on every later request to the same origin, including the web app's fetch() calls.
# The realm is shown in some browsers' login dialog; charset tells them to send UTF-8.
CHALLENGE = {"WWW-Authenticate": 'Basic realm="CaseFlow", charset="UTF-8"'}

# Shown by the browser only if the login prompt is cancelled (or the login keeps failing).
LOGIN_PAGE = """<!doctype html><html lang="de"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>CaseFlow</title>
<body style="font-family:system-ui,sans-serif;max-width:32rem;margin:4rem auto;padding:0 1rem">
<h1>CaseFlow</h1><p>Anmeldung erforderlich. Seite neu laden, um sich anzumelden.</p>
<p lang="en">Login required. Reload the page to sign in.</p></body></html>"""

# Successful logins, as SHA-256(user, password, stored hash), so a page load
# with dozens of requests costs one scrypt, not dozens. Emptied when full and on
# restart; a new hash invalidates it. Failed attempts are never cached.
_verified: set[bytes] = set()
_VERIFIED_MAX = 64

# The web app's own files (index.html, its scripts and styles) hold no data and are
# served without login, so the app can show its own login form. Only GET/HEAD.
PUBLIC_PREFIXES = ("/src/", "/styles/")


def is_public(method: str, path: str) -> bool:
    """True for the web app's static files, which need no login."""
    return method in ("GET", "HEAD") and (path == "/" or path.startswith(PUBLIC_PREFIXES))


def wants_challenge(headers: Headers) -> bool:
    """False for requests from the web app (``X-Requested-With: XMLHttpRequest``):
    their 401 carries no ``WWW-Authenticate``, so the browser shows no login popup
    and the app's own login form handles it. Everyone else (curl, /api/docs in a
    browser) gets the usual Basic challenge."""
    return headers.get("x-requested-with", "").lower() != "xmlhttprequest"


def auth_enabled() -> bool:
    """False only if neither CASEFLOW_USER nor CASEFLOW_PASSWORD_HASH is set
    (local ``uv run`` only; docker-compose.yml requires both)."""
    return bool(config.AUTH_USER or config.AUTH_PASSWORD_HASH)


def check_config() -> None:
    """Validate the auth settings. Called once at startup (lifespan in main.py).

    Raises RuntimeError, which stops the server, if only one of the two
    variables is set or the hash is malformed (e.g. a plain password was pasted).
    Logs a warning if auth is off.
    """
    if bool(config.AUTH_USER) != bool(config.AUTH_PASSWORD_HASH):
        raise RuntimeError("Set both CASEFLOW_USER and CASEFLOW_PASSWORD_HASH, or neither")
    if not auth_enabled():
        log.warning("CASEFLOW_USER/CASEFLOW_PASSWORD_HASH not set: auth is OFF, everyone can read and change all cases")
        return
    try:
        check_format(config.AUTH_PASSWORD_HASH)
    except ValueError as e:
        raise RuntimeError(f"CASEFLOW_PASSWORD_HASH is invalid: {e}") from None


def _credentials(header: str | None) -> tuple[str, str] | None:
    """User name and password from an ``Authorization: Basic ...`` header.

    Returns None for a missing header, another scheme (e.g. ``Bearer``), invalid
    base64, non-UTF-8 bytes, or a value without ``:``. The scheme name is
    case-insensitive (RFC 7617). Splits at the first ``:``, so the password may
    contain ``:`` but the user name may not.
    """
    if not header:
        return None
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "basic":
        return None
    try:
        decoded = base64.b64decode(token.strip(), validate=True).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError):
        return None
    user, sep, password = decoded.partition(":")
    return (user, password) if sep else None


def authenticate(user: str, password: str) -> bool:
    """True if these are valid credentials.

    The single place to replace with a user store once there are several users.
    Blocking (scrypt, about 40 ms), so call it from a worker thread. Successful
    logins are cached in ``_verified``.

    The password is always checked, even for a wrong user name, and the user
    name is compared in constant time, so the response time reveals neither
    whether a user name exists nor how much of it matched.
    """
    key = hashlib.sha256(f"{user}\0{password}\0{config.AUTH_PASSWORD_HASH}".encode()).digest()
    if key in _verified:
        return True
    user_ok = secrets.compare_digest(user.encode(), config.AUTH_USER.encode())
    password_ok = verify_password(password, config.AUTH_PASSWORD_HASH)
    if user_ok and password_ok:
        if len(_verified) >= _VERIFIED_MAX:
            _verified.clear()
        _verified.add(key)
        return True
    return False


class BasicAuthMiddleware:
    """ASGI middleware: lets a request through only with valid Basic credentials.

    Exception: GET/HEAD of the web app's own files (``is_public``), which hold no data.
    Wraps the whole app and runs before routing, so it covers every other route,
    method, StaticFiles mount, unknown path (401, not 404) and WebSocket, including
    ones added later (tests/test_auth.py walks ``app.routes`` to check this). A
    FastAPI dependency would miss the mounts; ``BaseHTTPMiddleware`` would miss
    WebSockets. Only ``lifespan`` events pass unchecked.

    On success the user name is stored in ``scope["user"]`` (``request.user``).
    Otherwise HTTP gets a 401 (see ``_unauthorized``) and a WebSocket is closed
    with 1008 before it is accepted (the client sees a 403). Failed attempts with
    credentials are logged with user name and client IP, never the password;
    requests without credentials are not, since every browser sends one first.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # "lifespan" (startup/shutdown) is not a client request.
        if scope["type"] not in ("http", "websocket") or not auth_enabled():
            await self.app(scope, receive, send)
            return
        if scope["type"] == "http" and is_public(scope["method"], scope["path"]):
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        creds = _credentials(headers.get("authorization"))
        # scrypt takes tens of ms: run it in a worker thread, not on the event loop.
        if creds is not None and await to_thread.run_sync(authenticate, *creds):
            scope["user"] = creds[0]
            await self.app(scope, receive, send)
            return

        if creds is not None:
            client = scope.get("client")
            log.warning("Failed login for user %r from %s", creds[0], client[0] if client else "?")
        if scope["type"] == "websocket":
            await WebSocketClose(code=1008)(scope, receive, send)  # rejected before accept: HTTP 403
            return
        await _unauthorized(scope["path"], wants_challenge(headers))(scope, receive, send)


def _unauthorized(path: str, challenge: bool = True) -> Response:
    """401, with the login challenge (which makes the browser show its login dialog)
    unless the request comes from the web app (see ``wants_challenge``).

    Under ``/api`` the body is a FHIR OperationOutcome (code ``login``), like every
    other API error; elsewhere a short HTML page, shown if the dialog is cancelled.
    """
    headers = CHALLENGE if challenge else None
    if path == "/api" or path.startswith("/api/"):
        return FhirResponse(
            operation_outcome([Issue("Authentication required", code="login")]),
            status_code=401,
            headers=headers,
        )
    return HTMLResponse(LOGIN_PAGE, status_code=401, headers=headers)
