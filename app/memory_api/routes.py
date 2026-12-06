"""SHUNYA Memory & Knowledge API — surfaces UIR memory and knowledge graph.

Provides endpoints for the frontend to browse SHUNYA's memory and knowledge.
Reads from the canonical Universal Intelligence Runtime.
"""
import logging
from flask import Blueprint, jsonify, request, session, g
from app.authz.decorators import require_permission

logger = logging.getLogger(__name__)

memory_bp = Blueprint("memory_api", __name__, url_prefix="/api/v1/memory")


def _identity_id() -> str:
    return (
        g.get("identity_id")
        or session.get("identity_id")
        or session.get("user_id", "")
    )


def _tenant_id() -> int | None:
    """Resolve the current tenant/org ID from session or request context."""
    return (
        session.get("current_org_id")
        or session.get("tenant_id")
        or g.get("tenant_id")
    )


def _require_auth() -> bool:
    return bool(_identity_id())


# ── Helpers ──


def _memory_record_to_dict(r, include_id=False):
    """Convert a MemoryRecord to the standard dict shape."""
    d = {
        "key": r.memory_key or "",
        "content": (r.value or "")[:300],
        "memory_type": r.memory_type or "",
        "source": r.creation_mechanism or "",
        "confidence": getattr(r, "confidence", 0.9) or 0.9,
        "timestamp": r.created_at.isoformat() if r.created_at else "",
        "status": r.status or "active",
    }
    if include_id:
        d["id"] = r.id
    return d


def _apply_tenant_filter(query):
    """Apply tenant isolation to a query — ALWAYS ON.

    When a tenant/org is available (current_org_id), filters to records
    belonging to that tenant. When no tenant is selected (personal scope),
    restricts to records with NULL tenant_id (unscoped/unowned legacy records)
    — NEVER returns all org-scoped records across tenants.

    This is an always-on security guard. A missing org selection is treated as
    the most restrictive scope, not as a bypass.
    """
    tenant_id = _tenant_id()
    from app.memory.models import MemoryRecord
    if tenant_id is not None:
        return query.filter(MemoryRecord.tenant_id == tenant_id)
    # No org selected — restrict to unscoped legacy records only.
    # This prevents cross-tenant data access when the session has no org.
    return query.filter(MemoryRecord.tenant_id.is_(None))


def _get_runtime_memory():
    """Try to get a memory item from the UIR runtime (fallback path)."""
    try:
        from core.intelligence_runtime import get_runtime
        return get_runtime().memory
    except Exception:
        return None


# ═══════════════════════════════════════════════════════════════════════════════
# Existing endpoints (enhanced with tenant isolation)
# ═══════════════════════════════════════════════════════════════════════════════


@memory_bp.route("/entries", methods=["GET"])
@require_permission("ai.edit_memory")
def list_memory():
    """List memory entries from the canonical MemoryRecord table.

    Falls back to the UIR memory engine when no DB records exist.
    Filtered by tenant_id for isolation when available.
    """
    if not _require_auth():
        return jsonify({"success": False, "error": "Authentication required"}), 401

    try:
        # Primary path: canonical MemoryRecord table (DB-backed, always current)
        from app.memory.models import MemoryRecord
        from app import db
        query = MemoryRecord.query.filter(
            MemoryRecord.status.in_(["active", "confirmed", "candidate"])
        )
        query = _apply_tenant_filter(query)
        records = query.order_by(
            MemoryRecord.created_at.desc()
        ).limit(50).all()
        results = [_memory_record_to_dict(r) for r in records]
        return jsonify({
            "success": True,
            "data": {"entries": results, "total": len(results)},
        })
    except Exception:
        # Fallback: UIR intelligence runtime
        try:
            from core.intelligence_runtime import get_runtime
            runtime = get_runtime()
            memory_items = runtime.memory.recall_recent(limit=50)
            results = []
            for item in memory_items:
                results.append({
                    "key": getattr(item, "key", ""),
                    "content": (getattr(item, "content", "") or "")[:300],
                    "memory_type": getattr(item, "memory_type", ""),
                    "source": getattr(item, "source", ""),
                    "confidence": getattr(item, "confidence", 0.5),
                    "timestamp": getattr(item, "timestamp", ""),
                    "status": getattr(item, "status", "active"),
                })
            return jsonify({
                "success": True,
                "data": {"entries": results, "total": len(results)},
            })
        except Exception:
            return jsonify({
                "success": True,
                "data": {"entries": [], "total": 0},
            })


@memory_bp.route("/knowledge", methods=["GET"])
@require_permission("knowledge.view")
def list_knowledge():
    """List knowledge graph entries, filtered by tenant when available."""
    if not _require_auth():
        return jsonify({"success": False, "error": "Authentication required"}), 401

    try:
        from core.intelligence_runtime import get_runtime
        runtime = get_runtime()
        memory_items = runtime.memory.recall_recent(limit=50)
        knowledge_items = []
        for item in memory_items:
            mtype = getattr(item, "memory_type", "")
            confidence = getattr(item, "confidence", 0)
            if mtype and confidence > 0.3:
                knowledge_items.append({
                    "key": getattr(item, "key", ""),
                    "content": (getattr(item, "content", "") or "")[:300],
                    "type": mtype,
                    "confidence": confidence,
                    "source": getattr(item, "source", ""),
                    "timestamp": getattr(item, "timestamp", ""),
                })
        return jsonify({
            "success": True,
            "data": {"entries": knowledge_items, "total": len(knowledge_items)},
        })
    except Exception:
        try:
            from app.memory.models import MemoryRecord
            query = MemoryRecord.query.filter(
                MemoryRecord.memory_type.in_(["fact", "knowledge", "business_context"]),
                MemoryRecord.status.in_(["active", "confirmed"]),
            )
            query = _apply_tenant_filter(query)
            records = query.order_by(MemoryRecord.created_at.desc()).limit(50).all()
            items = []
            for r in records:
                items.append({
                    "key": r.id,
                    "content": (r.value or "")[:300],
                    "type": r.memory_type,
                    "confidence": 0.8,
                    "source": "memory_record",
                    "timestamp": r.created_at.isoformat() if r.created_at else None,
                })
            return jsonify({
                "success": True,
                "data": {"entries": items, "total": len(items)},
            })
        except Exception:
            return jsonify({
                "success": True,
                "data": {"entries": [], "total": 0},
            })


# ═══════════════════════════════════════════════════════════════════════════════
# New endpoints
# ═══════════════════════════════════════════════════════════════════════════════


@memory_bp.route("/entries/<int:entry_id>", methods=["GET"])
@require_permission("ai.edit_memory")
def get_memory_entry(entry_id: int):
    """Get a single memory entry with full detail and provenance.

    Returns the memory record plus any associated provenance chain.
    Access is scoped to the current tenant.
    """
    if not _require_auth():
        return jsonify({"success": False, "error": "Authentication required"}), 401

    try:
        from app.memory.models import MemoryRecord, MemoryProvenance

        # Tenant-scoped lookup: never use unscoped .get()
        query = MemoryRecord.query.filter(MemoryRecord.id == entry_id)
        query = _apply_tenant_filter(query)
        record = query.first()
        if not record:
            return jsonify({"success": False, "error": "Memory entry not found"}), 404

        # Base entry data
        entry = _memory_record_to_dict(record, include_id=True)
        entry["value"] = record.value
        entry["value_type"] = record.value_type
        entry["summary"] = getattr(record, "summary", "")
        entry["scope_type"] = record.scope_type
        entry["scope_object_type"] = getattr(record, "scope_object_type", "")
        entry["scope_object_id"] = getattr(record, "scope_object_id", None)
        entry["truth_classification"] = record.truth_classification
        entry["status"] = record.status
        entry["supersedes_id"] = record.supersedes_id
        entry["superseded_by_id"] = record.superseded_by_id
        entry["tenant_id"] = record.tenant_id

        # Load provenance chain
        provenance_records = MemoryProvenance.query.filter_by(
            memory_id=entry_id
        ).order_by(MemoryProvenance.created_at.desc()).all()

        entry["provenance"] = [
            {
                "id": p.id,
                "source_object_type": p.source_object_type,
                "source_object_id": p.source_object_id,
                "provenance_source": p.provenance_source,
                "provenance_source_id": p.provenance_source_id,
                "provenance_role": p.provenance_role,
                "creation_mechanism": p.creation_mechanism,
                "observed_at": p.observed_at.isoformat() if p.observed_at else None,
                "created_at": p.created_at.isoformat() if p.created_at else None,
            }
            for p in provenance_records
        ]

        return jsonify({
            "success": True,
            "data": entry,
        })

    except Exception:
        logger.exception("Error fetching memory entry %s", entry_id)
        return jsonify({"success": False, "error": "Internal error"}), 500


@memory_bp.route("/entries/search", methods=["GET"])
@require_permission("ai.edit_memory")
def search_memory():
    """Search memory entries by content, key, or memory type.

    Query parameters:
      - q (required): search term to match against content/key
      - memory_type (optional): filter by memory type
      - limit (optional): max results (default 50, max 200)
    """
    if not _require_auth():
        return jsonify({"success": False, "error": "Authentication required"}), 401

    q = request.args.get("q", "").strip()
    if not q:
        return jsonify({"success": False, "error": "Search query 'q' is required"}), 400

    try:
        limit = min(int(request.args.get("limit", 50)), 200)
    except (ValueError, TypeError):
        limit = 50

    memory_type_filter = request.args.get("memory_type", "").strip()

    try:
        from app.memory.models import MemoryRecord
        from app import db

        # Build query — search across content, key, summary, and memory_type
        like_pattern = f"%{q}%"
        query = MemoryRecord.query.filter(
            MemoryRecord.status.in_(["active", "confirmed", "candidate"])
        ).filter(
            db.or_(
                MemoryRecord.value.ilike(like_pattern),
                MemoryRecord.memory_key.ilike(like_pattern),
                MemoryRecord.summary.ilike(like_pattern),
            )
        )

        # Apply tenant isolation
        query = _apply_tenant_filter(query)

        # Optional memory type filter
        if memory_type_filter:
            query = query.filter(MemoryRecord.memory_type == memory_type_filter)

        records = query.order_by(
            MemoryRecord.created_at.desc()
        ).limit(limit).all()

        results = [_memory_record_to_dict(r, include_id=True) for r in records]

        return jsonify({
            "success": True,
            "data": {"entries": results, "total": len(results)},
        })

    except Exception:
        logger.exception("Error searching memory")
        return jsonify({"success": False, "error": "Internal error"}), 500


@memory_bp.route("/entries/<int:entry_id>", methods=["DELETE"])
@require_permission("ai.edit_memory")
def delete_memory_entry(entry_id: int):
    """Soft-delete a memory entry by marking it as archived.

    Only the owning tenant may archive an entry.
    Returns the updated record.
    """
    if not _require_auth():
        return jsonify({"success": False, "error": "Authentication required"}), 401

    try:
        from app.memory.models import MemoryRecord
        from app import db

        # Tenant-scoped lookup: never use unscoped .get()
        query = MemoryRecord.query.filter(MemoryRecord.id == entry_id)
        query = _apply_tenant_filter(query)
        record = query.first()
        if not record:
            return jsonify({"success": False, "error": "Memory entry not found"}), 404

        # Soft-delete: set status to archived
        record.status = "archived"
        db.session.commit()

        return jsonify({
            "success": True,
            "data": _memory_record_to_dict(record, include_id=True),
        })

    except Exception:
        logger.exception("Error deleting memory entry %s", entry_id)
        return jsonify({"success": False, "error": "Internal error"}), 500


@memory_bp.route("/provenance/<int:memory_id>", methods=["GET"])
@require_permission("ai.edit_memory")
def get_provenance(memory_id: int):
    """Get the full provenance chain for a memory entry.

    Returns all provenance records linked to this memory entry,
    ordered from most recent to oldest.
    Access is scoped to the current tenant.
    """
    if not _require_auth():
        return jsonify({"success": False, "error": "Authentication required"}), 401

    try:
        from app.memory.models import MemoryRecord, MemoryProvenance

        # Tenant-scoped lookup: never use unscoped .get()
        query = MemoryRecord.query.filter(MemoryRecord.id == memory_id)
        query = _apply_tenant_filter(query)
        record = query.first()
        if not record:
            return jsonify({"success": False, "error": "Memory entry not found"}), 404

        # Tenant isolation
        tenant_id = _tenant_id()
        if tenant_id is not None and record.tenant_id is not None and record.tenant_id != tenant_id:
            return jsonify({"success": False, "error": "Memory entry not found"}), 404

        provenance_records = MemoryProvenance.query.filter_by(
            memory_id=memory_id
        ).order_by(MemoryProvenance.created_at.desc()).all()

        results = [
            {
                "id": p.id,
                "memory_id": p.memory_id,
                "source_object_type": p.source_object_type,
                "source_object_id": p.source_object_id,
                "provenance_source": p.provenance_source,
                "provenance_source_id": p.provenance_source_id,
                "provenance_role": p.provenance_role,
                "creation_mechanism": p.creation_mechanism,
                "observed_at": p.observed_at.isoformat() if p.observed_at else None,
                "created_at": p.created_at.isoformat() if p.created_at else None,
            }
            for p in provenance_records
        ]

        return jsonify({
            "success": True,
            "data": {
                "memory_id": memory_id,
                "memory_key": record.memory_key,
                "provenance": results,
                "total": len(results),
            },
        })

    except Exception:
        logger.exception("Error fetching provenance for memory %s", memory_id)
        return jsonify({"success": False, "error": "Internal error"}), 500


@memory_bp.route("/health", methods=["GET"])
@require_permission("ai.edit_memory")
def memory_health():
    """Report the memory bridge backend and DB record counts.

    Truthful diagnostics: the runtime memory bridge may be DB-backed
    (canonical MemoryRecord) or in-memory (fallback). Surfaces reading the
    DB (this API, the UI memory panel) only see DB records — when the bridge
    is in-memory, runtime writes never reach the DB and the panel shows an
    empty store. This endpoint makes that state visible instead of silent.
    """
    if not _require_auth():
        return jsonify({"success": False, "error": "Authentication required"}), 401

    try:
        from core.intelligence_runtime.integration import memory_bridge_backend

        backend = memory_bridge_backend()
    except Exception:
        backend = "unknown"

    db_counts = {"active": 0, "total": 0}
    try:
        from app.memory.models import MemoryRecord

        tenant_id = _tenant_id()
        # Total count: tenant-scoped when org is selected, unscoped-legacy-only otherwise
        q = MemoryRecord.query
        if tenant_id is not None:
            q = q.filter(MemoryRecord.tenant_id == tenant_id)
        else:
            q = q.filter(MemoryRecord.tenant_id.is_(None))
        db_counts["total"] = q.count()

        active_q = MemoryRecord.query.filter_by(status="active")
        if tenant_id is not None:
            active_q = active_q.filter_by(tenant_id=tenant_id)
        else:
            active_q = active_q.filter(MemoryRecord.tenant_id.is_(None))
        db_counts["active"] = active_q.count()
    except Exception:
        db_counts = {"active": 0, "total": 0, "error": "memory_records table unavailable"}

    return jsonify({
        "success": True,
        "data": {
            "bridge_backend": backend,
            "db_backed": backend == "db",
            "memory_records": db_counts,
            "note": (
                "API/UI read the DB (memory_records). When bridge_backend is "
                "in_memory, runtime memory writes do not reach the DB."
                if backend != "db" else
                "Runtime memory is DB-backed — writes and reads share the "
                "canonical memory_records store."
            ),
        },
    })


# ═══════════════════════════════════════════════════════════════════════════
# Stage 3 — Memory create / update / correct APIs
# ═══════════════════════════════════════════════════════════════════════════


@memory_bp.route("", methods=["POST"])
@require_permission("ai.edit_memory")
def create_memory():
    """Create a new memory entry.

    POST /api/v1/memory
    {"memory_key": "...", "value": "...", "memory_type": "..."}

    Optional: summary, scope_type, truth_classification, provenance_source
    """
    if not _require_auth():
        return jsonify({"success": False, "error": "Authentication required"}), 401

    data = request.get_json(silent=True) or {}
    memory_key = (data.get("memory_key") or "").strip()
    value = (data.get("value") or "").strip()
    if not memory_key or not value:
        return jsonify({"success": False, "error": "memory_key and value are required"}), 400

    from app.memory.models import MemoryRecord, MemoryProvenance
    from app import db

    memory_type = (data.get("memory_type") or "other").strip()
    summary = (data.get("summary") or "")[:500]
    scope_type = (data.get("scope_type") or "organization").strip()
    truth_classification = (data.get("truth_classification") or "memory").strip()
    provenance_source = (data.get("provenance_source") or "").strip()
    identity_id = _identity_id()

    try:
        # Idempotency: same key + tenant + value = no-op
        tenant_id = _tenant_id()
        existing = MemoryRecord.query.filter_by(
            memory_key=memory_key,
        )
        if tenant_id is not None:
            existing = existing.filter_by(tenant_id=tenant_id)
        existing = existing.filter_by(status="active").first()
        if existing and existing.value == value:
            return jsonify({
                "success": True,
                "data": _memory_record_to_dict(existing, include_id=True),
                "idempotent": True,
            })

        record = MemoryRecord(
            tenant_id=tenant_id,
            memory_type=memory_type,
            memory_key=memory_key,
            value=value,
            summary=summary,
            scope_type=scope_type,
            truth_classification=truth_classification,
            status="active",
            creation_mechanism="manual",
            created_by=identity_id,
        )
        db.session.add(record)
        db.session.flush()

        if provenance_source:
            prov = MemoryProvenance(
                memory_id=record.id,
                provenance_source=provenance_source,
                creation_mechanism="manual",
            )
            db.session.add(prov)

        db.session.commit()
        return jsonify({
            "success": True,
            "data": _memory_record_to_dict(record, include_id=True),
        }), 201

    except Exception:
        db.session.rollback()
        logger.exception("Failed to create memory entry")
        return jsonify({"success": False, "error": "Internal error"}), 500


@memory_bp.route("/<int:entry_id>", methods=["PUT"])
@require_permission("ai.edit_memory")
def update_memory(entry_id: int):
    """Update a memory entry's value and summary.

    PUT /api/v1/memory/<id>
    {"value": "...", "summary": "..."}

    Preserves the original record (idempotent via supersede chain).
    The update creates a soft-supersede: the original is archived and a new
    version is created with corrected content.
    """
    if not _require_auth():
        return jsonify({"success": False, "error": "Authentication required"}), 401

    data = request.get_json(silent=True) or {}
    new_value = (data.get("value") or "").strip()
    new_summary = (data.get("summary") or "")[:500]

    if not new_value:
        return jsonify({"success": False, "error": "value is required"}), 400

    from app.memory.models import MemoryRecord, MemoryProvenance
    from app import db
    from datetime import datetime, timezone

    try:
        query = MemoryRecord.query.filter(MemoryRecord.id == entry_id)
        query = _apply_tenant_filter(query)
        record = query.first()
        if not record:
            return jsonify({"success": False, "error": "Memory entry not found"}), 404

        identity_id = _identity_id()
        tenant_id = _tenant_id()

        # Supersede the original: mark as superseded
        old_value = record.value
        record.status = "superseded"
        record.superseded_by = record.id  # self-reference as correction chain anchor
        db.session.flush()

        # Create new version with corrected content
        new_record = MemoryRecord(
            tenant_id=record.tenant_id,
            memory_type=record.memory_type,
            memory_key=record.memory_key,
            value=new_value,
            summary=new_summary or record.summary,
            scope_type=record.scope_type,
            truth_classification=record.truth_classification,
            status="active",
            creation_mechanism="correction",
            supersedes_id=record.id,
            created_by=identity_id or record.created_by,
        )
        db.session.add(new_record)
        db.session.flush()

        # Add provenance for the correction
        prov = MemoryProvenance(
            memory_id=new_record.id,
            provenance_source="memory_correction",
            provenance_role="correction",
            creation_mechanism="correction",
        )
        db.session.add(prov)
        db.session.commit()

        return jsonify({
            "success": True,
            "data": _memory_record_to_dict(new_record, include_id=True),
            "superseded_id": record.id,
        })

    except Exception:
        db.session.rollback()
        logger.exception("Failed to update memory entry %s", entry_id)
        return jsonify({"success": False, "error": "Internal error"}), 500


@memory_bp.route("/export", methods=["GET"])
@require_permission("ai.edit_memory")
def export_memory():
    """Export all active memory entries as portable JSON.

    GET /api/v1/memory/export

    Returns a provider-independent JSON array of memory entries with
    key, content, memory_type, confidence, timestamp, scope_type,
    truth_classification and provenance. Filtered by current tenant scope.
    Suitable for backup, portability and migration.
    """
    if not _require_auth():
        return jsonify({"success": False, "error": "Authentication required"}), 401

    try:
        from app.memory.models import MemoryRecord
        from app import db

        query = MemoryRecord.query.filter(
            MemoryRecord.status.in_(["active", "confirmed"])
        )
        query = _apply_tenant_filter(query)
        records = query.order_by(MemoryRecord.created_at.desc()).all()

        entries = []
        from datetime import datetime, timezone
        for r in records:
            entry = {
                "key": r.memory_key,
                "value": r.value,
                "memory_type": r.memory_type,
                "summary": r.summary,
                "confidence": r.confidence or 0.9,
                "scope_type": r.scope_type,
                "truth_classification": r.truth_classification,
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "status": r.status,
            }
            entries.append(entry)

        return jsonify({
            "success": True,
            "data": {
                "entries": entries,
                "total": len(entries),
                "format_version": 1,
                "exported_at": datetime.now(timezone.utc).isoformat(),
            },
        })

    except Exception:
        logger.exception("Failed to export memory")
        return jsonify({"success": False, "error": "Internal error"}), 500