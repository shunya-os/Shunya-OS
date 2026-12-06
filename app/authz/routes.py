"""FOR-2C.2: Authorization Engine — API routes.

G1.37 H-01 remediation. Every role/permission-MUTATING endpoint now enforces
the canonical ``admin.manage_roles`` authority, resolves the organization
through the authoritative membership resolver (the session's ``current_org_id``
is treated as a selection hint, never as proof of membership), rejects any
delegation that would exceed the caller's own authority, and records an audit
entry for the change. Read-only endpoints keep authentication plus a
membership-validated organization.
"""

import json
import logging

from flask import jsonify, request, session, g

from app import db
from app.authz import authz_bp
from app.authz.decorators import session_required, require_permission
from app.authz.models import Role, OrgMemberRole
from app.authz.services import (
    seed_default_roles, check_permission, get_member_permissions,
    get_all_permission_keys, delegation_excess,
)
from app.models import OrgMember

logger = logging.getLogger(__name__)


# ── Helpers ─────────────────────────────────────────────────────────────


def _identity():
    return g.get("identity_id") or session.get("identity_id") or session.get("user_id") or ""


def _require_auth():
    uid = _identity()
    if not uid:
        return jsonify({"error": "Authentication required"}), 401
    return None


def _require_org():
    """``(org_id, error_response)`` — the caller's membership-validated org.

    The session's ``current_org_id`` is a *selection hint*: the canonical
    resolver confirms the authenticated identity is an active member of that
    organization (tolerating the recorded legacy bridge) and fails closed with
    a 403 when it is not. Returns a positive ``org_id``, or ``None`` plus an
    ``error_response`` the caller returns verbatim.
    """
    ident = session.get("identity_id") or session.get("user_id")
    if not ident:
        return None, (jsonify({"error": "Authentication required"}), 401)
    from app.authz.workspace_context import resolve_caller_organization
    org_id = resolve_caller_organization(ident, session.get("current_org_id"))
    if not org_id:
        logger.info("AUTHZ DENY: identity=%s path=%s — no authorized organization",
                    ident, request.path)
        return None, (jsonify({"error": "Forbidden: no authorized organization",
                               "code": "organization_not_authorized"}), 403)
    return org_id, None


def _audit(action, resource_type, resource_id=None, details=None):
    """Best-effort audit write through the canonical audit store.

    Never raises: the primary change is already committed, so an audit-write
    failure must not break the response — but it is logged loudly.
    """
    try:
        from app.security.audit import log_audit
        log_audit(action, resource_type, resource_id=resource_id,
                  details=details or {})
    except Exception:
        logger.warning("authz audit write failed for %s/%s",
                       action, resource_type, exc_info=True)


# ── Permission definitions (read-only) ──────────────────────────────────


@authz_bp.route("/api/v1/authz/permissions", methods=["GET"])
@session_required
def api_list_permissions():
    """List all canonical permission keys."""
    return jsonify({"permissions": get_all_permission_keys()})


# ── Role CRUD ────────────────────────────────────────────────────────────


@authz_bp.route("/api/v1/authz/roles", methods=["GET"])
@session_required
def api_list_roles():
    """List all roles for the current organization."""
    org_id, err = _require_org()
    if err:
        return err

    roles = Role.query.filter_by(organization_id=org_id).all()
    return jsonify({"roles": [r.to_dict() for r in roles]})


@authz_bp.route("/api/v1/authz/roles", methods=["POST"])
@require_permission("admin.manage_roles", allow_personal=False)
def api_create_role():
    """Create a custom role.

    Requires ``admin.manage_roles`` and stays within the caller's own
    authority: a caller may not create a role carrying a permission they do
    not themselves hold.
    """
    org_id = g.current_org_id
    actor = g.identity_id

    data = request.get_json(silent=True) or {}
    permissions = data.get("permissions", []) or []
    if not isinstance(permissions, list):
        return jsonify({"success": False, "error": "permissions must be a list"}), 400

    excess = delegation_excess(permissions, org_id, actor)
    if excess:
        _audit("update", "role", details={
            "outcome": "denied", "reason": "delegation_exceeds_authority",
            "requested_permissions": sorted({str(p) for p in permissions}),
            "excess_permissions": sorted(excess), "organization_id": org_id,
        })
        return jsonify({"success": False,
                        "error": "Delegation exceeds your authority",
                        "excess_permissions": sorted(excess)}), 403

    name = (data.get("name", "") or "").strip().lower().replace(" ", "_")
    if not name:
        return jsonify({"success": False, "error": "name is required"}), 400
    if Role.query.filter_by(organization_id=org_id, name=name).first():
        return jsonify({"success": False, "error": f"Role '{name}' already exists"}), 409

    role = Role(
        organization_id=org_id,
        name=name,
        display_name=(data.get("display_name", "") or "").strip() or name,
        description=data.get("description", ""),
        permissions=json.dumps(permissions),
        is_system=False,
    )
    db.session.add(role)
    db.session.commit()

    _audit("create", "role", resource_id=str(role.id), details={
        "role_name": role.name, "permissions": permissions,
        "organization_id": org_id, "actor": actor,
    })
    return jsonify({"success": True, "role": role.to_dict()}), 201


@authz_bp.route("/api/v1/authz/roles/<int:role_id>", methods=["PATCH"])
@require_permission("admin.manage_roles", allow_personal=False)
def api_update_role(role_id):
    """Update a role's permissions.

    Requires ``admin.manage_roles``; a system role may not be modified; and a
    permission may not be granted that the caller does not themselves hold.
    """
    org_id = g.current_org_id
    actor = g.identity_id

    role = db.session.get(Role, role_id)
    if not role or role.organization_id != org_id:
        return jsonify({"success": False, "error": "Role not found"}), 404
    if role.is_system:
        return jsonify({"success": False, "error": "System roles cannot be modified"}), 403

    data = request.get_json(silent=True) or {}
    if "permissions" in data:
        perms = data.get("permissions") or []
        if not isinstance(perms, list):
            return jsonify({"success": False, "error": "permissions must be a list"}), 400
        excess = delegation_excess(perms, org_id, actor)
        if excess:
            _audit("update", "role", resource_id=str(role.id), details={
                "outcome": "denied", "reason": "delegation_exceeds_authority",
                "requested_permissions": sorted({str(p) for p in perms}),
                "excess_permissions": sorted(excess), "organization_id": org_id,
            })
            return jsonify({"success": False,
                            "error": "Delegation exceeds your authority",
                            "excess_permissions": sorted(excess)}), 403
        role.permissions = json.dumps(perms)
    if "display_name" in data:
        role.display_name = data["display_name"]
    if "description" in data:
        role.description = data["description"]
    db.session.commit()

    _audit("update", "role", resource_id=str(role.id), details={
        "role_name": role.name, "permissions": role.permissions,
        "organization_id": org_id, "actor": actor,
    })
    return jsonify({"success": True, "role": role.to_dict()})


# ── Member role assignments ──────────────────────────────────────────────


@authz_bp.route("/api/v1/authz/members/<int:member_id>/roles", methods=["GET"])
@session_required
def api_get_member_roles(member_id):
    """Get all roles assigned to a member."""
    org_id, err = _require_org()
    if err:
        return err

    member = db.session.get(OrgMember, member_id)
    if not member or member.organization_id != org_id:
        return jsonify({"error": "Member not found"}), 404

    assignments = OrgMemberRole.query.filter_by(
        organization_id=org_id, member_id=member_id
    ).all()

    roles = []
    for a in assignments:
        role = db.session.get(Role, a.role_id)
        if role:
            roles.append({"assignment": a.to_dict(), "role": role.to_dict()})

    return jsonify({"member_id": member_id, "roles": roles})


@authz_bp.route("/api/v1/authz/members/<int:member_id>/roles", methods=["POST"])
@require_permission("admin.manage_roles", allow_personal=False)
def api_assign_role(member_id):
    """Assign a role to a member.

    Requires ``admin.manage_roles`` and may only grant authority the caller
    themselves holds — a non-owner cannot assign a role (for example ``owner``)
    whose permission set exceeds their own.
    """
    org_id = g.current_org_id
    actor = g.identity_id

    member = db.session.get(OrgMember, member_id)
    if not member or member.organization_id != org_id:
        return jsonify({"success": False, "error": "Member not found"}), 404

    data = request.get_json(silent=True) or {}
    role_id = data.get("role_id")
    if not role_id:
        return jsonify({"success": False, "error": "role_id is required"}), 400

    role = db.session.get(Role, role_id)
    if not role or role.organization_id != org_id:
        return jsonify({"success": False, "error": "Role not found"}), 404

    excess = delegation_excess(json.loads(role.permissions or "[]"), org_id, actor)
    if excess:
        _audit("update", "role_assignment", details={
            "outcome": "denied", "reason": "delegation_exceeds_authority",
            "target_member_id": member_id, "role_name": role.name,
            "excess_permissions": sorted(excess), "organization_id": org_id,
        })
        return jsonify({"success": False,
                        "error": "Delegation exceeds your authority",
                        "excess_permissions": sorted(excess)}), 403

    existing = OrgMemberRole.query.filter_by(
        organization_id=org_id, member_id=member_id, role_id=role_id
    ).first()
    if existing:
        return jsonify({"success": False, "error": "Role already assigned"}), 409

    assignment = OrgMemberRole(
        organization_id=org_id,
        member_id=member_id,
        role_id=role_id,
        scope=data.get("scope", "organization"),
        scope_id=data.get("scope_id"),
        granted_by=actor,
    )
    db.session.add(assignment)
    db.session.commit()

    _audit("update", "role_assignment", resource_id=str(assignment.id), details={
        "target_member_id": member_id, "role_name": role.name,
        "organization_id": org_id, "actor": actor,
    })
    return jsonify({"success": True, "assignment": assignment.to_dict()}), 201


@authz_bp.route("/api/v1/authz/members/<int:member_id>/roles/<int:role_id>", methods=["DELETE"])
@require_permission("admin.manage_roles", allow_personal=False)
def api_remove_role(member_id, role_id):
    """Remove a role from a member — requires admin.manage_roles."""
    org_id = g.current_org_id

    assignment = OrgMemberRole.query.filter_by(
        organization_id=org_id, member_id=member_id, role_id=role_id
    ).first()
    if not assignment:
        return jsonify({"success": False, "error": "Assignment not found"}), 404

    assignment_id = assignment.id
    db.session.delete(assignment)
    db.session.commit()

    _audit("delete", "role_assignment", resource_id=str(assignment_id), details={
        "target_member_id": member_id, "role_id": role_id,
        "organization_id": org_id,
    })
    return jsonify({"success": True})


# ── Authorization check ─────────────────────────────────────────────────


@authz_bp.route("/api/v1/authz/check", methods=["GET"])
@session_required
def api_check_permission():
    """Check if the current user has a specific permission."""
    org_id, err = _require_org()
    if err:
        return err

    permission = request.args.get("permission", "")
    if not permission:
        return jsonify({"error": "permission parameter required"}), 400
    has_perm = check_permission(org_id, _identity(), permission)
    return jsonify({"permission": permission, "has_permission": has_perm})


@authz_bp.route("/api/v1/authz/my-permissions", methods=["GET"])
@session_required
def api_my_permissions():
    """Get all permissions for the current user."""
    org_id, err = _require_org()
    if err:
        return err

    perms = get_member_permissions(org_id, _identity())
    return jsonify({"permissions": perms})


# ── Seed roles on demand ─────────────────────────────────────────────────


@authz_bp.route("/api/v1/authz/seed", methods=["POST"])
@require_permission("admin.manage_roles", allow_personal=False)
def api_seed_roles():
    """Seed default roles for the current organization — requires
    admin.manage_roles."""
    org_id = g.current_org_id

    seed_default_roles(org_id)
    roles = Role.query.filter_by(organization_id=org_id).all()
    return jsonify({"success": True, "roles": [r.to_dict() for r in roles]})
