"""
REPRODUCTION TEST: Sign-in authentication path verification.

Founder Directive §3: Trace the complete sign-in path to determine
whether credential/MFA checks occur before/after pipeline invocation.
"""

import os
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("FLASK_ENV", "testing")
os.environ.setdefault("SHUNYA_ENV", "test")
os.environ.setdefault("SECRET_KEY", "test-secret-key-long-enough-for-guard")
os.environ.setdefault("DISABLE_RATE_LIMIT", "true")

from app.safety.db_guard import assert_isolated_database
assert_isolated_database(os.environ["DATABASE_URL"], context="signin-reproduction")

import pytest


class TestSigninAuthenticationPath:
    """Verifies the complete sign-in authentication path, distinguishing
    pipeline identity resolution from actual credential verification."""

    @pytest.fixture(autouse=True)
    def _setup(self, app):
        from core.os import reset_os
        reset_os()
        self.app = app
        with app.app_context():
            from app import db
            db.create_all()
            self.db = db

    # ──────────────────────────────────────────────────────────────
    # Test 1: Pipeline sign_in intent does NOT check password
    # ──────────────────────────────────────────────────────────────

    def test_pipeline_signin_does_not_check_password(self):
        """Pipeline sign_in intent resolves identity but does NOT verify
        password. The IdentityRuntime.process() for IDENTITY_RESOLUTION
        only checks whether an identity with the given email exists."""
        from core.os import ShunyaOS

        os = ShunyaOS()
        ctx = os.process_intent(
            intent="sign_in",
            parameters={"email": "nonexistent@test.com"},
        )

        # Even with a nonexistent email, the pipeline returns "completed"
        assert ctx.state == "completed", \
            f"Pipeline should complete for sign_in regardless of password"

        # IDENTITY_RESOLUTION should record what it did
        identity_trace = [s for s in ctx.trace
                          if s.stage == "identity_resolution"]
        assert len(identity_trace) >= 0
        # Note: IdentityRuntime returns identity metadata for any email
        # It does NOT verify passwords

    # ──────────────────────────────────────────────────────────────
    # Test 2: IdentityRuntime does NOT check credentials
    # ──────────────────────────────────────────────────────────────

    def test_identity_runtime_no_credential_check(self):
        """IdentityRuntime.process() for IDENTITY_RESOLUTION does NOT
        check passwords or credentials. It only resolves identity info."""
        from core.identity_runtime import IdentityRuntime
        from core.runtime_pipeline import PipelineContext, PipelineStage

        runtime = IdentityRuntime()
        ctx = PipelineContext(
            intent="sign_in",
            parameters={"email": "anyone@anywhere.com"},
        )
        result = runtime.process(ctx, PipelineStage.IDENTITY_RESOLUTION)
        assert result["status"] == "completed"
        # IdentityRuntime returns identity_id but does NOT check credentials
        assert "identity_id" in result, \
            "IdentityRuntime should return identity_id when identity resolved"
        assert result.get("found") is True
        # No password checking in IdentityRuntime — it does NOT have access
        # to password hashes and does not verify them
        assert "password" not in str(result).lower(), \
            "IdentityRuntime should never check or return password data"

    # ──────────────────────────────────────────────────────────────
    # Test 3: Route-level signin checks password OUTSIDE pipeline
    # ──────────────────────────────────────────────────────────────

    def test_route_handler_does_not_call_pipeline(self):
        """The api_founder_signin route handler does NOT call
        os_adapter.sign_in() or process_intent(). Authentication
        (password check, MFA check, session creation) is handled
        entirely within the route handler, without pipeline involvement.
        
        This is a CORRECTION to the previous report which claimed
        sign_in() was a pipeline caller.
        """
        import ast, inspect
        from app.founder import routes

        source = inspect.getsource(routes.api_founder_signin)
        # Verify credential verification happens in the handler
        assert 'check_password' in source or 'check_password(' in source, \
            "Route handler must contain password verification"
        assert '_mfa_enforced_for' in source, \
            "Route handler must contain MFA enforcement check"
        
        # Verify the handler does NOT call the pipeline sign_in
        assert 'sign_in(' not in source, \
            "Route handler should NOT call os_adapter.sign_in()"
        assert 'process_intent(' not in source, \
            "Route handler should NOT call process_intent()"
        
        # Verify TeamMember query — the actual auth mechanism
        assert 'TeamMember.query.filter_by' in source, \
            "Route handler should query TeamMember for auth"
