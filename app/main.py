"""Builds the FastAPI app: settings, database, classifier, sign-in sessions, security headers, pages."""
from __future__ import annotations

import logging
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from .classify import get_classifier
from .config import Settings, load_settings
from .db import Base, make_engine, make_session_factory
from .security import RateLimiter, load_or_create_secret
from .seed import seed
from .web import admin, agent, auth, public
from .web.deps import LoginRequired, render
from .web.templating import build_templates

log = logging.getLogger("helpdesk")

BASE_DIR = Path(__file__).resolve().parent


def configure_logging() -> None:
    """Timestamped log lines on the console, unless the host program already set logging up."""
    if logging.getLogger().handlers or log.handlers:
        return
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)


configure_logging()
MAX_BODY_BYTES = 1_000_000

# Scripts and styles only from this site; nothing can be framed; forms only post back here.
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
)


def create_app(db_url: str | None = None, settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    url = db_url or settings.db_url
    data_dir = BASE_DIR.parent / "data"
    if url.startswith("sqlite:///"):
        data_dir = Path(url.removeprefix("sqlite:///")).parent
        data_dir.mkdir(parents=True, exist_ok=True)

    engine = make_engine(url)
    Base.metadata.create_all(engine)
    session_factory = make_session_factory(engine)
    with session_factory() as db:
        seed(db)

    sec = settings.security
    app = FastAPI(title="Helpdesk", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.session_factory = session_factory
    app.state.settings = settings
    app.state.classifier = get_classifier()
    app.state.templates = build_templates(settings)
    app.state.llm_transport = None   # tests put a fake model here
    app.state.ticket_limiter = RateLimiter(sec.ticket_limit, sec.ticket_window_seconds)
    # Failed sign-ins: strict per username, five times looser per connection so one office
    # network is not locked out by a single person's typos.
    app.state.login_user_limiter = RateLimiter(sec.login_limit, sec.login_window_seconds)
    app.state.login_ip_limiter = RateLimiter(sec.login_limit * 5, sec.login_window_seconds)

    @app.middleware("http")
    async def protect(request: Request, call_next):
        length = request.headers.get("content-length", "")
        if length.isdigit() and int(length) > MAX_BODY_BYTES:
            return JSONResponse({"detail": "That request is too large."}, status_code=413)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        if sec.secure_cookies:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        if request.url.path != "/health" and not request.url.path.startswith("/static"):
            response.headers["Cache-Control"] = "no-store"
        return response

    # Added after the middleware above so it runs first and the session is ready for the pages.
    app.add_middleware(
        SessionMiddleware, secret_key=load_or_create_secret(data_dir / "secret.key"),
        max_age=sec.session_hours * 3600, same_site="lax", https_only=sec.secure_cookies,
        session_cookie="helpdesk_session",
    )

    app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
    for module in (public, auth, agent, admin):
        app.include_router(module.router)

    # ----- errors people can understand ----------------------------------------------------------

    @app.exception_handler(LoginRequired)
    async def need_login(request: Request, exc: LoginRequired):
        target = request.url.path + (f"?{request.url.query}" if request.url.query else "")
        if request.method != "GET":
            return RedirectResponse("/login", status_code=303)
        return RedirectResponse(f"/login?next={quote(target, safe='')}", status_code=303)

    @app.exception_handler(StarletteHTTPException)
    async def http_problem(request: Request, exc: StarletteHTTPException):
        if request.url.path.startswith("/api/"):
            return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=getattr(exc, "headers", None))
        titles = {403: "Not allowed", 404: "Page not found", 405: "Not allowed", 413: "Too large"}
        return render(request, "error.html", {"title": titles.get(exc.status_code, "Something went wrong"),
                                              "message": str(exc.detail)}, status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def bad_request(request: Request, exc: RequestValidationError):
        if request.url.path.startswith("/api/"):
            return JSONResponse({"detail": "The data sent was not in the expected shape.", "errors": _plain(exc)},
                                status_code=422)
        return render(request, "error.html", {"title": "That request was not valid",
                      "message": "Go back, check what you entered and try again."}, status_code=422)

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception):
        log.exception("unhandled error on %s %s", request.method, request.url.path)
        return render(request, "error.html", {"title": "Something went wrong",
                      "message": "The problem has been logged. Please try again in a moment."}, status_code=500)

    return app


def _plain(exc: RequestValidationError) -> list[dict]:
    """Error details without echoing the submitted values back."""
    return [{"where": ".".join(str(p) for p in e["loc"]), "problem": e["msg"]} for e in exc.errors()]


app = create_app()
