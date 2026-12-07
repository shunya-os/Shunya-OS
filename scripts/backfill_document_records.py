"""
SHUNYA — Document store backfill: legacy documents → document_records.

One-time backfill script to migrate all existing records from the legacy
`documents` table (app.models.Document) to the canonical `document_records`
table (app.document.models.DocumentRecord).

Preserves IDs. The legacy documents table has NO inbound foreign-key
constraints from other tables — only an outbound lead_id FK to leads.
Document sections, extracted fields, and comparisons already reference
document_records by document_id.

Usage:
    SHUNYA_SEED_ALLOWED=true FLASK_ENV=testing DATABASE_URL=sqlite:///tmp/test_backfill.sqlite \\
      .venv/bin/python scripts/backfill_document_records.py [--dry-run]

Safeties:
    - Requires SHUNYA_SEED_ALLOWED=true
    - Requires FLASK_ENV=testing (not production)
    - Resolves actual SQLAlchemy engine URL after app initialisation
    - Verifies database driver, host, and database name against allowlist
    - Refuses production hosts (localhost:5432, production DB names)
    - Refuses ambiguous connection targets
    - Verifies SQLite dialect at runtime
    - Dry-run mode (--dry-run) for inspection before actual migration
    - Does not print credentials in connection reports
"""

import argparse
import logging
import os
import sys
import urllib.parse
from datetime import datetime, timezone

_SAFE_DB_NAMES = frozenset({
    ":memory:",
    "shunya_test_prod06",
    "shunya_test",
    "test",
    "test_db",
})

_SAFE_DB_PATH_PREFIXES = frozenset({
    "/tmp/",
    "tmp/",
    "/home/shunya-deploy/.hermes/cache/scratch/",
    "home/shunya-deploy/.hermes/cache/scratch/",
})

_SAFE_HOSTS = frozenset({"127.0.0.1", "localhost", "", None})

_PROD_HOSTS = frozenset({"production", "prod", "db.shunyaos.com"})
_PROD_DB_NAMES = frozenset({"shunya", "shunya_prod", "production", "prod"})

# Safety: guard before any app import
_SHUNYA_SEED_ALLOWED = os.environ.get("SHUNYA_SEED_ALLOWED", "").lower() in ("true", "1")
_FLASK_ENV = os.environ.get("FLASK_ENV", "production")
_DATABASE_URL = os.environ.get("DATABASE_URL", "")

if not _SHUNYA_SEED_ALLOWED:
    print("REFUSED: SHUNYA_SEED_ALLOWED is not set to true", file=sys.stderr)
    sys.exit(1)

if _FLASK_ENV not in ("testing", "development"):
    print(f"REFUSED: FLASK_ENV={_FLASK_ENV} is not testing or development", file=sys.stderr)
    sys.exit(1)

# Now safe to import app
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app, db
from app.models import Document as LegacyDocument
from app.document.models import DocumentRecord

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("backfill_documents")


def _verify_database_safe(app) -> None:
    """Verify the resolved database connection is a safe test target.

    Resolves the actual SQLAlchemy engine URL after configuration (not
    the raw DATABASE_URL env var, which may be overridden). Checks
    driver, host, database name, and dialect.

    Exits with code 1 if the target is unsafe or ambiguous.
    """
    engine_url = str(db.engine.url)
    parsed = urllib.parse.urlparse(engine_url)

    # Render a safe version of the URL for logging (no credentials)
    safe_url = engine_url
    if parsed.password:
        safe_url = engine_url.replace(parsed.password, "****")

    dialect = db.engine.dialect.name
    host = parsed.hostname
    db_name = parsed.path.lstrip("/") if parsed.path else ""
    if dialect == "sqlite":
        # SQLite path is the database name for safety checking
        # Normalize: strip leading double-slash from sqlite:////path URLs
        raw_path = parsed.path if parsed.path else ":memory:"
        db_name = raw_path.lstrip("/")
        if not db_name:
            db_name = ":memory:"

    logger.info("Resolved database: driver=%s host=%s db=%s", dialect, host or "localhost", db_name)

    # SQLite in-memory is always safe
    if dialect == "sqlite" and (":memory:" in engine_url or not parsed.path):
        logger.info("SQLite in-memory database — safe target")
        return

    # Refuse production hosts (in addition to env checks)
    if host and host.lower() in _PROD_HOSTS:
        logger.error("REFUSED: production host '%s'", host)
        sys.exit(1)

    # Refuse production database names
    if db_name and db_name.lower() in _PROD_DB_NAMES:
        logger.error("REFUSED: production database name '%s'", db_name)
        sys.exit(1)

    # Check against safe allowlist
    if db_name and db_name.lower() not in _SAFE_DB_NAMES:
        # For SQLite, check if the path is under a safe directory
        if dialect == "sqlite":
            path_allowed = any(db_name.startswith(prefix) for prefix in _SAFE_DB_PATH_PREFIXES)
            if not path_allowed:
                logger.error(
                    "REFUSED: SQLite database '%s' is not in the safe allowlist "
                    "and not under a safe path prefix. "
                    "Add it to _SAFE_DB_NAMES or _SAFE_DB_PATH_PREFIXES "
                    "if intentionally safe.",
                    db_name,
                )
                sys.exit(1)
        else:
            logger.error(
                "REFUSED: database '%s' is not in the safe allowlist. "
                "Add it to _SAFE_DB_NAMES in this script if intentionally safe.",
                db_name,
            )
            sys.exit(1)

    # Refuse non-SQLite dialects for backfill (safety: no production PG)
    if dialect != "sqlite":
        logger.error(
            "REFUSED: database dialect is '%s', not sqlite. "
            "Document backfill is only supported on test databases.",
            dialect,
        )
        sys.exit(1)

    logger.info("Database safety check passed")

# Mapping from legacy file_type to MIME type
_FILE_TYPE_TO_MIME = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "image": "application/octet-stream",  # detect from extension later
    "text": "text/plain",
    "csv": "text/csv",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}

_MIME_BY_EXTENSION = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
}


def _resolve_mime_type(legacy: LegacyDocument) -> str:
    """Resolve MIME type from legacy file_type and/or filename extension."""
    mime = _FILE_TYPE_TO_MIME.get(legacy.file_type or "")
    if mime:
        return mime
    # Try extension
    import os.path
    ext = os.path.splitext(legacy.filename or "")[1].lower()
    return _MIME_BY_EXTENSION.get(ext, "application/octet-stream")


def _recover_file_size(file_path: str) -> int:
    """Recover file size from filesystem. Returns 0 if unavailable."""
    try:
        if file_path and os.path.isfile(file_path):
            return os.path.getsize(file_path)
    except (OSError, PermissionError):
        pass
    return 0


def _detect_ocr_state(legacy: LegacyDocument) -> str:
    """Infer OCR state from legacy document content."""
    if legacy.extracted_text and legacy.extracted_text.strip():
        return "no_ocr_required"
    return "ocr_required_but_provider_unavailable"


def backfill(dry_run: bool = False) -> dict:
    """Backfill all legacy Document records into DocumentRecord table.

    Returns summary dict with counts and any errors.
    """
    app = create_app(config_override={
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": _DATABASE_URL,
    })
    with app.app_context():
        # Resolve actual connection and verify safety
        _verify_database_safe(app)
        # Verify dialect is SQLite (safety check)
        dialect = db.engine.dialect.name
        if dialect != "sqlite":
            logger.error("REFUSED: database dialect is '%s', not sqlite", dialect)
            return {"error": f"Unsupported dialect: {dialect}"}

        legacy_count = LegacyDocument.query.count()
        existing_count = DocumentRecord.query.count()

        logger.info("Legacy documents: %d", legacy_count)
        logger.info("Existing document_records: %d", existing_count)

        if existing_count > 0:
            logger.warning("Target table is not empty — will append, not replace")

        errors = []
        migrated = 0
        skipped = 0

        for legacy in LegacyDocument.query.order_by(LegacyDocument.id).all():
            try:
                # Use legacy ID to preserve FK compatibility
                record = DocumentRecord.query.get(legacy.id)
                if record:
                    logger.info("SKIP: DocumentRecord %d already exists (from legacy doc %d)", record.id, legacy.id)
                    skipped += 1
                    continue

                file_size = _recover_file_size(legacy.file_path or "")
                mime_type = _resolve_mime_type(legacy)

                record = DocumentRecord(
                    id=legacy.id,
                    tenant_id=legacy.tenant_id,
                    source_reference_id=legacy.lead_id,
                    original_filename=legacy.filename or "",
                    safe_display_name=legacy.filename or "",
                    mime_type=mime_type,
                    content="",  # legacy had no separate content field
                    extracted_text=legacy.extracted_text or "",
                    content_hash=legacy.content_sha256,
                    structured_data=legacy.structured_data or "",
                    file_size=file_size,
                    page_count=0,
                    sheet_count=0,
                    slide_count=0,
                    classification=legacy.classification or "other",
                    lifecycle="migrated",  # neutral — not "received"
                    ingestion_mechanism="migration",
                    ocr_state=_detect_ocr_state(legacy),
                    parser_mechanism="",
                    parser_version="",
                    storage_reference=legacy.file_path or "",
                    supersedes_id=None,
                    superseded_by_id=None,
                    privacy_decision_id=None,
                    observed_at=None,
                    actor=legacy.uploaded_by or "",
                    created_at=legacy.created_at or datetime.now(timezone.utc),
                    updated_at=legacy.created_at or datetime.now(timezone.utc),
                )

                if dry_run:
                    logger.info("DRY-RUN: would create DocumentRecord id=%d filename=%s",
                                record.id, record.original_filename)
                else:
                    db.session.add(record)
                    db.session.flush()
                migrated += 1

            except Exception as e:
                logger.error("FAILED: legacy doc id=%d: %s", legacy.id, e)
                errors.append({"legacy_id": legacy.id, "error": str(e)})
                db.session.rollback()

        if not dry_run:
            db.session.commit()

        summary = {
            "legacy_total": legacy_count,
            "existing_target": existing_count,
            "migrated": migrated,
            "skipped": skipped,
            "errors": errors,
            "dry_run": dry_run,
        }
        logger.info("Backfill summary: %s", summary)
        return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Backfill legacy documents to document_records")
    parser.add_argument("--dry-run", action="store_true", help="Preview without writing")
    args = parser.parse_args()
    result = backfill(dry_run=args.dry_run)
    if result.get("error"):
        sys.exit(1)
    print(f"Migrated: {result['migrated']}, Skipped: {result['skipped']}, Errors: {len(result['errors'])}")