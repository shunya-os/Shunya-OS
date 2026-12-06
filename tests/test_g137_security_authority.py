"""G1.37 Stage 1 — adversarial + regression tests for H-01, H-02, H-03.

Each test asserts the SECURITY INVARIANT, not merely an HTTP status:
  H-01  a caller can never grant authority they do not themselves hold, and
        role/permission mutation requires admin.manage_roles on a validated
        org membership.
  H-02  outcome execution requires the canonical authority + an authorized
        workspace/organization, and consequential outcomes never execute.
  H-03  a detected command keyword is not consent — consequential commands are
        recorded awaiting_approval with NO task and NO execution claim.

Isolated SQLite in-memory only. Never runs against production.
"""
import pytest


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def app():
    from app import create_app, db
    _app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "WTF_CSRF_ENABLED": False,
        "SECRET_KEY": "g137-security-test",
    })
    with _app.app_context():
        db.create_all()
    return _app


@pytest.fixture
def client(app):
    return app.test_client()


def _login(client, identity_id, org_id):
    """Establish a canonical session exactly as the real signin route sets it."""
    with client.session_transaction() as sess:
        sess["identity_id"] = identity_id
        sess["user_id"] = identity_id
        sess["current_org_id"] = org_id
        sess["_fresh"] = True


def _seed_org(app, owner_identity, role_name="owner"):
    from app import db
    from tests.auth_helper import seed_rbac
    with app.app_context():
        return seed_rbac(db, identity_id=owner_identity, role_name=role_name)


def _add_member(app, org_id, identity_id, role_name):
    """Add an additional member with a canonical role to an existing org,
    provisioning the workspace membership the real join flow would create."""
    from app import db
    from app.models import OrgMember
    from app.authz.models import Role, OrgMemberRole
    from app.authz.services import seed_default_roles
    from tests.auth_helper import ensure_org_workspace
    with app.app_context():
        seed_default_roles(org_id)
        role = Role.query.filter_by(organization_id=org_id, name=role_name).first()
        m = OrgMember(organization_id=org_id, identity_id=identity_id,
                      role=role_name, is_active=True)
        db.session.add(m)
        db.session.flush()
        if role:
            db.session.add(OrgMemberRole(
                organization_id=org_id, member_id=m.id, role_id=role.id,
                scope="organization", granted_by="test"))
        ensure_org_workspace(db, org_id, identity_id)
        db.session.commit()
        return m.id


def _object_count(app):
    from app.objects.legacy_models import ShunyaObject
    return ShunyaObject.query.count()


# ===========================================================================
# H-01 — Role / privilege escalation
# ===========================================================================

class TestH01RoleAuthority:

    def test_unauthenticated_role_creation_denied(self, app, client):
        r = client.post("/api/v1/authz/roles", json={"name": "hax", "permissions": []})
        assert r.status_code in (401, 403), r.status_code

    def test_member_cannot_create_role(self, app, client):
        org = _seed_org(app, "h01_owner@x")
        _add_member(app, org, "h01_member@x", "member")
        _login(client, "h01_member@x", org)
        r = client.post("/api/v1/authz/roles",
                        json={"name": "escalate", "permissions": ["admin.manage_roles"]})
        assert r.status_code == 403, r.get_json()
        # AND no role was created
        from app.authz.models import Role
        with app.app_context():
            assert Role.query.filter_by(organization_id=org, name="escalate").first() is None

    def test_member_cannot_self_assign_role(self, app, client):
        org = _seed_org(app, "h01b_owner@x")
        mid = _add_member(app, org, "h01b_member@x", "member")
        from app.authz.models import Role
        with app.app_context():
            owner_role = Role.query.filter_by(organization_id=org, name="owner").first()
            oid = owner_role.id
        _login(client, "h01b_member@x", org)
        r = client.post(f"/api/v1/authz/members/{mid}/roles", json={"role_id": oid})
        assert r.status_code == 403, r.get_json()

    def test_admin_cannot_delegate_beyond_own_authority(self, app, client):
        """admin holds admin.manage_roles but NOT finance.reconcile — creating a
        role carrying it must be refused (delegation ceiling)."""
        org = _seed_org(app, "h01c_owner@x")
        _add_member(app, org, "h01c_admin@x", "admin")
        _login(client, "h01c_admin@x", org)
        r = client.post("/api/v1/authz/roles",
                        json={"name": "money", "permissions": ["finance.reconcile"]})
        assert r.status_code == 403, r.get_json()
        assert "finance.reconcile" in (r.get_json() or {}).get("excess_permissions", [])

    def test_admin_cannot_assign_owner_role(self, app, client):
        org = _seed_org(app, "h01d_owner@x")
        _add_member(app, org, "h01d_admin@x", "admin")
        mid = _add_member(app, org, "h01d_member@x", "member")
        from app.authz.models import Role
        with app.app_context():
            oid = Role.query.filter_by(organization_id=org, name="owner").first().id
        _login(client, "h01d_admin@x", org)
        r = client.post(f"/api/v1/authz/members/{mid}/roles", json={"role_id": oid})
        assert r.status_code == 403, r.get_json()

    def test_owner_can_create_role_within_all_authority(self, app, client):
        org = _seed_org(app, "h01e_owner@x")
        _login(client, "h01e_owner@x", org)
        r = client.post("/api/v1/authz/roles",
                        json={"name": "reconciler", "display_name": "Reconciler",
                              "permissions": ["finance.reconcile", "finance.view"]})
        assert r.status_code == 201, r.get_json()
        assert r.get_json()["role"]["permissions"] == ["finance.reconcile", "finance.view"]

    def test_owner_can_assign_admin_role(self, app, client):
        org = _seed_org(app, "h01f_owner@x")
        mid = _add_member(app, org, "h01f_member@x", "member")
        from app.authz.models import Role
        with app.app_context():
            rid = Role.query.filter_by(organization_id=org, name="admin").first().id
        _login(client, "h01f_owner@x", org)
        r = client.post(f"/api/v1/authz/members/{mid}/roles", json={"role_id": rid})
        assert r.status_code == 201, r.get_json()

    def test_owner_cannot_modify_system_role(self, app, client):
        org = _seed_org(app, "h01g_owner@x")
        from app.authz.models import Role
        with app.app_context():
            rid = Role.query.filter_by(organization_id=org, name="admin").first().id
        _login(client, "h01g_owner@x", org)
        r = client.patch(f"/api/v1/authz/roles/{rid}", json={"permissions": ["org.delete"]})
        assert r.status_code == 403, r.get_json()

    def test_cross_org_role_access_denied(self, app, client):
        """A member of org A selecting org B must be denied (membership checked,
        not trusted from the session field)."""
        org_a = _seed_org(app, "h01h_owner_a@x")
        org_b = _seed_org(app, "h01h_owner_b@x")
        _add_member(app, org_a, "h01h_member_a@x", "member")
        # admin of org_a, but the session claims org_b — but admin.manage_roles
        # is required first, so use an org_a ADMIN whose session selects org_b.
        _add_member(app, org_a, "h01h_admin_a@x", "admin")
        _login(client, "h01h_admin_a@x", org_b)
        r = client.post("/api/v1/authz/roles", json={"name": "cross", "permissions": []})
        assert r.status_code in (400, 403), r.get_json()

    def test_personal_scope_cannot_manage_roles(self, app, client):
        """A personal-scope identity (no org) must be DENIED, not admitted."""
        from app import db
        with client.session_transaction() as sess:
            sess["identity_id"] = "h01i_personal@x"
            sess["user_id"] = "h01i_personal@x"
            sess["current_org_id"] = None
            sess["_fresh"] = True
        r = client.post("/api/v1/authz/roles", json={"name": "p", "permissions": []})
        assert r.status_code in (400, 403), r.get_json()


class TestH01TeamRoleChange:

    def test_manager_cannot_change_role(self, app, client):
        """org.manage_members is NOT sufficient to change authority."""
        org = _seed_org(app, "h01t_owner@x")
        _add_member(app, org, "h01t_manager@x", "manager")
        mid = _add_member(app, org, "h01t_target@x", "member")
        _login(client, "h01t_manager@x", org)
        r = client.put(f"/api/v1/team/members/{mid}/role", json={"role": "admin"})
        assert r.status_code == 403, r.get_json()

    def test_admin_cannot_assign_owner_via_team(self, app, client):
        org = _seed_org(app, "h01u_owner@x")
        _add_member(app, org, "h01u_admin@x", "admin")
        mid = _add_member(app, org, "h01u_target@x", "member")
        _login(client, "h01u_admin@x", org)
        r = client.put(f"/api/v1/team/members/{mid}/role", json={"role": "owner"})
        assert r.status_code == 403, r.get_json()

    def test_owner_can_change_role_via_team(self, app, client):
        org = _seed_org(app, "h01v_owner@x")
        mid = _add_member(app, org, "h01v_target@x", "member")
        _login(client, "h01v_owner@x", org)
        r = client.put(f"/api/v1/team/members/{mid}/role", json={"role": "manager"})
        assert r.status_code == 200, r.get_json()
        assert r.get_json()["data"]["role"] == "manager"


# ===========================================================================
# H-02 — Outcome execution authority
# ===========================================================================

class TestH02OutcomeExecution:

    def test_unauthenticated_execution_denied(self, app, client):
        # /outcomes/execute is not under /api/, so the platform gate redirects
        # anonymous callers to login (302); the route's own decorator would 401.
        # Either way: unauthenticated access is DENIED, never served.
        r = client.post("/outcomes/execute", json={"name": "create_customer", "data": {}})
        assert r.status_code in (302, 401, 403), r.status_code

    def test_viewer_without_ai_use_denied(self, app, client):
        org = _seed_org(app, "h02_owner@x")
        _add_member(app, org, "h02_viewer@x", "viewer")
        _login(client, "h02_viewer@x", org)
        r = client.post("/outcomes/execute",
                        json={"name": "create_customer", "data": {"company_name": "ACME"}})
        assert r.status_code == 403, r.get_json()

    def test_consequential_outcome_not_executed(self, app, client):
        """record_payment is consequential: refused from this surface, no object."""
        org = _seed_org(app, "h02b_owner@x")
        _add_member(app, org, "h02b_member@x", "member")
        _login(client, "h02b_member@x", org)
        with app.app_context():
            before = _object_count(app)
        r = client.post("/outcomes/execute", json={
            "name": "record_payment",
            "data": {"company_name": "ACME", "amount": "5000"}})
        body = r.get_json()
        assert body["success"] is False
        assert body["executed"] is False
        assert body["status"] == "approval_required"
        assert "record_payment" in body["requires_approval"]
        with app.app_context():
            assert _object_count(app) == before, "a consequential outcome created an object"

    def test_consequential_intent_not_executed(self, app, client):
        org = _seed_org(app, "h02c_owner@x")
        _add_member(app, org, "h02c_member@x", "member")
        _login(client, "h02c_member@x", org)
        r = client.post("/outcomes/execute",
                        json={"intent": "send the proposal to Acme"})
        body = r.get_json()
        assert body["success"] is False and body["executed"] is False

    def test_benign_outcome_executes_for_member(self, app, client):
        org = _seed_org(app, "h02d_owner@x")
        _add_member(app, org, "h02d_member@x", "member")
        _login(client, "h02d_member@x", org)
        with app.app_context():
            before = _object_count(app)
        r = client.post("/outcomes/execute",
                        json={"name": "create_customer", "data": {"company_name": "Globex"}})
        body = r.get_json()
        assert r.status_code == 200, body
        assert body["success"] is True, body
        with app.app_context():
            assert _object_count(app) == before + 1

    def test_unauthorized_workspace_rejected(self, app, client):
        org = _seed_org(app, "h02e_owner@x")
        _add_member(app, org, "h02e_member@x", "member")
        _login(client, "h02e_member@x", org)
        r = client.post("/outcomes/execute", json={
            "name": "create_customer",
            "data": {"company_name": "Initech"},
            "workspace_id": "ws_not_mine"})
        assert r.status_code == 403, r.get_json()
        assert r.get_json()["code"] == "workspace_not_authorized"


# ===========================================================================
# H-03 — AI command lifecycle truthfulness
# ===========================================================================

class TestH03CommandLifecycle:

    def test_consequential_command_awaits_approval(self, app):
        from app.ai.command_lifecycle import create_execution_for_command
        from app.execution.models import Outcome
        from app.models import Task
        with app.app_context():
            before_tasks = Task.query.count()
            res = create_execution_for_command(
                user_message="Send the invoice to Acme Corp",
                ai_response="ok", identity_id="h03@x", tenant_id=1)
            assert res["stage"] == "awaiting_approval", res
            assert res["requires_approval"] is True
            assert res["task_id"] is None
            o = Outcome.query.filter_by(outcome_id=res["outcome_id"]).first()
            assert o is not None and o.state.get("stage") == "awaiting_approval"
            assert Task.query.count() == before_tasks, "waiting command created a task"

    def test_payment_command_awaits_approval(self, app):
        from app.ai.command_lifecycle import classify_command_risk
        is_cons, action_class = classify_command_risk("Pay the supplier 2000")
        assert is_cons is True, (is_cons, action_class)

    def test_benign_command_recorded_without_approval(self, app):
        """A benign create command is recorded as accepted, NOT flagged for
        approval. (Note: the benign-path tracking Task is NOT asserted here:
        Task creation currently fails silently because tasks.task_list_id is
        NOT NULL and unsupplied — a pre-existing, unrelated defect recorded as
        NF-01, outside G1.37 scope.)"""
        from app.ai.command_lifecycle import create_execution_for_command
        from app.execution.models import Outcome
        with app.app_context():
            res = create_execution_for_command(
                user_message="Create a note about the meeting",
                ai_response="ok", identity_id="h03b@x", tenant_id=1)
            assert res["stage"] == "accepted", res
            assert res["requires_approval"] is False
            o = Outcome.query.filter_by(outcome_id=res["outcome_id"]).first()
            assert o is not None and o.state.get("stage") == "accepted"

    def test_question_is_not_a_command(self, app):
        from app.ai.command_lifecycle import _is_command_message
        assert _is_command_message("What is the invoice total?")[0] is False
        assert _is_command_message("how do I send an invoice")[0] is False

    def test_discussion_is_not_auto_approved(self, app):
        """Merely mentioning a payment term must not read as consent."""
        from app.ai.command_lifecycle import classify_command_risk, _is_command_message
        # A question form is not even a command:
        assert _is_command_message("Should I pay the supplier?")[0] is False
        # A command form that mentions paying is flagged consequential:
        assert classify_command_risk("Pay the supplier")[0] is True
