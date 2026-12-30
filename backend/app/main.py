import logging
from contextlib import asynccontextmanager
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError, IntegrityError, SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api import afe, assistant, auth, audit, backup, business_dashboard, casing_policy_reports, cost_intelligence, cost_reconciliation, costing_sets, custom_data, daily_cost, database_browser, drilling_paths as drilling_paths_router, fuel_cost, invoice_management, invoice_processing, lih_cost, master_data, mud_cost, ndt_inspection, rbac, record_templates, report_builder, rig_well, security, service_master, sow_adjustment, usage_reports, vendor_master
from app.api.advisory import router as advisory_router
from app.api.catalogue_items import ITEM_ROUTERS, catalogue_error_handler
from app.api.catalogue_options import router as catalogue_options_router
from app.bootstrap import bootstrap_admin
from app.core.body_limits import BodySizeLimitMiddleware
from app.core.config import canonical_origin, get_settings, origin_from_url
from app.core.performance import CacheInvalidationMiddleware, RequestBudgetMiddleware
from app.core.logging import configure_logging
from app.services import backup as backup_service
from app.services.catalogue import CatalogueError
from app.services.export_receipts import capture_export

log = logging.getLogger("app")
settings = get_settings()
configure_logging()

# Bumped when the API surface changes in a way a browser tab could notice; the
# health probe and the error messages quote it so a stale deployment is obvious.
from app.core.version import API_VERSION
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
# Writes that authenticate with the refresh cookie are the only ones a cross-site
# request could ride on; every other write needs a bearer token the browser does
# not attach automatically.
COOKIE_WRITE_PREFIX = "/api/v1/auth/"
MAX_JSON_BODY = settings.max_json_body_mb * 1024 * 1024


@asynccontextmanager
async def lifespan(app: FastAPI):
    """On a new device the database is empty, so offer to create the first administrator."""
    log.info("Starting %s in %s mode; settings %s", settings.app_name, settings.environment, settings.safe_summary())
    if settings.is_production and settings.bootstrap_admin_on_startup and not settings.seed_admin_email:
        log.warning("Bootstrap is enabled in production; remove SEED_ADMIN_PASSWORD after the first start")
    result = bootstrap_admin()
    (log.warning if result.needs_attention else log.info)(result.message)
    # The backup scheduler is process-local and only acts when a workspace has
    # enabled a schedule; in-process workers are single-instance by design.
    if backup_service.start_scheduler():
        log.info("Backup scheduler started")
    yield


app = FastAPI(
    title=settings.app_name,
    description=settings.app_tagline,
    version=API_VERSION,
    lifespan=lifespan,
    dependencies=[Depends(capture_export)],
    docs_url="/docs" if settings.docs_enabled else None,
    redoc_url="/redoc" if settings.docs_enabled else None,
    openapi_url="/openapi.json" if settings.docs_enabled else None,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "Accept", "X-Export-Key"],
    expose_headers=["Retry-After", "X-Document-Page-Count"],
    max_age=600,
)


@app.middleware("http")
async def host_guard(request: Request, call_next):
    """Refuse unexpected Host values when a deployment configures an allowlist.

    Compose enforces names at nginx as well. Render has no configurable nginx in
    its request path, so this protects direct service-host access and Vercel
    rewrites without trusting an attacker-supplied wildcard or forwarded header.
    """
    allowed = settings.allowed_host_list
    if allowed:
        header = request.headers.get("host", "")
        try:
            parts = urlsplit("//" + header)
            invalid = bool(parts.username or parts.password or parts.path or parts.query or parts.fragment)
            _ = parts.port  # Validate a supplied port even though policy keys on hostname.
            host = (parts.hostname or "").lower().rstrip(".")
        except ValueError:
            invalid = True
            host = ""
        if invalid or host not in allowed:
            return JSONResponse(status_code=400, content={"detail": "This hostname is not allowed to call the API."})
    return await call_next(request)


@app.middleware("http")
async def origin_guard(request: Request, call_next):
    """Reject cross-site writes that rely on the browser's refresh cookie.

    SameSite=Lax already blocks most cross-site form posts, but it is a browser
    default rather than an authorisation decision. Any request that carries an
    ``Origin`` (or, failing that, a ``Referer``) must match the configured
    front-end origin exactly. Both sides of that comparison are canonical
    ``scheme://host[:port]`` values (see :mod:`app.core.config`), so a header
    that differs only by case or a default port still matches, while anything
    unparseable matches nothing. Non-browser clients that send neither header —
    CLI and integration callers — keep working.
    """
    if request.method not in SAFE_METHODS and request.url.path.startswith(COOKIE_WRITE_PREFIX):
        allowed = set(settings.cors_origin_list)
        site = (request.headers.get("sec-fetch-site") or "").lower()
        if site == "cross-site":
            return JSONResponse(status_code=403, content={"detail": "Cross-site requests are not accepted."})
        origin = request.headers.get("origin")
        if origin and canonical_origin(origin) not in allowed:
            return JSONResponse(status_code=403, content={"detail": "This origin is not allowed to call the API."})
        if not origin:
            referer = request.headers.get("referer")
            if referer:
                # A Referer names a page, not an origin: reduce it to
                # scheme://host[:port] the same way the allow-list was
                # normalized. Anything unparseable yields "" and is refused.
                if origin_from_url(referer) not in allowed:
                    return JSONResponse(status_code=403, content={"detail": "This origin is not allowed to call the API."})
    return await call_next(request)


app.add_middleware(
    BodySizeLimitMiddleware,
    json_bytes=MAX_JSON_BODY,
    multipart_bytes=settings.max_multipart_body_mb * 1024 * 1024,
    backup_bytes=(settings.backup_max_upload_mb + 1) * 1024 * 1024,
)

# Performance trio, layer 2: per-principal request budgets for authenticated
# reads (the credential routes keep their existing database ledger and Nginx
# zones) and scope invalidation after every successful write. Both are no-ops in
# the test environment so the suite is unaffected, and both can be switched off
# with RATE_LIMIT_DISABLED / CACHE_DISABLED. Starlette applies middleware in
# reverse registration order, so these sit *inside* the security headers and
# *outside* the routers — which is exactly where a 429 must be answered from.
app.add_middleware(CacheInvalidationMiddleware)
app.add_middleware(RequestBudgetMiddleware)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    """Apply browser hardening headers and forbid caching of API payloads."""
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"
    response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
    if settings.secure_cookies:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


app.include_router(auth.router, prefix="/api/v1")
app.include_router(security.router, prefix="/api/v1")
app.include_router(business_dashboard.router, prefix="/api/v1")
app.include_router(assistant.router, prefix="/api/v1")
app.include_router(advisory_router, prefix="/api/v1")
app.include_router(cost_intelligence.router, prefix="/api/v1")
app.include_router(audit.router, prefix="/api/v1")
app.include_router(database_browser.router, prefix="/api/v1")
app.include_router(backup.router, prefix="/api/v1")
app.include_router(report_builder.router, prefix="/api/v1")
app.include_router(rbac.router, prefix="/api/v1")
app.include_router(costing_sets.router, prefix="/api/v1")
app.include_router(record_templates.router, prefix="/api/v1")
app.include_router(custom_data.router, prefix="/api/v1")
# Specialized vendor, service, and PO/SO routes are registered before the generic
# /master-data/{module} routes so dynamic paths do not shadow them.
app.include_router(vendor_master.router, prefix="/api/v1")
app.include_router(service_master.router, prefix="/api/v1")
app.include_router(rig_well.router, prefix="/api/v1")
app.include_router(drilling_paths_router.router, prefix="/api/v1")
app.include_router(afe.router, prefix="/api/v1")
app.include_router(sow_adjustment.router, prefix="/api/v1")
app.include_router(daily_cost.router, prefix="/api/v1")
app.include_router(cost_reconciliation.router, prefix="/api/v1")
app.include_router(mud_cost.router, prefix="/api/v1")
app.include_router(lih_cost.router, prefix="/api/v1")
app.include_router(fuel_cost.router, prefix="/api/v1")
app.include_router(ndt_inspection.router, prefix="/api/v1")
app.include_router(invoice_processing.router, prefix="/api/v1")
app.include_router(invoice_management.router, prefix="/api/v1")
app.include_router(usage_reports.router, prefix="/api/v1")
app.include_router(casing_policy_reports.router, prefix="/api/v1")
# Tangibles, consumables and catalogue lists are registered before the generic routes too.
app.include_router(catalogue_options_router, prefix="/api/v1")
for catalogue_router in ITEM_ROUTERS.values():
    app.include_router(catalogue_router, prefix="/api/v1")
app.add_exception_handler(CatalogueError, catalogue_error_handler)
from app.api import operations as operations_router
app.include_router(operations_router.router, prefix="/api/v1")
app.include_router(master_data.router, prefix="/api/v1")


@app.get("/", include_in_schema=False)
def api_root():
    """A browser that lands on the API host gets directions, not a bare "Not Found"."""
    return {
        "application": settings.app_name,
        "message": f"{settings.app_name} serves the API on this host. Open the web application to sign in.",
        "api": "/api/v1",
        "health": "/api/health",
        "version": API_VERSION,
    }


@app.get("/api/health")
def health():
    """Liveness and version only.

    Deliberately says nothing about whether an administrator exists: that fact
    tells an unauthenticated caller whether a deployment is still unclaimed. The
    first-run guidance lives in the deployment documentation.
    """
    return {"status": "ok", "api_version": API_VERSION}


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, error: StarletteHTTPException) -> JSONResponse:
    """Always answer with `{"detail": ...}` so the UI can show the message next to the data."""
    if isinstance(error.detail, dict) and "detail" in error.detail:
        detail = error.detail["detail"]
    else:
        detail = error.detail
    # FastAPI's own defaults ("Not Found", "Method Not Allowed") say nothing about
    # which call failed or why. Replace them with an actionable sentence — an
    # unmatched API path almost always means the page and the API are different
    # versions, which is exactly what a user needs to be told.
    if error.status_code == 404 and str(detail).strip().lower() == "not found":
        # Kept in the server log so an operator can see which call a browser is
        # making against a route this build does not serve.
        log.warning("Unmatched route: %s %s (API %s)", request.method, request.url.path, API_VERSION)
        detail = (
            f"The API has no {request.method} route at {request.url.path}. The page is probably newer than "
            f"the API build (API {API_VERSION}); reload after the API is updated, or report this to the administrator."
        )
    elif error.status_code == 405 and str(detail).strip().lower() == "method not allowed":
        # Starlette attaches the methods the route does serve. A browser never
        # sends a wrong method on its own — every page calls these routes with
        # the method they declare — so a 405 reaching the API is almost always a
        # proxy, web filter or extension that rewrote the request on the way in.
        # Logged with the client hints so an operator can see which hop did it.
        allowed = next((value for key, value in (error.headers or {}).items() if key.lower() == "allow"), "")
        allowed_text = " or ".join(part.strip() for part in allowed.split(",") if part.strip()) or "another method"
        log.warning(
            "Method not allowed: %s %s (allows %s, API %s) ua=%s fwd=%s referer=%s",
            request.method,
            request.url.path,
            allowed or "-",
            API_VERSION,
            request.headers.get("user-agent", "-"),
            request.headers.get("x-forwarded-for", "-"),
            request.headers.get("referer", "-"),
        )
        detail = (
            f"A {request.method} request reached {request.url.path}; this method is not offered on this route, "
            f"which only accepts {allowed_text}. The page always sends it as {allowed_text}, so a {request.method} "
            f"here means a proxy, security filter or browser extension rewrote the request. Try another browser "
            f"or network; if it repeats, report it with the time and API version {API_VERSION}."
        )
    elif error.status_code == 401 and str(detail).strip().lower() == "unauthorized":
        detail = "Authentication is required for this action. Sign in again to continue."
    return JSONResponse(status_code=error.status_code, content={"detail": detail}, headers=error.headers)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, error: RequestValidationError) -> JSONResponse:
    """Describe a rejected field without echoing the value that was sent.

    FastAPI's default body includes the rejected ``input`` — which, for a login or
    password form, is the password itself. The browser only needs the location,
    rule and message, so the raw value is removed here.
    """
    details = []
    for item in error.errors():
        clean = {key: value for key, value in item.items() if key not in {"input", "url"}}
        context = clean.get("ctx")
        if isinstance(context, dict):
            clean["ctx"] = {key: value if isinstance(value, (str, int, float, bool)) else str(value) for key, value in context.items()}
        details.append(clean)
    return JSONResponse(status_code=422, content={"detail": details})


@app.exception_handler(IntegrityError)
async def integrity_error(request: Request, error: IntegrityError) -> JSONResponse:
    """Map a database uniqueness/foreign-key conflict to a generic 409.

    The driver message names columns, values and sometimes the statement, so it is
    never returned to the caller. The database remains the final guard against
    concurrent inserts that both passed an in-application existence check.
    """
    log.warning("Database conflict on %s", getattr(getattr(request, "url", None), "path", "unknown"))
    return JSONResponse(
        status_code=409,
        content={"detail": "This change conflicts with a record that already exists. Refresh the page and try again."},
    )


@app.exception_handler(DataError)
async def data_error(request: Request, error: DataError) -> JSONResponse:
    """Handle a database value/width/range rejection cleanly without crashing ASGI.

    Unlike ``app.exception_handler(Exception)``, which Starlette mounts on
    ``ServerErrorMiddleware`` and re-raises after sending the 500 body, a typed
    subclass handler runs inside ``ExceptionMiddleware`` and completes the HTTP
    response cleanly while still recording the full traceback and reference ID.
    """
    reference = uuid4().hex[:12]
    path = getattr(getattr(request, "url", None), "path", "unknown")
    log.exception("Database data error [%s] on %s %s", reference, request.method, path)
    return JSONResponse(
        status_code=500,
        content={
            "detail": (
                "The server could not store a field value for this request. The failure was recorded with "
                f"reference {reference}. Ensure the database schema is up to date (alembic upgrade head) and retry."
            )
        },
    )


@app.exception_handler(SQLAlchemyError)
async def sqlalchemy_error(request: Request, error: SQLAlchemyError) -> JSONResponse:
    """Handle unexpected database errors inside ExceptionMiddleware without an ASGI crash."""
    reference = uuid4().hex[:12]
    path = getattr(getattr(request, "url", None), "path", "unknown")
    log.exception("Database error [%s] on %s %s", reference, request.method, path)
    return JSONResponse(
        status_code=500,
        content={
            "detail": (
                "The server could not complete this database operation. The failure was recorded with "
                f"reference {reference}. Retry, and contact the administrator if it continues."
            )
        },
    )


@app.exception_handler(Exception)
async def unexpected_error(request: Request, error: Exception) -> JSONResponse:
    """Last-resort handler.

    An unhandled failure is logged in full with a reference code and answered with a
    readable message, instead of the browser's bare "Failed to load resource … 500".
    Starlette still re-raises afterwards so the process log keeps the traceback.
    """
    reference = uuid4().hex[:12]
    log.exception("Unhandled API error [%s] on %s %s", reference, request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={
            "detail": (
                "The server could not complete this request. The failure was recorded with "
                f"reference {reference}. Retry, and contact the administrator if it continues."
            )
        },
    )
