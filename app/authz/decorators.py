"""Canonical authorization decorators — enforce permissions at the API/service boundary."""
import functools
import logging
from flask import session, jsonify, g, request

logger = logging.getLogger(__name__)


def _resolve_identity() -> str:
    """Resolve the current user's canonical identity (OrgMember.identity_id)."""
    # Check session identity_id first (set by signin route)
    identity_id = session.get("identity_id")
    if identity_id:
        return identity_id
    # Fallback: TeamMember email
    from app.auth import TeamMember
    uid = session.get("user_id")
    if not uid:
        return ""
    tm = TeamMember.query.get(uid)
    if tm:
        return tm.email
    return str(uid)


def _resolve_org_id() -> int | None:
    """Resolve the current user's organization, canonically.

    Delegates to the canonical boundary (workspace_context
    .resolve_caller_organization), which validates the selection as an active
    membership, maps a stale LEGACY tenant selection through the recorded
    bridge (organizations.legacy_tenant_id), and otherwise resolves only
    single-membership identities — multi-membership identities still require
    an explicit, valid selection (fail closed).

    An arbitrary ``.first()`` is never used to pick an organization: an identity
    that belongs to several organizations must select one explicitly, and an
    identity that belongs to none must be refused.
    """
    from app.authz.workspace_context import resolve_caller_organization
    identity = _resolve_identity()
    if not identity:
        return None
    return resolve_caller_organization(identity, session.get("current_org_id"))


def _resolve_org_workspace_ids(org_id: int) -> list:
    """Resolve workspace IDs belonging to an organization.

    Canonical truth is ``sh_workspaces``, scoped by ``organization_id``.

    Returns ``[]`` when the organization owns no workspace, and callers MUST
    fail closed. The historical default workspaces ("spc_personal",
    "spc_business", "spc_custom") are deliberately NOT returned as a fallback:
    they were seeded with ``created_by="system"`` and no organization, so using
    them as workspace context would invent tenant ownership that does not exist.
    """
    from app.objects.legacy_models import Workspace
    return [w.id for w in Workspace.query.filter_by(organization_id=org_id).all()]


def _resolve_org_or_denial(identity: str):
    """``(organization_id, denial_code)`` for the current caller.

    ``organization_id`` is ``None`` only when the caller cannot be given an
    organization context, and ``denial_code`` distinguishes the two very
    different reasons (R6B-2.7 Window 6):

    * ``organization_selection_required`` / ``invalid_requested_organization``
      — the CLIENT can fix the request; the caller is not (yet) denied.
    * ``no_active_organization`` / ``organization_not_authorized`` — the caller
      is genuinely NOT ENTITLED. That is an authorization denial and must be
      reported as 403, never as "Bad request": a denial that looks like a
      malformed request hides an authorization decision from both the operator
      and the audit trail.

    Tolerant of stale LEGACY selections, exactly like ``_resolve_org_id`` /
    ``resolve_caller_organization``: a selection that maps through the recorded
    legacy bridge (organizations.legacy_tenant_id) resolves (membership still
    required); anything else — a foreign organization id, an unmapped or
    non-numeric value — keeps the ORIGINAL fail-closed semantics and denial
    codes. A mismatched context is never silently replaced by the identity's
    own organization.
    """
    from app.authz.workspace_context import (
        OwnershipContextError,
        _map_legacy_selection,
        resolve_current_organization,
    )
    requested = session.get("current_org_id")
    if requested is not None:
        try:
            rid = int(requested)
        except (TypeError, ValueError):
            return None, "invalid_requested_organization"
        mapped = _map_legacy_selection(rid)
        candidate = mapped if mapped is not None else rid
        try:
            return resolve_current_organization(identity, candidate), None
        except OwnershipContextError as exc:
            return None, getattr(exc, "code", "organization_not_authorized")
    try:
        return resolve_current_organization(identity, None), None
    except OwnershipContextError as exc:
        return None, getattr(exc, "code", "ownership_context_missing")


# "Auto-select an organization or make the client choose" — never a denial.
_SELECTION_REQUIRED_CODES = {
    "organization_selection_required",
    "invalid_requested_organization",
}


def require_permission(permission: str, *, allow_personal: bool = True):
    """Decorator: require the given permission for the current user.

    Applies to Flask routes. Denies unauthenticated users (401) and users
    without the permission or without an authorized organization (403).

    ``allow_personal`` (default ``True``) preserves the personal-scope bypass
    for personal-capable routes: a caller whose resolved workspace scope is
    PERSONAL is admitted with ``g.current_org_id = None``. Organization-only
    operations (role/authority management, organization-scoped execution) must
    pass ``allow_personal=False`` so a personal-scope caller is DENIED rather
    than admitted with an empty organization context.
    """
    def decorator(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            from app.authz.services import check_permission
            identity = _resolve_identity()
            if not identity:
                return jsonify({"success": False, "error": "Authentication required"}), 401

            org_id, denial = _resolve_org_or_denial(identity)
            if not org_id:
                # Personal scope bypass for personal-capable routes
                from app.authz.workspace_context import WorkspaceScope
                ws_scope = getattr(g, "current_workspace_scope", None)
                if allow_personal and ws_scope == WorkspaceScope.PERSONAL:
                    g.identity_id = identity
                    g.current_org_id = None
                    return fn(*args, **kwargs)
                if denial in _SELECTION_REQUIRED_CODES:
                    return jsonify({"success": False, "error": "No organization selected",
                                    "code": denial}), 400
                logger.info("AUTHZ DENY: identity=%s code=%s path=%s",
                            identity, denial, request.path)
                return jsonify({"success": False, "code": denial,
                                "error": "Forbidden: no authorized organization"}), 403

            if not check_permission(org_id, identity, permission):
                logger.info("AUTHZ DENY: identity=%s org=%s permission=%s path=%s",
                            identity, org_id, permission, request.path)
                return jsonify({"success": False, "error": "Forbidden: missing permission", "permission": permission}), 403

            g.identity_id = identity
            g.current_org_id = org_id
            return fn(*args, **kwargs)

        # B16: explicit-policy marker for the route/blueprint inventory test.
        wrapper._shunya_policy = f"permission:{permission}"  # type: ignore[attr-defined]
        return wrapper
    return decorator


def require_any_permission(*permissions: str):
    """Decorator: require ANY of the given permissions."""
    def decorator(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            from app.authz.services import check_permission
            identity = _resolve_identity()
            if not identity:
                return jsonify({"success": False, "error": "Authentication required"}), 401
            org_id, denial = _resolve_org_or_denial(identity)
            if not org_id:
                if denial in _SELECTION_REQUIRED_CODES:
                    return jsonify({"success": False, "error": "No organization selected",
                                    "code": denial}), 400
                logger.info("AUTHZ DENY: identity=%s code=%s path=%s",
                            identity, denial, request.path)
                return jsonify({"success": False, "code": denial,
                                "error": "Forbidden: no authorized organization"}), 403
            for perm in permissions:
                if check_permission(org_id, identity, perm):
                    g.identity_id = identity
                    g.current_org_id = org_id
                    return fn(*args, **kwargs)
            return jsonify({"success": False, "error": "Forbidden: missing permission"}), 403

        wrapper._shunya_policy = "permission_any:{}".format(",".join(permissions))  # type: ignore[attr-defined]
        return wrapper
    return decorator


def session_required(fn):
    """Decorator: require a verified session (authentication only).

    The minimal explicit security policy for API routes that are not public
    but need no role/tenant authorization (B16 inventory contract). Identity
    is resolved from the session ONLY — never from client headers. Denies
    401 with a JSON body, sets ``g.identity_id`` for the handler.
    """
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        identity = _resolve_identity()
        if not identity:
            return jsonify({"success": False, "error": "Authentication required"}), 401
        g.identity_id = identity
        return fn(*args, **kwargs)

    wrapper._shunya_policy = "session"  # type: ignore[attr-defined]
    return wrapper


def session_or_permission(*permissions: str):
    """Decorator: allow any authenticated session OR the given permission.

    Used by the few surfaces where personal (no-org) users must pass while
    org users are additionally permission-checked. The permission check is
    applied ONLY when the caller resolves an authorized organization;
    personal-scope callers pass on session alone (mirrors require_permission
    personal bypass but never fabricates an org).
    """
    def decorator(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            identity = _resolve_identity()
            if not identity:
                return jsonify({"success": False, "error": "Authentication required"}), 401
            org_id, denial = _resolve_org_or_denial(identity)
            if not org_id:
                if denial in _SELECTION_REQUIRED_CODES:
                    return jsonify({"success": False, "error": "No organization selected",
                                    "code": denial}), 400
                # No authorized org: session alone is NOT enough for a
                # permission-carrying route — deny (fail closed).
                logger.info("AUTHZ DENY: identity=%s code=%s path=%s",
                            identity, denial, request.path)
                return jsonify({"success": False, "code": denial,
                                "error": "Forbidden: no authorized organization"}), 403
            from app.authz.services import check_permission
            for perm in permissions:
                if check_permission(org_id, identity, perm):
                    g.identity_id = identity
                    g.current_org_id = org_id
                    return fn(*args, **kwargs)
            return jsonify({"success": False, "error": "Forbidden: missing permission"}), 403

        wrapper._shunya_policy = "session_or_permission:{}".format(",".join(permissions))  # type: ignore[attr-defined]
        return wrapper
    return decorator