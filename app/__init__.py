"""
SHUNYA OS — Core App Unit
Flask application factory with production scaffolding.

Unit 1 of 10 — foundation layer.
"""

import os
import uuid
import logging
from datetime import datetime, timezone
from flask import Flask, g, request, jsonify, session, redirect, url_for, current_app, send_from_directory, abort
from flask_sqlalchemy import SQLAlchemy
from dotenv import load_dotenv
from jinja2 import FileSystemLoader, ChoiceLoader

# ── Runtime Data Configuration ──
from app.runtime_config import screenshots_dir, reports_dir, media_uploads_dir, uploads_dir

# ---------------------------------------------------------------------------
# Extensions (initialized without app, bound in create_app)
# ---------------------------------------------------------------------------
db = SQLAlchemy()

# Rate limiter — shared instance for decorator use across blueprints
from flask_limiter import Limiter  # noqa: E402
from flask_limiter.util import get_remote_address  # noqa: E402
limiter = Limiter(key_func=get_remote_address)

# B16: canonical session/authorization gate for app-level routes.
from app.authz.decorators import session_required  # noqa: E402

# FDA12-15: Import blueprints upfront to avoid import shadowing inside create_app
from app.sales_intelligence.routes import sales_bp  # noqa: F401
from app.customer_experience.routes import cust_bp  # noqa: F401
from app.marketing_os.routes import mkt_bp  # noqa: F401
from app.marketing_intelligence.routes import analytics_bp  # noqa: F401
from app.g5.routes import g5_bp  # noqa: F401

# ---------------------------------------------------------------------------
# Logging setup
# ---------------------------------------------------------------------------
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()


def _setup_logging(app: Flask):
    """Configure structured JSON logging for production, plain for dev."""
    is_dev = os.getenv("FLASK_ENV", "production") == "development"

    if not is_dev:
        try:
            from pythonjsonlogger import jsonlogger

            handler = logging.StreamHandler()
            fmt = jsonlogger.JsonFormatter(
                "%(asctime)s %(name)s %(levelname)s %(message)s %(request_id)s"
            )
            handler.setFormatter(fmt)
            app.logger.handlers.clear()
            app.logger.addHandler(handler)
            app.logger.setLevel(LOG_LEVEL)
        except ImportError:
            pass  # fallback to default Flask logger

    # Secrets hygiene (immune system): no credential may reach a log sink.
    # Installed on handlers so every record is scrubbed before formatting,
    # including `extra=` attributes that the JSON formatter would serialise.
    from app.security.redaction import install_log_redaction

    install_log_redaction()

    app.logger.info("Logging initialised", extra={"request_id": "bootstrap"})


# ---------------------------------------------------------------------------
# Middleware
# ---------------------------------------------------------------------------

def _request_id_middleware(app: Flask):
    """Attach a unique request_id to every request for tracing."""

    @app.before_request
    def _attach_request_id():
        rid = request.headers.get("X-Request-Id") or str(uuid.uuid4())
        g.request_id = rid

    @app.after_request
    def _tag_response(response):
        rid = getattr(g, "request_id", "")
        response.headers["X-Request-Id"] = rid
        return response


def _security_headers_middleware(app: Flask):
    """Apply standard security headers to every response."""

    @app.after_request
    def _add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("X-XSS-Protection", "1; mode=block")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(self), camera=()")
        # HSTS — 1 year, include subdomains, preload
        # Required for public launch per G11 readiness assessment.
        response.headers.setdefault(
            "Strict-Transport-Security",
            "max-age=31536000; includeSubDomains; preload"
        )
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline' https://cdn.tailwindcss.com https://cdnjs.cloudflare.com; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdn.tailwindcss.com; "
            "font-src 'self' https://fonts.gstatic.com; "
            "img-src 'self' data:; "
            "connect-src 'self'; "
            "frame-ancestors 'none';"
        )
        return response


def _cors_setup(app: Flask):
    """Enable CORS for API routes (Shunya endpoints).

    Restrict CORS to known origins and never combine wildcard with
    supports_credentials (SEC-00 §5). The SHUNYA frontend is served
    from the same origin as the API, so credentialed CORS is only
    needed for subdomain-based deployments.
    """
    try:
        from flask_cors import CORS

        allowed_origins = os.getenv("CORS_ALLOWED_ORIGINS", "").split(",") if os.getenv("CORS_ALLOWED_ORIGINS") else []
        if allowed_origins:
            CORS(app, resources={r"/api/*": {"origins": allowed_origins}}, supports_credentials=True)
            app.logger.info("CORS enabled for /api/* (restricted origins: %s)", allowed_origins)
        else:
            # Same-origin only: no CORS needed when frontend is served from same host
            app.logger.info("CORS disabled — frontend served from same origin")
    except ImportError:
        app.logger.warning("flask-cors not available — CORS disabled")


def _rate_limiter_setup(app: Flask):
    """Rate-limit webhook and API endpoints."""
    from app import limiter

    store = os.getenv("REDIS_URL") or "memory://"
    # Set app config for flask-limiter
    app.config["RATELIMIT_STORAGE_URL"] = store
    app.config["RATELIMIT_DEFAULT"] = ["200 per day", "50 per hour"]
    app.config["RATELIMIT_ENABLED"] = not os.getenv("DISABLE_RATE_LIMIT", "")
    limiter.init_app(app)

    app.logger.info("Rate limiter initialised (storage: %s)", store)


# ---------------------------------------------------------------------------
# Error handlers
# ---------------------------------------------------------------------------

def _register_error_handlers(app: Flask):
    """Return JSON for API errors, HTML for UI errors."""
    from app.authz.workspace_context import OwnershipContextError

    @app.errorhandler(400)
    def bad_request(e):
        return _error_response(400, "Bad request", str(e))

    @app.errorhandler(403)
    def forbidden(e):
        return _error_response(403, "Forbidden", str(e))

    @app.errorhandler(404)
    def not_found(e):
        return _error_response(404, "Not found", str(e))

    @app.errorhandler(405)
    def method_not_allowed(e):
        return _error_response(405, "Method not allowed", str(e))

    @app.errorhandler(500)
    def server_error(e):
        rid = getattr(g, "request_id", "")
        app.logger.error("Internal server error", extra={
            "request_id": rid,
            "error": str(e),
        })
        # E1: feed the alert engine (best-effort; must never fail the path).
        try:
            from app.alerting.service import get_alert_engine
            get_alert_engine().ingest_failure(
                path=request.path,
                exc_type_name=type(e).__name__,
                request_id=rid,
            )
        except Exception:
            app.logger.exception("alert engine hook failed")
        return _error_response(500, "Internal server error", "Contact support with request ID")

    @app.errorhandler(OwnershipContextError)
    def ownership_denied(e):
        """An unhandled canonical authorization denial is a DENIAL (403), never a
        500. Every canonical read/write gate raises this exception; a caller that
        does not handle it explicitly still must not surface it as a server error,
        which would look like an internal fault instead of a refused request.
        """
        rid = getattr(g, "request_id", "")
        app.logger.info("AUTHZ DENY (canonical ownership): %s", getattr(e, "reason", e),
                        extra={"request_id": rid, "code": getattr(e, "code", "")})
        return _error_response(403, getattr(e, "reason", "Forbidden"),
                               getattr(e, "code", ""))

    def _error_response(code, message, detail=""):
        is_api = request.path.startswith("/api/") or request.path.startswith("/shunya/")
        if is_api or request.accept_mimetypes.best == "application/json":
            return jsonify({
                "error": message,
                "detail": str(detail),
                "request_id": getattr(g, "request_id", ""),
            }), code
        # HTML fallback for browser routes
        return (
            f"<!doctype html><title>{code} {message}</title>"
            f"<h1>{code}</h1><p>{message}</p>",
            code,
        )


# ---------------------------------------------------------------------------
# Health endpoints — /health, /ready, /live
# ---------------------------------------------------------------------------

# Track application startup time
_APP_START_TIME = __import__("time").time()

# Build identifier — deployment/build provenance
_BUILD_ID = os.getenv("BUILD_ID", "")
_GIT_COMMIT = ""
_GIT_COMMIT_SHORT = ""
try:
    _raw = __import__("subprocess").check_output(
        ["git", "rev-parse", "HEAD"],
        cwd=__import__("os").path.dirname(__file__),
        stderr=__import__("subprocess").DEVNULL, timeout=5,
    ).decode("utf-8").strip()
    _GIT_COMMIT = _raw
    _GIT_COMMIT_SHORT = _raw[:7]
except Exception:
    pass

# BUILD_ID fallback: use git commit short hash when env var not set
if not _BUILD_ID:
    _BUILD_ID = _GIT_COMMIT_SHORT or "unknown"


def _resolve_git_commit() -> str:
    """Resolve the current git commit at runtime. Used for /health."""
    try:
        return __import__("subprocess").check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=__import__("os").path.dirname(__file__),
            stderr=__import__("subprocess").DEVNULL, timeout=5,
        ).decode("utf-8").strip()
    except Exception:
        return _GIT_COMMIT or ""


def _health_check(app: Flask) -> dict:
    """Run a full health check against runtime dependencies."""
    from sqlalchemy import text

    checks: dict = {"status": "ok", "version": "1.0.0"}
    checks["git_commit"] = _GIT_COMMIT
    checks["git_commit_short"] = _GIT_COMMIT_SHORT
    checks["build_id"] = _BUILD_ID
    checks["uptime_seconds"] = int(__import__("time").time() - _APP_START_TIME)
    checks["environment"] = os.getenv("SHUNYA_ENVIRONMENT", os.getenv("FLASK_ENV", "production"))
    checks["request_id"] = getattr(g, "request_id", "")

    # Database check
    from app import db as _db
    try:
        _db.session.execute(text("SELECT 1"))
        checks["database"] = "connected"
    except Exception as e:
        checks["database"] = f"error: {e}"
        checks["status"] = "degraded"

    # Frontend release provenance — makes a frontend/backend SHA mismatch
    # observable instead of silent (release integrity, R6B-2.7 Window 6 §3).
    try:
        from app.frontend_release import frontend_provenance
        prov = frontend_provenance()
        checks.update(prov)
        # Fail the health signal if production is meant to serve an immutable
        # release but the artifact cannot be tied to the running SHA. This
        # holds in EVERY mode, tests included: a TESTING skip here would let a
        # real frontend/backend SHA mismatch certify green. Test hermeticity is
        # the suite's job — tests pin their own provenance resolution
        # (tests/conftest.py) instead of the endpoint skipping the check.
        if prov["frontend_dist_mode"] == "immutable_release":
            declared = prov.get("frontend_release_sha")
            if not prov["frontend_release_verified"] or (
                declared and declared != _GIT_COMMIT
            ):
                checks["frontend_release_matches_backend"] = False
                checks["status"] = "degraded"
            else:
                checks["frontend_release_matches_backend"] = True
    except Exception as e:  # never break health on provenance introspection
        checks["frontend_provenance_error"] = str(e)

    # Immutable build identity — the LOADED artifact must correspond to the
    # certified deployment record, not merely to whatever `git rev-parse HEAD`
    # says at worker-import time. A mismatch means this process is running code
    # that no immutable release was published for, so it is reported truthfully
    # (degraded) instead of being smoothed over. A missing record is absent, not
    # a mismatch, and never invented.
    try:
        from app.build_identity import build_identity, identity_mismatch
        identity = build_identity()
        if identity is not None:
            checks["backend_release_sha"] = identity.get("backend_release_sha", "")
            checks["build_identity_deployed_at"] = identity.get("deployed_at", "")
            mismatch = (not app.config.get("TESTING")
                        and identity_mismatch(checks["git_commit"], identity))
            checks["build_identity_matches_running_build"] = not mismatch
            if mismatch:
                checks["status"] = "degraded"
                checks.setdefault(
                    "build_identity_reason",
                    "The loaded build does not match the certified deployment record",
                )
        else:
            checks["build_identity_matches_running_build"] = None
    except Exception as e:  # never break health on identity introspection
        checks["build_identity_error"] = str(e)

    return checks


def _register_health(app: Flask):
    """Register /health, /ready, /live endpoints.

    /health — full runtime check (DB, services, versions)
    /ready  — application readiness (dependencies available)
    /live   — process liveness (simple 200)
    """

    @app.route("/health")
    def health():
        checks = _health_check(app)
        # Add release provenance from governance system
        try:
            from app.release_governance import get_release_provenance
            release_info = get_release_provenance(running_sha=checks["git_commit"])
            checks["release_type"] = release_info.get("release_type", "UNVERIFIED")
            checks["release_authorized_by"] = release_info.get("authorized_by", "")
            checks["release_reason"] = release_info.get("reason", "Normal deployment")
            checks["release_deployed_at"] = release_info.get("deployed_at", "")
            checks["release_rollback_sha"] = release_info.get("rollback_sha", "unknown")
            checks["release_health_verified"] = release_info.get("health_verified", False)
        except Exception:
            checks["release_type"] = "UNVERIFIED"
            checks["release_health_verified"] = False
        status_code = 200 if checks["status"] == "ok" else 503
        return jsonify(checks), status_code

    @app.route("/ready")
    def ready():
        """Readiness probe — verifies the app can serve traffic."""
        result = {"status": "ok", "service": "shunya"}
        try:
            from sqlalchemy import text
            db.session.execute(text("SELECT 1"))
            result["database"] = "ready"
        except Exception as e:
            result["database"] = f"not_ready: {e}"
            result["status"] = "not_ready"
            return jsonify(result), 503

        result["uptime_seconds"] = int(__import__("time").time() - _APP_START_TIME)
        result["environment"] = os.getenv("SHUNYA_ENVIRONMENT", os.getenv("FLASK_ENV", "production"))
        return jsonify(result), 200

    @app.route("/live")
    def live():
        """Liveness probe — lightweight process health check."""
        return jsonify({
            "status": "alive",
            "service": "shunya",
            "uptime_seconds": int(__import__("time").time() - _APP_START_TIME),
        }), 200

    @app.route("/metrics")
    def metrics():
        """Prometheus-format /metrics endpoint exposing app metrics.

        ZG-03: if HEALTH_TOKEN is configured, the caller must pass it as query
        parameter ``?token=...`` or header ``X-Health-Token``. Otherwise the
        endpoint returns 403. When HEALTH_TOKEN is unset the endpoint remains
        public (legacy behaviour; set the token to gate it).
        """
        token_env = os.environ.get("HEALTH_TOKEN", "")
        if token_env:
            req_token = request.args.get("token") or request.headers.get("X-Health-Token", "")
            if req_token != token_env:
                return jsonify({"error": "Forbidden"}), 403
        try:
            from prometheus_client import generate_latest, CollectorRegistry, CONTENT_TYPE_LATEST
            from prometheus_client import Gauge
            import psutil
            import os as _os

            registry = CollectorRegistry()
            py_uptime = Gauge("shunya_uptime_seconds", "Shunya OS uptime", registry=registry)
            py_uptime.set(int(__import__("time").time() - _APP_START_TIME))

            py_db = Gauge("shunya_db_up", "Database connectivity", registry=registry)
            try:
                from sqlalchemy import text
                db.session.execute(text("SELECT 1"))
                py_db.set(1)
            except Exception:
                py_db.set(0)

            py_mem = Gauge("shunya_memory_rss_bytes", "Memory RSS", registry=registry)
            proc = psutil.Process(_os.getpid())
            py_mem.set(proc.memory_info().rss)

            py_cpu = Gauge("shunya_cpu_percent", "CPU usage percent", registry=registry)
            py_cpu.set(proc.cpu_percent(interval=0))

            output = generate_latest(registry)
            return (output, 200, {"Content-Type": CONTENT_TYPE_LATEST})
        except ImportError:
            # Fallback JSON metrics
            import psutil
            import os as _os
            proc = psutil.Process(_os.getpid())
            # G1.28: database health must be observed, never assumed. This used to
            # hardcode ``shunya_db_up: 1``, so a dead database still reported up.
            # A bounded probe decides the value; the check itself is reported so a
            # consumer can distinguish "up" from "could not be established".
            _db_state = "error"
            try:
                from sqlalchemy import text as _sql_text
                with db.engine.connect() as _probe:
                    _probe.execute(_sql_text("SELECT 1"))
                _db_state = "ok"
            except Exception as _exc:  # noqa: BLE001 - health must never raise
                current_app.logger.warning("metrics json fallback: db probe failed: %s", _exc)
            return jsonify({
                "shunya_uptime_seconds": int(__import__("time").time() - _APP_START_TIME),
                "shunya_db_up": 1 if _db_state == "ok" else 0,
                "shunya_db_check": _db_state,
                "shunya_memory_rss_bytes": proc.memory_info().rss,
                "shunya_cpu_percent": proc.cpu_percent(interval=0),
                "shunya_version": "1.0.0",
                "format": "json_fallback",
            })


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------


def _seed_default_workspaces():
    """Seed 3 default workspaces if they don't already exist."""
    from app.objects.legacy_models import Workspace
    defaults = [
        {"id": "spc_business", "name": "Business", "workspace_type": "business", "icon": "🏢", "color": "#6C4AE2", "description": "Business operations workspace"},
        {"id": "spc_personal", "name": "Personal", "workspace_type": "personal", "icon": "👤", "color": "#10B981", "description": "Personal workspace"},
        {"id": "spc_custom", "name": "Custom", "workspace_type": "custom", "icon": "⭐", "color": "#F59E0B", "description": "Custom project workspace"},
    ]
    for ws_data in defaults:
        existing = db.session.query(Workspace).filter_by(id=ws_data["id"]).first()
        if not existing:
            ws = Workspace(
                id=ws_data["id"],
                name=ws_data["name"],
                workspace_type=ws_data["workspace_type"],
                icon=ws_data["icon"],
                color=ws_data["color"],
                description=ws_data["description"],
                created_by="system",
            )
            db.session.add(ws)
    db.session.commit()


_TEST_ENVIRONMENTS = {"test", "testing", "ci", "cert", "certification"}

# Environment-name variables, in the precedence the rest of the application
# already uses (``SHUNYA_ENVIRONMENT`` first — it is what ``/health`` reports and
# what the SECRET_KEY production guard reads — then ``SHUNYA_ENV``, then
# ``FLASK_ENV``). G1.24: the G1.23 predicate read only the last two, so a process
# that declared itself a test run *only* through ``SHUNYA_ENVIRONMENT=testing``
# was exempt from the SECRET_KEY guard but still had the host ``.env`` loaded —
# the two guards disagreed about what a test run is.
_DECLARED_ENV_VARS = ("SHUNYA_ENVIRONMENT", "SHUNYA_ENV", "FLASK_ENV")


def declared_environment_name() -> str:
    """The first declared environment name among the canonical variables."""
    for var in _DECLARED_ENV_VARS:
        value = (os.getenv(var) or "").strip().lower()
        if value:
            return value
    return ""


def declared_test_environment(config_override: dict | None = None) -> bool:
    """True when this process has declared itself a test / CI run.

    G1.23 root-cause fix for the incident where a production ``RESEND_API_KEY``
    reached a test log: ``create_app()`` called ``load_dotenv()`` unconditionally,
    and ``load_dotenv`` FILLS IN missing variables — so a harness that had just
    cleared ``RESEND_API_KEY`` had it silently restored from the host ``.env``,
    along with any other production secret it did not override.

    The declaration can come from three places, in the order a test usually
    provides it: the ``config_override`` passed to the factory (``TESTING``), the
    environment name (``SHUNYA_ENVIRONMENT`` / ``SHUNYA_ENV`` / ``FLASK_ENV``), or
    pytest itself (``PYTEST_CURRENT_TEST``). Nothing here inspects credentials.

    Precedence matters: an explicit environment name wins over pytest, so a
    process that says ``production`` is treated as production even if some
    ancestor exported ``PYTEST_CURRENT_TEST``.
    """
    if config_override and config_override.get("TESTING"):
        return True
    env = declared_environment_name()
    if env:
        return env in _TEST_ENVIRONMENTS
    return bool(os.getenv("PYTEST_CURRENT_TEST"))


def create_app(config_override: dict | None = None):
    """
    Flask application factory.

    Usage:
        app = create_app()
        app.run()

    For testing, pass config_override to override DATABASE_URL etc.
    """
    _is_test = declared_test_environment(config_override)
    if _is_test:
        # G1.23: do NOT load the host .env in a declared test run. Loading it
        # reintroduced production secrets (email provider keys, database URLs)
        # that the test harness had deliberately removed, which is how a live
        # provider key ended up in a test log. Development and production keep
        # the historical behaviour below.
        pass
    else:
        load_dotenv()

    app = Flask(
        __name__,
        template_folder=os.path.join(os.path.dirname(__file__), "..", "templates"),
        static_folder=os.path.join(os.path.dirname(__file__), "..", "static"),
    )

    # ---- ProxyFix (E9): trust nginx X-Forwarded-For so rate-limits
    # key on real client IPs, not 127.0.0.1. One proxy hop (nginx → gunicorn).
    # --------------------------------------------------------------------
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=0)

    # ---- Shunya OS primary template path with fallback to old templates ----
    templates_dir = os.path.join(os.path.dirname(__file__), "..", "templates")
    app.jinja_loader = ChoiceLoader([
        FileSystemLoader(templates_dir),
        FileSystemLoader(templates_dir),
    ])

    # ---- Config -----------------------------------------------------------
    app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "dev-secret-change-in-production")
    app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv(
        "DATABASE_URL", "postgresql://shunya:***@localhost:5432/shunya_db"
    )
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    app.config["JSON_SORT_KEYS"] = False
    app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024  # 16 MB upload limit

    # Session cookie security (production: behind HTTPS nginx proxy)
    app.config["SESSION_COOKIE_SECURE"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_HTTPONLY"] = True

    # Apply test/config overrides
    if config_override:
        app.config.update(config_override)

    # ---- SECRET_KEY production guard (fail-closed) ------------------------
    # Runs AFTER overrides so test harnesses (TESTING=True, or FLASK_ENV /
    # SHUNYA_ENVIRONMENT of testing) are exempt; real production boots
    # (wsgi.py -> create_app() with no overrides) are enforced. A production
    # deployment with a weak/missing SECRET_KEY refuses to start rather than
    # running on a predictable key.
    _env = os.getenv("SHUNYA_ENVIRONMENT", os.getenv("FLASK_ENV", "development")).lower()
    _is_test = bool(app.config.get("TESTING")) or _env in ("test", "testing", "development")
    if (
        not _is_test
        and _env == "production"
        and (
            app.config["SECRET_KEY"] == "dev-secret-change-in-production"
            or len(app.config["SECRET_KEY"]) < 20
        )
    ):
        raise RuntimeError(
            "SECRET_KEY must be set to a strong value (>20 chars) in production. "
            "Set the SECRET_KEY environment variable."
        )
    elif not _is_test and app.config["SECRET_KEY"] == "dev-secret-change-in-production":
        import logging
        logging.getLogger(__name__).warning(
            "SECRET_KEY is using the default dev value. Set SECRET_KEY in .env for production."
        )

    # ---- Test / Certification Isolation Safety Check -------------------------
    # Fail-closed invariant: a test or certification harness must never use the
    # production database. This prevents accidental connection to production
    # PostgreSQL via .env or the default configuration — the exact defect that
    # wrote 344 object_type='test' rows into production org 7 (R6B-2.7 §8).
    # SHUNYA_REQUIRE_ISOLATED_DB=1 lets standalone certification scripts opt
    # into the same guard.
    if app.config.get("TESTING") or os.environ.get("SHUNYA_REQUIRE_ISOLATED_DB") == "1":
        from app.safety.db_guard import assert_isolated_database
        assert_isolated_database(
            app.config.get("SQLALCHEMY_DATABASE_URI", ""),
            context="create_app(TESTING/SHUNYA_REQUIRE_ISOLATED_DB)",
        )

    # ---- Test / Certification Email Isolation Safety Check -------------------
    # G1.24: a declared test run must not boot with a live external email
    # transport. G1.22 INC-5 happened because a test process inherited the
    # production Resend key and sent a real message; the harness fix removes the
    # key, but the factory is the last boundary that can refuse. This refuses to
    # start rather than silently sending. A loopback capture server
    # (127.0.0.1/localhost/::1) is allowed: that is the documented non-production
    # delivery-verification path, and it cannot reach the internet.
    if _is_test:
        from app.communication.email_transport_guard import (
            assert_isolated_email_transport,
        )
        assert_isolated_email_transport()

    # ---- Extensions -------------------------------------------------------
    db.init_app(app)

    # ---- Register models with metadata ------------------------------------
    # Ensure all models are registered with db.Model.metadata before
    # db.create_all() is called, so their tables are created.
    # Import KnowledgeFact from the legacy knowledge_store module.
    from app.shunya.knowledge_store import KnowledgeFact  # noqa: F401
    from app.privacy.models import MemoryEligibilityPolicy  # noqa: F401
    from app.production.identity.workspace_model import Workspace  # noqa: F401
    from app.production.identity_repository import SHUNYAIdentityModel  # noqa: F401
    from app.founder.models import (  # noqa: F401
        FounderSpace, FounderObject, FounderConversation, FounderMessage, BusinessRelationship,
    )
    from app.authz.models import (  # noqa: F401
        Role, OrgMemberRole,
    )
    # Genesis Protection — Audit Log
    from app.genesis_protection import AuditLog  # noqa: F401

    # Enterprise Security — CRUD Audit Log
    from app.security.audit import AuditLog as SecurityAuditLog  # noqa: F401

    # Intake System — PROD-04
    from app.intake.models import IntakeSignal  # noqa: F401

    # Object System — PROD-05
    from app.objects.models import Object  # noqa: F401
    from app.kernel.models import UOPObject  # noqa: F401 — B-P01 Universal Object Protocol

    # Execution Engine — PROD-06
    from app.execution_engine.models import Execution  # noqa: F401

    # Intelligence Layer — PROD-07
    from app.intelligence.models import Pattern  # noqa: F401

    # Signals System — PROD-08
    from app.signals.models import Signal  # noqa: F401

    # GATE 10 — Persistent Operating Intelligence (Attention Items)
    from app.attention.models import AttentionItem  # noqa: F401

    # Notification Preferences — event_type × channel matrix
    from app.notifications.models import NotificationPreference  # noqa: F401

    # Execution Graph — PROD-13
    from app.graph.models import ObjectRelation  # noqa: F401

    # Commitments — PROD-14
    from app.commitments.models import Commitment  # noqa: F401

    # Observations — PROD-15
    from app.observations.models import Observation  # noqa: F401

    # Generic Entity — PROD-41
    from app.core.entity import Entity  # noqa: F401

    # Customer/Lead entities — PROD-21/22
    from app.customers.models import Customer  # noqa: F401

    # Supplier model — GATE 5
    from app.models import Supplier  # noqa: F401

    # Canonical consolidated models (from FOR-1/2)
    from app.models import (  # noqa: F401
        Organization, OrgMember, OrgInvitation, Department,
    )
    # Authorization engine models
    from app.authz.models import (  # noqa: F401
        Role, OrgMemberRole,
    )
    # Finance domain models
    from app.finance.models import (  # noqa: F401
        Account, LedgerEntry, JournalEntry,
        FinInvoice as Invoice, InvoiceItem, FinancePayment as Payment,
        TaxProfile, PurchaseOrder, Budget,
    )
    # Financial governance models
    from app.finance.controls import (  # noqa: F401
        ApprovalRequest, ApprovalAction, Delegation, FinancialPeriod,
    )
    # Financial evidence models
    from app.finance.evidence import (  # noqa: F401
        FinancialEvidence, EvidencePolicy,
    )

    # Phase 0 — Foundation: Workspace + Universal Object
    from app.objects.legacy_models import Workspace, ShunyaObject  # noqa: F401

    # Canonical Workspace Model — personal/business/team/project contexts
    from app.workspace.models import Workspace as CanonicalWorkspace  # noqa: F401
    from app.workspace.models import WorkspaceMembership  # noqa: F401

    # Integration models — ContentGeneration, CachedMedia, etc.
    from app.integration.models import (  # noqa: F401
        ContentGeneration, CachedMedia, CachedEmail,
        Notification, NotificationPreference, IntegrationConfig,
        IntegrationConnection, SocialAccount, ScheduledPost, AdCampaign,
    )

    # Media model — ZGC-PR-10 canonical media asset with runtime state
    from app.media.models import MediaAsset  # noqa: F401

    # ---- Register ALL models before auto-create tables -------------------
    # Models imported later (evidence, memory, communication, document, etc.)
    # are registered here so db.create_all() creates their tables.
    from app.evidence import models_db  # noqa: F401 — EvidenceRecord
    from app.evidence import decision_trace  # noqa: F401 — DecisionTrace
    from app.automation import models  # noqa: F401 — AutomationRule
    from app.alerting.models import AlertEvent  # noqa: F401 — sh_alert_events (must be registered BEFORE create_all)
    from app.onboarding.models import OnboardingSessionState  # noqa: F401 — onboarding_sessions (r6b37)
    from app.intelligence import memory_store  # noqa: F401 — LearningWeight
    from app.execution.models import Outcome  # noqa: F401
    from app.execution.core_models import ExecutionRun, ExecutionStateTransition  # noqa: F401
    from app.execution.task_lifecycle import TaskLifecycle  # noqa: F401
    from app.communication.models import (  # noqa: F401
        ExternalConversation, ExternalMessage,
        ExternalAttachmentReference, MessageProposal,
        ExternalParticipant, CommunicationSource,
        CommunicationCapturePolicy, CommunicationCaptureScope,
        SyncCursor,
    )
    from app.communication.models import Message  # noqa: F401
    from app.communication.inbound import InboundEvent  # noqa: F401
    from app.human_context.models import (  # noqa: F401
        ContextConcept, HumanContextItem, ContextProposal,
    )
    from app.human_context.emotional import EmotionalContextItem  # noqa: F401
    from app.memory.models import (  # noqa: F401
        MemoryRecord, MemoryCandidate, MemoryProvenance,
        MemoryConcept,
    )
    from app.document.models import (  # noqa: F401
        DocumentRecord, DocumentSection, ExtractedField,
        DocumentComparison, ComparisonItem,
    )
    from app.llm.models import ModelRun  # noqa: F401

    # FDA22 — Extended Auth models (ServiceAccount, ApprovalDelegation, TenantPolicy)
    from app.authz.extended_models import (  # noqa: F401
        ServiceAccount, ApprovalDelegation, TenantPolicy,
    )

    # ---- Auto-create tables (safe for first run) --------------------------
    with app.app_context():
        from sqlalchemy.exc import OperationalError, ProgrammingError
        try:
            db.create_all()
            app.logger.info("Database tables created/verified")
        except (OperationalError, ProgrammingError) as e:
            app.logger.warning(f"Tables may already exist or DB not ready: {e}")

        # ---- Seed default workspaces (Phase 0) ----------------------------
        _seed_default_workspaces()

    # ---- Middleware stack --------------------------------------------------
    _setup_logging(app)
    _request_id_middleware(app)
    _security_headers_middleware(app)
    _cors_setup(app)
    _rate_limiter_setup(app)
    _register_error_handlers(app)
    _register_health(app)

# ---- Session Resolution + Unified Auth Middleware -----------------------
    # Bridge between Flask session user_id (TeamMember) and identity_id (OrgMember)
    # Ensures session["identity_id"] and session["current_org_id"] are set
    # whenever session["user_id"] is present.
    @app.before_request
    def _resolve_identity_session():
        user_id = session.get("user_id")
        if not user_id:
            return
        identity_id = session.get("identity_id")
        current_org_id = session.get("current_org_id")
        # Skip if both identity and org are already properly resolved
        if identity_id and current_org_id:
            return
        try:
            from app.auth import TeamMember
            from app.models import OrgMember
            tm = db.session.get(TeamMember, user_id)
            if tm:
                # RESOLUTION ORDER:
                # 1. TeamMember.identity_id is canonical (linked to SHUNYAIdentity)
                # 2. Org membership provides current_org_id
                # 3. Email-based fallback only if no canonical identity exists
                
                # Resolve identity_id — canonical source is TeamMember.identity_id
                if not identity_id:
                    if tm.identity_id:
                        identity_id = tm.identity_id
                        session["identity_id"] = identity_id
                    elif tm.email:
                        # Legacy fallback: try OrgMember first, then email
                        pass  # handled below with OrgMember
                
                # Resolve current_org_id from OrgMember (if not already set)
                if not current_org_id:
                    org_members = OrgMember.query.filter_by(email=tm.email, is_active=True).all()
                    if org_members:
                        org_counts = {}
                        for om in org_members:
                            cnt = OrgMember.query.filter_by(organization_id=om.organization_id, is_active=True).count()
                            org_counts[om.organization_id] = cnt
                        best_org_id = max(org_counts, key=org_counts.get)
                        org_member = next(om for om in org_members if om.organization_id == best_org_id)
                        # Set identity_id from canonical source first, fall back to org_member
                        if not session.get("identity_id"):
                            session["identity_id"] = org_member.identity_id
                        session["current_org_id"] = org_member.organization_id
                        return
                    
                    # No org membership — set sentinel
                    session["current_org_id"] = None
                    
                    # Final fallback for identity_id
                    if not session.get("identity_id"):
                        session["identity_id"] = tm.email or str(user_id)
                    return
            # Last resort fallback: set identity_id from user_id
            session["identity_id"] = identity_id or str(user_id)
            if not session.get("current_org_id"):
                session["current_org_id"] = None
        except Exception:
            import traceback
            app.logger.warning(f"Identity resolution failed: {traceback.format_exc()}")
            # Ensure identity_id is set to something so auth doesn't fail completely
            if user_id and not session.get("identity_id"):
                session["identity_id"] = str(user_id)
                session.setdefault("current_org_id", None)

    # ---- Unified Auth Middleware --------------------------------------------
    # Sets g.identity_id from Flask session cookie or X-Identity-Id header
    # so ALL routes (objects API, founder API, etc.) use the same auth source.
    @app.before_request
    def _unify_auth():
        from flask import g
        g.identity_id = (
            session.get("identity_id")
            or session.get("user_id")
            or request.headers.get("X-Identity-Id")
        )

    # ---- Org Membership Middleware ------------------------------------------
    # Ensures every authenticated user has an active org membership.
    # Permits public routes without checking. Logs denied access.
    @app.before_request
    def _enforce_org_membership():
        PUBLIC_PREFIXES = (
            "/health", "/ready", "/live", "/metrics",
            "/static/", "/screenshots/", "/reports/",
            "/auth/", "/api/v1/auth/", "/api/v1/founder/signin", "/login", "/logout",
            "/forgot-password", "/reset-password",
            "/verify-email", "/request-verification",
            "/change-password",
            "/mfa/",
            "/revoke-sessions", "/devices",
            "/assets/", "/manifest.json", "/icon-", "/favicon", "/sw.js",
            "/telegram/webhook",
            "/debug", "/operator",
        )
        path = request.path
        if any(path.startswith(p) for p in PUBLIC_PREFIXES):
            return
        if path == "/" or path == "/living":
            return

        identity = (
            session.get("identity_id")
            or session.get("user_id")
            or getattr(g, "identity_id", None)
        )
        if not identity:
            return  # Not authenticated — let _check_auth handle 401

        # Ensure org membership is resolved
        org_id = session.get("current_org_id")
        if org_id is not None:
            g.current_org_id = int(org_id) if org_id else None
            return

        # Try to resolve org from OrgMember lookup
        try:
            from app.models import OrgMember
            om = OrgMember.query.filter_by(
                identity_id=str(identity), is_active=True
            ).first()
            if om:
                session["current_org_id"] = om.organization_id
                g.current_org_id = om.organization_id
                return
        except Exception:
            pass

        # Authenticated but no org membership — check personal workspace scope
        from app.authz.workspace_context import resolve_workspace_scope, WorkspaceScope
        from app.authz.personal_scope_registry import supports_personal_scope
        scope = resolve_workspace_scope(str(identity))
        if scope == WorkspaceScope.PERSONAL and supports_personal_scope(path):
            # Personal scope allowed for this route — set canonical context
            session.setdefault("current_org_id", None)
            g.current_org_id = None
            g.current_workspace_scope = WorkspaceScope.PERSONAL
            return

        logger = __import__("logging").getLogger(__name__)
        logger.info("AUTHZ DENY: identity=%s path=%s scope=%s — no valid scope",
                    identity, path, scope.value if scope else "unknown")
        return jsonify({"error": "No organization membership", "detail": "User is not a member of any organization"}), 403

    # ---- Enterprise Security -----------------------------------------------
    # CSRF protection (Flask-WTF) — initialized here so before_request ordering is correct
    from app.security.csrf import init_csrf
    init_csrf(app)

    # ---- Blueprints -------------------------------------------------------
    from app.auth_routes import auth_bp, login_required, inject_auth_globals
    from app.routes import main, api
    from app.production import production_bp
    from app.shunya_public import shunya_bp
    from app.production.auth import (  # noqa: F401 — registers auth routes on auth_bp
        password_reset_routes, email_verification_routes,
        mfa_routes, session_routes,
    )
    from app.production.auth.mfa_models import MFAConfig  # noqa: F401 — MFA persistence

    app.register_blueprint(auth_bp)
    app.register_blueprint(main)
    # Keep API at /shunya/* for backward compat (routes.py defines @api.route('/shunya/...'))
    app.register_blueprint(api)
    # Phase 0 — Foundation: Workspace + Universal Object API (registered before production_bp to avoid route conflicts)
    from app.objects.routes import objects_bp
    app.register_blueprint(objects_bp)
    # B-P01 — Universal Object Protocol HTTP API
    from app.kernel.routes import uop_bp
    app.register_blueprint(uop_bp)
    # Execution Engine — PROD-06
    from app.execution_engine.routes import execution_bp
    app.register_blueprint(execution_bp)
    # Execution Log — PROD-06 companion (ExecutionLog model via app.execution_log.models;
    # blueprint itself defines no routes — registered for completeness/ownership)
    from app.execution_log import execution_log_bp
    app.register_blueprint(execution_log_bp)
    # Entity API — PROD-49
    from app.api.entity_routes import entity_bp
    app.register_blueprint(entity_bp)
    # Email webhook endpoint — Resend delivery events (bounce/complaint/delivery)
    from app.communication.email_webhook import email_webhook_bp
    try:
        app.register_blueprint(email_webhook_bp)
    except ValueError:
        pass  # Already registered (test isolation)
    # Webhook API — PROD-56
    from app.api.webhook_routes import webhook_bp
    app.register_blueprint(webhook_bp)
    # Intelligence Layer — PROD-07
    from app.intelligence.pattern_routes import pattern_bp
    app.register_blueprint(pattern_bp)

    # EP-04 — Universal Communication Runtime
    from app.communication.routes import comm_bp
    app.register_blueprint(comm_bp)
    # GATE 6 — Document Intelligence API (unified document intelligence)
    # Register BEFORE the existing doc_bp so our routes take precedence over
    # generic string-parameterised routes.
    from app.document.routes_api import document_intel_bp
    app.register_blueprint(document_intel_bp)
    # EP-05 — Universal Document Runtime
    from app.document_runtime.routes import doc_bp
    app.register_blueprint(doc_bp)
    # EP-06 — Universal Creative Runtime
    from app.creative_runtime.routes import creative_bp
    app.register_blueprint(creative_bp)

    # DCP-01 — Universal Travel Intelligence
    from app.travel_intelligence.routes import travel_bp
    app.register_blueprint(travel_bp)
    # Phase 0 — Foundation: File Upload API
    from app.objects.upload import upload_bp as objects_upload_bp
    app.register_blueprint(objects_upload_bp)
    # Production API v1 — Milestone X
    app.register_blueprint(production_bp)
    # Workspace Experience Framework — API routes (catalog, contexts, experiences, policies)
    from app.workspace import workspace_bp as workspace_exp_bp
    app.register_blueprint(workspace_exp_bp)

    # SHUNYA Public — Milestone E1
    app.register_blueprint(shunya_bp)

    # SHUNYA Workspace — Phase Z1
    from app.workspace_routes import workspace_bp
    app.register_blueprint(workspace_bp)

    # Founder Experience — Sprint 1
    from app.founder import founder_bp
    app.register_blueprint(founder_bp)

    from app.upload.routes import upload_bp
    app.register_blueprint(upload_bp)

    from app.search.routes import search_bp
    app.register_blueprint(search_bp)

    from app.jobs.routes import jobs_bp
    app.register_blueprint(jobs_bp)

    from app.intention.routes import intention_bp
    app.register_blueprint(intention_bp)

    # GATE 10 — Persistent Operating Intelligence (Attention Items)
    from app.attention.routes import attention_bp
    app.register_blueprint(attention_bp)

    # File Manager API
    from app.objects.file_routes import file_bp
    app.register_blueprint(file_bp)

    # SHUNYA UI — first visible brain
    from app.ui import ui_bp
    app.register_blueprint(ui_bp)

    # ACT-01 — Debug control API
    from app.debug import debug_bp
    app.register_blueprint(debug_bp)

    # PRODUCT-01 — Operator API
    from app.operator import operator_bp
    app.register_blueprint(operator_bp)

    # ACTIVATION-01 — API layer
    from app.activation import activation_bp
    app.register_blueprint(activation_bp)

    # Content Studio 4.0 API
    from app.content_studio.routes import content_bp
    app.register_blueprint(content_bp)

    # Image Provider Abstraction — configurable model routing.
    # provider_bp now lives under /api/v1/content/image/* (B2 — the old
    # /api/v1/content/generate image route was shadowed by content_bp's
    # text /generate because first registration wins). The legacy
    # /api/v1/content/providers listing alias is registered via
    # provider_alias_bp (no /generate route, so no collision).
    from app.content_studio.provider_routes import provider_bp, provider_alias_bp
    app.register_blueprint(provider_bp)
    app.register_blueprint(provider_alias_bp)

    # Document Management API — SPA document serving, ingestion
    from app.documents_api import documents_bp
    app.register_blueprint(documents_bp)

    # Campaign Management API — Workstream F
    from app.campaign.routes import campaign_bp
    app.register_blueprint(campaign_bp)

    # Media Generation API — ZGC-PR-10
    from app.media.routes import media_bp
    app.register_blueprint(media_bp)

    # Alerting API — E1 operational alerting (list / test / simulate)
    from app.alerting.models import AlertEvent  # noqa: F401  (table via create_all + migration r6b29)
    from app.alerting.routes import alert_bp
    app.register_blueprint(alert_bp)

    # Alert engine hooks: failure detection on the global 500 handler and a
    # background recovery-verification loop (see _start_loop_worker).
    from app.alerting.service import get_alert_engine
    app.extensions["alert_engine"] = get_alert_engine()

    # Knowledge API — document knowledge extraction and search
    from app.documents_knowledge.routes import doc_knowledge_bp
    app.register_blueprint(doc_knowledge_bp)

    # Deployment Diagnostics API
    from app.deploy_diagnostics.routes import deploy_bp
    app.register_blueprint(deploy_bp)

    # ACTIVATION-01 — UI at /x/, API at /api/v2/
    _ACTIVATION_FRONTEND = os.path.join(os.path.dirname(__file__), "..", "frontend", "app")

    @app.route("/x/")
    @app.route("/x/<path:subpath>")
    def activation_ui(subpath=""):
        """Serve the ACTIVATION-01 frontend at /x/."""
        return send_from_directory(_ACTIVATION_FRONTEND, "index.html")

    # FOR-1 — First Operational Release
    from app.for1 import for1_bp
    app.register_blueprint(for1_bp)

    # FOR-2 — Business Operational Readiness
    from app.for2 import for2_bp
    app.register_blueprint(for2_bp)

    # LX-02 — Canonical Reality Engine
    from app.reality_engine.routes import reality_bp
    app.register_blueprint(reality_bp)

    # FOR-2C — Relationship Intelligence Operating System
    from app.relationship import relationship_bp
    app.register_blueprint(relationship_bp)

    # FOR-2C.2 — Authorization Engine
    from app.authz import authz_bp
    app.register_blueprint(authz_bp)

    # FOR-2D — Finance Intelligence
    from app.finance import finance_bp
    app.register_blueprint(finance_bp)

    # Universal Business Discovery — Onboarding
    from app.onboarding import onboarding_bp
    app.register_blueprint(onboarding_bp)

    # Workspace Experience Framework — served by app.workspace_routes
    # (app.workspace has been superseded by the SPA workspace blueprint)

    # M6 — Connected Business
    # OAuth — Google & GitHub Sign-In
    from app.auth_oauth import oauth_bp
    app.register_blueprint(oauth_bp)

    from app.integration.routes import integration_bp
    app.register_blueprint(integration_bp)

    # Cloudinary — File uploads auto-optimized through CDN
    from app.cloudinary.routes import cloudinary_bp
    app.register_blueprint(cloudinary_bp)

    # WeasyPrint — Free unlimited PDF generation
    from app.pdf.routes import pdf_bp
    app.register_blueprint(pdf_bp)

    # Razorpay — Payment links (users configure their own keys)
    from app.razorpay.routes import razorpay_bp
    app.register_blueprint(razorpay_bp)

    # Razorpay webhook — real payment capture at POST /api/v1/payments/razorpay/webhook
    from app.razorpay.routes import razorpay_webhook_bp
    app.register_blueprint(razorpay_webhook_bp)

    # Execution Runtime — business execution, outcome ownership, recovery
    from app.execution.models import Outcome  # noqa: F401
    from app.execution.routes import execution_bp as execution_outcomes_bp
    app.register_blueprint(execution_outcomes_bp)

    # Execution Run + Task Lifecycle API — R5 canonical execution spine
    from app.execution.run_routes import runs_bp
    app.register_blueprint(runs_bp)

    # Execution Visibility — unified work/output API
    from app.execution_visibility.routes import execution_visibility_bp
    app.register_blueprint(execution_visibility_bp)

    # Memory & Knowledge API
    from app.memory_api.routes import memory_bp
    app.register_blueprint(memory_bp)

    # M7 — Automation
    from app.automation.routes import automation_bp
    app.register_blueprint(automation_bp)

    # Continuous Intelligence Runtime — Delta Events
    from app.events.routes import events_bp
    app.register_blueprint(events_bp)

    # Intake System — PROD-04
    from app.intake.routes import intake_bp
    app.register_blueprint(intake_bp)

    # CRM Foundation — Lead-to-Customer (FDA11)
    from app.crm.routes import crm_bp
    app.register_blueprint(crm_bp)

    # FDA12-15: Import models so FK references resolve in metadata
    import importlib
    importlib.import_module("app.marketing.models")

    # FDA12 — Sales Intelligence
    app.register_blueprint(sales_bp)

    # FDA13 — Customer Experience
    app.register_blueprint(cust_bp)

    # FDA14 — Marketing OS
    app.register_blueprint(mkt_bp)

    # FDA15 — Marketing Intelligence
    app.register_blueprint(analytics_bp)

    # FDA16-FDA20 — Unified Workspace API
    # Must be imported here (not at module level) to avoid import shadowing
    # inside create_app() — the workspace_objects modules import from app.models
    # which shadows the `app` Flask instance at module level.
    import importlib as _importlib
    _importlib.import_module("app.workspace_objects.service")
    _importlib.import_module("app.workspace_objects.copilot")
    from app.workspace_objects.routes import workspace_api
    app.register_blueprint(workspace_api)

    # G4 — Universal Revenue, Relationship & Commercial Execution
    _importlib.import_module("app.commercial.models")
    from app.commercial.routes import commercial_bp
    app.register_blueprint(commercial_bp)

    # G5 — Universal Marketing, Growth, Attribution & Learning
    _importlib.import_module("app.g5.models")
    from app.g5.routes import g5_bp
    app.register_blueprint(g5_bp)

    # Profile Management — user profiles and preferences
    from app.profile.models import UserProfile  # noqa: F401
    from app.profile import profile_bp
    try:
        app.register_blueprint(profile_bp)
    except ValueError:
        pass  # Already registered (test isolation)

    # FDA21 — Audit & Governance reconstruction API
    _importlib.import_module("app.audit.service")
    from app.audit.routes import audit_bp
    app.register_blueprint(audit_bp)

    # FDA22 — Admin & Permissions API
    _importlib.import_module("app.authz.extended_services")
    from app.authz.admin_routes import admin_bp
    app.register_blueprint(admin_bp)

    # FDA23 — People / Internal Operations API
    from app.people.routes import people_bp
    try:
        app.register_blueprint(people_bp)
    except ValueError:
        pass  # Already registered (test isolation)

    # Team Management API — member listing, invitations, role changes
    from app.team import team_bp
    try:
        app.register_blueprint(team_bp)
    except ValueError:
        pass  # Already registered (test isolation)

    # Taxation rules engine — auto-refreshing govt-sourced tax/business rules
    from app.taxation import taxation_bp
    try:
        app.register_blueprint(taxation_bp)
    except ValueError:
        pass

    # FDA25 — Import / Export / Migration API
    from app.import_export.routes import import_bp
    app.register_blueprint(import_bp)

    # GATE 5 — Supplier REST API
    from app.suppliers.routes import supplier_bp
    app.register_blueprint(supplier_bp)

    # GATE 3/4 — Customer REST API
    from app.customers.routes import customer_bp
    app.register_blueprint(customer_bp)

    # M8 — Executive Intelligence
    from app.intelligence.routes import intelligence_bp
    app.register_blueprint(intelligence_bp)

    # ZGC-PR-17 — Canonical Cross-Boundary Intelligence Security Boundary (FDA9/FDA10)
    # Registers the canonical execution-authority gate: /api/v1/cross-boundary/*
    # Enforces tenant identity → company-first truth → evidence lineage →
    # execution authority → idempotent execution for AI actions.
    from core.intelligence_runtime.cross_boundary_routes import cb_bp
    app.register_blueprint(cb_bp)

    # M9 — Enterprise Ready
    from app.enterprise.routes import enterprise_bp
    app.register_blueprint(enterprise_bp)

# PLP Cycle 2B — Universal Business Model Engine
    from app.ubme import ubme_bp
    app.register_blueprint(ubme_bp)

    # G1 — Knowledge API (frontend knowledge-browser-panel.tsx backend)
    from app.knowledge.api import knowledge_bp
    app.register_blueprint(knowledge_bp)

    # G1 — Universal Search (canonical internal search across all objects)
    from app.search.universal_search import search_bp as universal_search_bp
    app.register_blueprint(universal_search_bp)

    # G1 — Calendar API (frontend calendar-panel.tsx backend)
    from app.calendar.api import calendar_bp
    app.register_blueprint(calendar_bp)

    # PLP Cycle 2C — Universal Intelligence Runtime
    # (integrated into app/intelligence/routes.py at /api/v1/intelligence)
    # Legacy app/intelligence_routes.py removed — single canonical path.

    # AI Chat — Provider Registry (Groq → fallback chain)
    from app.ai.routes import ai_bp
    app.register_blueprint(ai_bp)

    # AI Command Approval Routes (Stage 5)
    from app.ai.approval_routes import ai_approval_bp
    app.register_blueprint(ai_approval_bp)

    # Universal capability registry (ZG-03 B2 add-on) — provider-neutral
    # capability status, execution and diagnostics for text/image/speech/
    # video/embeddings/research.
    from app.ai.capability_routes import capability_bp
    app.register_blueprint(capability_bp)

    # GATE 12 — AI Action Tool Registry: wire real business action handlers
    # into the Intelligence Runtime's ToolExecutionLayer at startup.
    # Each handler: validates input → calls service → persists outcome → emits event.
    from app.ai.tool_registry import register_tool_handlers
    register_tool_handlers()
    app.logger.info("GATE 12: AI tool handlers registered")

    # G3 Phase 1.3 — Initialize InferenceOrchestrator at startup
    # Populates the canonical provider chain from env vars so it's warm on first
    # chat request. The orchestrator handles all provider fallback internally.
    try:
        from core.inference_orchestrator import get_orchestrator
        get_orchestrator()
        app.logger.info("G3 Phase 1.3: InferenceOrchestrator initialized")
    except Exception:
        app.logger.warning("G3 Phase 1.3: InferenceOrchestrator init deferred")

    # G3 Phase 1.5 + 1.6 — Wire durable memory and conversation bridges
    # Both use the same IntelligenceRuntime singleton.
    runtime = None
    try:
        from core.intelligence_runtime import get_runtime
        runtime = get_runtime()
        app.logger.info("G3 Phase 1.5: Durable memory bridge wired")
    except Exception:
        app.logger.warning("G3 Phase 1.5: Durable memory bridge skipped (will use in-memory)")

    if runtime:
        try:
            from core.intelligence_runtime.conversation_bridge import (
                save_message, load_history,
            )
            runtime.conversation.set_persistence_provider(
                save_fn=save_message,
                load_fn=load_history,
            )
            app.logger.info("G3 Phase 1.6: Conversation persistence bridge wired")
        except Exception:
            app.logger.warning("G3 Phase 1.6: Conversation persistence skipped (will use in-memory)")

    # G3 Phase 3 — Wire knowledge graph providers to RetrievalLayer
    if runtime and not app.config.get('TESTING', False):
        try:
            from core.intelligence_runtime.provider_wiring import wire_all_providers
            wire_all_providers(runtime)
            app.logger.info("G3 Phase 3: Knowledge graph providers wired")
        except Exception:
            app.logger.warning("G3 Phase 3: Knowledge graph wiring skipped")

    # G3 Phase 4 — Start proactive intelligence engine
    if not app.config.get('TESTING', False):
        try:
            from core.intelligence_runtime.proactive import start_proactive_engine
            start_proactive_engine()
            app.logger.info("G3 Phase 4: Proactive intelligence engine started")
        except Exception:
            app.logger.warning("G3 Phase 4: Proactive intelligence start skipped")

    # G3 Phase 5 — Start background learning loop
    if not app.config.get('TESTING', False):
        try:
            from core.intelligence_runtime.learning import start_learning_loop
            start_learning_loop()
            app.logger.info("G3 Phase 5: Background learning loop started")
        except Exception:
            app.logger.warning("G3 Phase 5: Learning loop start skipped")

    # G3 Phase 5.4 — Register feedback blueprint
    try:
        from app.feedback.routes import feedback_bp
        app.register_blueprint(feedback_bp)
        app.logger.info("G3 Phase 5.4: Feedback API registered")
    except Exception:
        app.logger.warning("G3 Phase 5.4: Feedback API registration skipped")

    # ACTIVATION-07 — Human Command Layer (proposal decisions)
    from app.communication.proposal_routes import proposals_bp
    app.register_blueprint(proposals_bp)

    # ACTIVATION-14D: Integration framework
    from app.integration.routes_api import integration_bp as integrations_v2_bp
    app.register_blueprint(integrations_v2_bp)

    # PHASE 2C.1: Awareness + Evidence + Decisions surface
    from app.intelligence.awareness_api import awareness_bp
    app.register_blueprint(awareness_bp)

    # PHASE 3: System health endpoint
    from app.core.health import health_bp
    app.register_blueprint(health_bp)

    # M10 — PWA Push Notifications (CG-10 / D-10)
    from app.notifications.routes import notifications_bp
    app.register_blueprint(notifications_bp)

    # FDA26: Developer & Integration Platform
    from app.platform import platform_bp
    app.register_blueprint(platform_bp)

    # Notification Preferences API — event_type × channel toggle matrix
    try:
        from app.notifications.preferences_routes import preferences_bp
        app.register_blueprint(preferences_bp)
        app.logger.info("Notification preferences API registered")
    except Exception:
        app.logger.warning("Notification preferences API registration skipped")

    # Data Export API — asynchronous export jobs
    try:
        from app.export.routes import export_bp
        app.register_blueprint(export_bp)
        app.logger.info("Export API registered")
    except Exception:
        app.logger.warning("Export API registration skipped")

    # Session Management API — list/terminate sessions
    try:
        from app.sessions.routes import sessions_bp
        app.register_blueprint(sessions_bp)
        app.logger.info("Session management API registered")
    except Exception:
        app.logger.warning("Session management API registration skipped")

    # System Analytics Dashboard
    from app.analytics.routes import analytics_bp as system_analytics_bp
    app.register_blueprint(system_analytics_bp)

    # FDA26 — API versioning headers on every response
    from app.platform.versioning import apply_version_headers
    app.after_request(apply_version_headers)

    # PHASE 3: Register evidence model so create_all creates its table
    try:
        from app.evidence import models_db  # noqa: F401 — registers Evidence model
        from app.evidence import decision_trace  # noqa: F401 — registers DecisionTrace model
        from app.automation import models  # noqa: F401 — registers AutomationRule model
        from app.intelligence import memory_store  # noqa: F401 — registers LearningWeight model
        from app.notifications.models import PushSubscription  # noqa: F401 — registers push subscription model
    except Exception:
        pass

    # G3 Phase 7.5 — Register diagnostics and observability blueprints
    try:
        from core.intelligence_runtime.diagnostics import diagnostics_bp
        app.register_blueprint(diagnostics_bp)
        app.logger.info("G3 Phase 7.5: Diagnostics blueprint registered")
    except Exception:
        app.logger.warning("G3 Phase 7.5: Diagnostics blueprint registration skipped")

    try:
        from app.observability.routes import observability_bp
        app.register_blueprint(observability_bp)
        app.logger.info("G3 Phase 7.5: Observability blueprint registered")
    except Exception:
        app.logger.warning("G3 Phase 7.5: Observability blueprint registration skipped")

    # G3 Phase 7.2 — Register AIExecutionRecord model
    try:
        from app.observability.models import AIExecutionRecord  # noqa: F401
        app.logger.info("G3 Phase 7.2: AIExecutionRecord model registered")
    except Exception:
        app.logger.warning("G3 Phase 7.2: AIExecutionRecord model registration skipped")

    # Auto-connect configured integrations on boot
    try:
        from app.integration.providers.email_integration import EmailIntegration  # noqa: F401 — registers itself
        from app.integration.registry import registry
        app.logger.info("Registered %d integrations", len(registry.list()))
        registry.connect_all()
    except Exception as exc:
        app.logger.warning("Integration init: %s", exc)

    # GATE 10 — Startup attention collection (non-blocking)
    try:
        with app.app_context():
            from app.attention.service import detect_attention_from_signals
            from core.attention.subscriber import start_attention_subscriber
            # No identity/org at startup — signal detection runs per-request
            # This registers the attention table for all subsequent operations.
            # The EventBus subscriber makes attention push-based: qualifying
            # business events create attention items without any UI access.
            start_attention_subscriber()
            app.logger.info("GATE 10: Attention system initialised")
    except Exception as exc:
        app.logger.warning("Attention init: %s", exc)

    # ---- Serve screenshots from RUNTIME_DATA_ROOT ----
    @app.route("/screenshots/<path:filename>")
    @session_required
    def serve_screenshot(filename):
        return send_from_directory(
            screenshots_dir(),
            filename
        )

    # ---- Serve generated reports as PDFs from RUNTIME_DATA_ROOT ----
    # B16: generated artifacts are only served to authenticated sessions.
    # Invoice/report delivery to external recipients (D17) uses an explicit
    # authorized delivery path, not an unauthenticated file URL.
    @app.route("/reports/<path:filename>")
    @session_required
    def serve_report(filename):
        return send_from_directory(
            reports_dir(),
            filename
        )

    # ---- Serve uploaded user files (avatars, etc.) ----
    # B16: uploaded files are user data — authenticated sessions only.
    @app.route("/uploads/<path:filename>")
    @session_required
    def serve_upload(filename):
        return send_from_directory(
            uploads_dir(),
            filename
        )

    # ---- Serve production frontend build ----
    # Release integrity: production serves an IMMUTABLE release directory
    # (SHUNYA_FRONTEND_DIST → <releases>/current, swapped atomically by the
    # deploy). Only development falls back to the in-checkout build dir, so a
    # local `npm run build` can never alter what production serves.
    from app.frontend_release import resolve_frontend_dist
    frontend_dist = resolve_frontend_dist()

    @app.route("/assets/<path:filename>")
    def serve_frontend_asset(filename):
        """Serve built frontend assets (JS, CSS, images from the Vite build)."""
        full = os.path.join(frontend_dist, "assets", filename)
        if os.path.isfile(full):
            return send_from_directory(os.path.join(frontend_dist, "assets"), filename)
        abort(404)

    @app.route("/manifest.json")
    def serve_manifest():
        """Serve PWA manifest.json publicly."""
        return send_from_directory(frontend_dist, "manifest.json")

    @app.route("/sw.js")
    def serve_sw():
        """Serve service worker publicly."""
        return send_from_directory(frontend_dist, "sw.js")

    # ---- Serve top-level PWA assets from frontend/dist ----
    for _icon_name in ["icon-192.png", "icon-512.png", "favicon.ico"]:
        app.add_url_rule(
            f"/{_icon_name}",
            endpoint=f"serve_{_icon_name.replace('.','_').replace('-','_')}",
            view_func=lambda fn=_icon_name: send_from_directory(frontend_dist, fn),
        )

    # ---- Explainable Intelligence Runtime (Phase Z3) ----
    from app.intelligence.runtime import load_scenario_data, register_explainability_middleware
    with app.app_context():
        load_scenario_data()
    register_explainability_middleware(app)

    # ---- Decision Runtime (Phase Z4) ----
    from app.decision_runtime.runtime import load_demo_decisions, register_decision_middleware
    with app.app_context():
        load_demo_decisions()
    register_decision_middleware(app)

    # ---- Organizational Cortex (Phase Z5) ----
    from app.cortex.runtime import load_cortex_data, register_cortex_middleware
    with app.app_context():
        load_cortex_data()
    register_cortex_middleware(app)

    # ---- Temporal Intelligence (Phase Z6) ----
    from app.temporal.runtime import load_temporal_data, register_temporal_middleware
    with app.app_context():
        load_temporal_data()
    register_temporal_middleware(app)

    # ---- Autonomous Organization Runtime (Phase Z7) ----
    from app.organization.runtime import load_organization_data, register_organization_middleware
    with app.app_context():
        load_organization_data()
    register_organization_middleware(app)

    # ---- Universal Planning Runtime (Phase Z8) ----
    from app.planning.runtime import load_planning_data, register_planning_middleware
    with app.app_context():
        load_planning_data()
    register_planning_middleware(app)

    # ---- Orchestration Runtime (Phase Z9) ----
    from app.orchestration.runtime import load_orchestration_data, register_orchestration_middleware
    with app.app_context():
        load_orchestration_data()
    register_orchestration_middleware(app)

    # ---- Universal SHUNYA Space (Phase A1) ----
    from app.space.runtime import load_space_data, register_space_middleware
    with app.app_context():
        load_space_data()
    register_space_middleware(app)

    # ---- Genesis Protection — Auditing & Safeguards (Preparation) ----
    from app.genesis_routes import genesis_bp
    app.register_blueprint(genesis_bp)

    # ---- Commitments — PROD-14 ----
    from app.commitments.routes import commitments_bp
    app.register_blueprint(commitments_bp)

    # ---- Observations — PROD-15 ----
    from app.observations.routes import observations_bp
    app.register_blueprint(observations_bp)

    # ---- Leads — PROD-24 ----
    from app.leads.routes import leads_bp
    app.register_blueprint(leads_bp)

    # ---- Import API ---------------------------------------------------------
    from app.import_api.routes import import_bp
    app.register_blueprint(import_bp)

    # ---- GATE 12 — Emotional/Human Context Intelligence --------------------
    from app.human_context.routes import emotional_bp
    app.register_blueprint(emotional_bp)

    # ---- 404 catch-all: redirect admin routes to settings ----
    @app.route("/admin/")
    @app.route("/admin/<path:subpath>")
    def admin_catchall(subpath=""):
        return redirect(url_for("main.settings"))
    
    @app.route("/ai-settings")
    def ai_settings_redirect():
        return redirect(url_for("main.settings"))

    @app.route("/relationships")
    def relationships_redirect():
        return redirect(url_for("main.index"))

    @app.route("/financial")
    @app.route("/finance")
    def finance_redirect():
        return redirect(url_for("main.index"))

    @app.errorhandler(404)
    def custom_404(e):
        # API paths return JSON; browser paths get styled HTML
        if request.path.startswith("/api/") or request.path.startswith("/shunya/"):
            from flask import jsonify
            return jsonify({
                "error": "Not found",
                "detail": str(e),
                "request_id": getattr(g, "request_id", ""),
            }), 404
        from flask import render_template_string
        html = '''<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>404 | Shunya OS</title>
<style>
*{margin:0;padding:0;box-sizing:border-box}
body{background:#0f172a;color:#fff;font-family:Inter,system-ui,sans-serif;min-height:100vh;display:flex;align-items:center;justify-content:center;padding:1rem}
.container{text-align:center}
.icon{font-size:4rem;display:block;margin-bottom:1rem}
h1{font-size:1.5rem;font-weight:700;margin-bottom:.5rem}
p{color:#94a3b8;font-size:.875rem;margin-bottom:1.5rem}
a{display:inline-flex;align-items:center;gap:.5rem;padding:.625rem 1.25rem;background:#4f46e5;color:#fff;font-size:.875rem;font-weight:500;border-radius:.5rem;text-decoration:none;transition:background .2s}
a:hover{background:#4338ca}
</style>
</head>
<body>
<div class="container">
<span class="icon">🧭</span>
<h1>Page not found</h1>
<p>The page you are looking for does not exist or has been moved.</p>
<a href="/">Back to Dashboard</a>
</div>
</body>
</html>'''
        return html, 404

    # ---- Auth Middleware (B16: canonical deny-by-default gate) --------------
    @app.before_request
    def _check_auth():
        """Canonical authentication gate (B16).

        Identity is resolved ONLY from the verified Flask session cookie.
        Client-supplied signals - ``X-Identity-Id``, ``tenant_id``, query or
        body fields - are NEVER treated as proof of identity or membership and
        can never set or bridge a session. Authorization (roles, tenancy,
        membership) is enforced by the route-level authz decorators.

        Every request that is not an explicit public route (see
        ``app/security/public_routes.py``) and not a serve-only asset requires
        a session: /api* 401s, HTML pages redirect to login (E17 branded pages
        for the error cases).
        """
        from app.security.public_routes import is_public, is_serve_only

        path = request.path
        method = request.method

        # 1) Serve-only surfaces (static assets, SPA shell files, icons).
        if is_serve_only(path):
            return None

        # 2) Explicit public allowlist (exact method + path, documented reasons).
        if is_public(method, path):
            return None

        # 3) Resolve identity from the verified session ONLY.
        identity_id = session.get("identity_id")
        user_id = session.get("user_id")
        if identity_id or user_id:
            g.identity_id = identity_id or user_id
            g.user_id = user_id

            # Active-account check for legacy integer TeamMember ids.
            from app.auth import TeamMember
            user = None
            if isinstance(user_id, int) or (isinstance(user_id, str) and user_id.isdigit()):
                user = db.session.get(TeamMember, int(user_id))
                if user is not None and not user.is_active:
                    session.clear()
                    if path.startswith("/api/") or path.startswith("/shunya/"):
                        return jsonify({"error": "Authentication required"}), 401
                    return redirect(url_for("auth.login_page"))
            g.user = user

            # Resolve workspace context for authenticated requests.
            try:
                from app.workspace.models import resolve_context, Workspace
                ctx = resolve_context()
                g.workspace_context = ctx
                if ctx.current_workspace:
                    g.workspace_type = ctx.workspace_type.value
                    g.workspace_id = ctx.current_workspace.workspace_id
                    g.capabilities = ctx.capabilities
            except Exception:
                g.workspace_context = None
                g.workspace_type = None
                g.workspace_id = None
                g.capabilities = None
            return None

        # 4) Deny by default.
        if path.startswith("/api/") or path.startswith("/shunya/"):
            return jsonify({"error": "Authentication required"}), 401
        return redirect(url_for("auth.login_page", next=path))

    @app.context_processor
    def inject_globals():
        user = getattr(g, "user", None)
        # Load ontology for navigation
        from app.ontology import registry
        from app.tenant import Tenant
        from app.communication.models import (  # noqa: F401
            CommunicationSource, CommunicationCapturePolicy, CommunicationCaptureScope,
            ExternalConversation, ExternalMessage, ExternalParticipant,
            ExternalAttachmentReference, SyncCursor,
        )
        from app.communication.models import Message  # noqa: F401
        from app.communication.inbound import InboundEvent  # noqa: F401
        from app.privacy.models import (
            PrivacyPolicy, SensitivityPolicy, RetentionPolicy, MemoryEligibilityPolicy,
            SensitivityAssessment, PrivacyDecision, Restriction, ForgetRequest, PrivacyReviewItem,
        )
        from app.human_context.models import (
            HumanContextItem, ContextProposal, ContextConcept,
        )
        from app.memory.models import (
            MemoryRecord, MemoryCandidate, MemoryConcept as MemConcept,
            MemoryProvenance,
        )
        from app.evidence.models import (
            SourceReference, EvidenceLink, AssertionRecord, SourceAssessment,
        )
        from app.document.models import (
            DocumentRecord, DocumentSection, ExtractedField, DocumentComparison, ComparisonItem,
        )
        from app.llm.models import ModelRun
        ont = registry.get("travel")
        nav_modules = [m for m in ont.modules if m.enabled] if ont else []

        # Notification context
        from app.notifications import NotificationManager
        nm = NotificationManager()
        user_id = user.id if user else None
        unread_count = 0
        recent_notifications = []
        try:
            unread_count = nm.get_unread_count(user_id=user_id)
            recent_notifications = nm.get_recent_unread(user_id=user_id, limit=10)
        except Exception:
            pass
        # Celebration context (ZG-03: tenant-scoped, or zero — never a global
        # cross-tenant count)
        celebration_count = 0
        try:
            from flask import session as _session
            from app.authz.workspace_context import resolve_tenant_scope
            from app.celebrations import CelebrationEngine
            _org_id, _accepted = resolve_tenant_scope(
                _session.get("identity_id", ""), _session.get("current_org_id"))
            if _org_id:
                ce = CelebrationEngine()
                celebration_count = ce.get_celebration_count_since(
                    tenant_scope=_accepted)
        except Exception:
            pass
        return {
            "brand": "SHUNYA OS",
            "assistant_identity": "AI@shunyaos.com",
            "year": datetime.now(timezone.utc).year,
            "current_user": user,
            "is_admin": user and user.role == "admin",
            "is_manager": user and user.role == "manager",
            "current_tenant": None,
            "nav_modules": nav_modules,
            "companion_greeting": "Hey! Ready to make today productive? 🚀",
            "current_lang": "en",
            "ui_labels": {},
            "companion_suggestions": [
                {"icon": "📋", "text": "Review pending leads", "action": "/leads"},
                {"icon": "💰", "text": "Check payments", "action": "/payments"},
                {"icon": "📊", "text": "View reports", "action": "/reports"},
            ],
            # Notification context
            "unread_count": unread_count,
            "recent_notifications": recent_notifications,
            # Celebration context
            "celebration_count": celebration_count,
            "datetime": datetime,
        }

    # ---- Auto-create tables (safe for first run) --------------------------
        with app.app_context():
            from sqlalchemy.exc import OperationalError, ProgrammingError
            from app.tenant import Tenant

            # Skip create_all for :memory: test databases — test fixtures handle it
            if "sqlite:///:memory:" in str(app.config.get("SQLALCHEMY_DATABASE_URI", "")):
                pass
            else:
                try:
                    db.create_all()
                    app.logger.info("Database tables verified")
                except (OperationalError, ProgrammingError) as e:
                    app.logger.warning(f"Tables may already exist or DB not ready: {e}")

    from app.security.redaction import safe_database_descriptor

    app.logger.info(
        "SHUNYA OS initialised",
        extra={
            "request_id": "bootstrap",
            "db": safe_database_descriptor(app.config.get("SQLALCHEMY_DATABASE_URI")),
        },
    )

    # Load persisted identities into the identity engine
    try:
        from core.os import get_os as get_shunya_os
        shunya_os = get_shunya_os()
        with app.app_context():
            from app.production.identity_repository import IdentityRepository
            repo = IdentityRepository()
            shunya_os.bootstrap()
            if hasattr(shunya_os, '_identity_runtime') and hasattr(shunya_os._identity_runtime, 'load_persisted'):
                shunya_os._identity_runtime._repository = repo
                shunya_os._identity_runtime.load_persisted()
                cnt = len(shunya_os._identity_runtime._engine._identities) if hasattr(shunya_os._identity_runtime._engine, '_identities') else 0
                app.logger.info("Loaded %d persisted identities", cnt)
    except Exception as exc:
        app.logger.warning("Could not load persisted identities: %s", exc)

    # ---- ACTIVATION-R3: Loop automation ----
    import threading

    def _start_loop_worker():
        """Run the execution loop in background thread."""
        from app.runtime.loop import run_loop

        app.logger.info("Loop automation worker started")
        with app.app_context():
            run_loop(interval=3)

    if os.environ.get("ENABLE_LOOP_AUTOMATION", "").lower() in ("true", "1", "yes"):
        thread = threading.Thread(target=_start_loop_worker, daemon=True, name="shunya-loop")
        thread.start()
        app.logger.info("Loop automation enabled (background thread)")

    # ---- E1: Alert recovery-verification loop ------------------------------
    # Runs unconditionally in real boots (unlike loop automation): the alert
    # engine must verify recovery and deliver resolution messages even when
    # the execution loop is disabled. Skipped under TESTING to keep the
    # in-memory SQLite test DB single-threaded.
    if not app.config.get("TESTING"):
        import threading as _alert_threading

        def _start_alert_worker():
            from app.alerting.service import get_alert_engine
            stop_event = _alert_threading.Event()
            app.extensions["alert_stop_event"] = stop_event
            with app.app_context():
                get_alert_engine().run_loop(stop_event)

        _alert_thread = _alert_threading.Thread(
            target=_start_alert_worker, daemon=True, name="shunya-alerts")
        _alert_thread.start()
        app.logger.info("Alert recovery worker started (name=shunya-alerts)")

    @app.cli.command("run-loop")
    def run_loop_command():
        """Run the execution loop continuously in the foreground."""
        import time
        from app.runtime.loop import run_cycle
        from app.execution_engine.engine import open_execution_gate, close_execution_gate

        app.logger.info("Run-loop command started. Press Ctrl+C to stop.")
        print("[WORKER] SHUNYA loop worker starting. Cycles every 3s. Ctrl+C to stop.")
        cycle_count = 0
        try:
            with app.app_context():
                while True:
                    cycle_count += 1
                    open_execution_gate()
                    try:
                        summary = run_cycle()
                    finally:
                        close_execution_gate()
                    actions = summary.get("actions_taken", 0)
                    errors = len(summary.get("errors", []))
                    if actions > 0 or errors > 0:
                        print(f"[WORKER] Cycle {cycle_count}: {actions} actions, {errors} errors")
                    time.sleep(3)
        except KeyboardInterrupt:
            print(f"[WORKER] Stopped after {cycle_count} cycles")

    return app