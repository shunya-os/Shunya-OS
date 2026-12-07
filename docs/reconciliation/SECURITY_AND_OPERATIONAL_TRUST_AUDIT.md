# Security and Operational Trust Audit

**Date:** 2026-12-07
**Method:** Source-level inspection of authentication, authorization, tenant isolation, API access, secrets handling, document permissions, integrations, AI trust boundaries, audit trails, external actions, and false-success conditions.

---

## Foundational Principle

This audit identifies potential vulnerabilities through source inspection. It does NOT conduct destructive or live exploitation tests. Findings are classified as:

1. **CONFIRMED VULNERABILITY** — Attack path confirmed through source code analysis
2. **CONCERN (unverified)** — Potential vulnerability requiring further investigation
3. **ARCHITECTURAL WEAKNESS** — Design issue that increases attack surface or reduces trustworthiness

---

## 1. Authentication

### Finding 1.1: Parallel authentication paths (CONCERN — MEDIUM)

**Evidence:**
- `app/auth_routes.py` — Primary auth routes (login, password reset, MFA)
- `app/founder/routes.py:api_founder_signin()` — Parallel signin through pipeline
- `app/production/auth/password_change_routes.py` — Separate password management
- `app/production/auth/session_routes.py` — Separate session management

**Risk:** Two signin paths with different behaviors. Pipeline signin does NOT check MFA (confirmed in Journey 2 audit). A user could be signed in through the pipeline path without MFA verification even if they are MFA-enrolled.

### Finding 1.2: Session management (CONFIRMED — MEDIUM)

**Evidence:**
- Flask session is cookie-based (signed, not encrypted by default)
- Session data includes identity_id, user_id, current_org_id
- No session revocation mechanism found in source analysis
- Session lifetime not enforced at application level (delegated to Flask config)

**Risk:** Stolen session cookie cannot be revoked. No persistent session record for auditing.

### Finding 1.3: Email verification flow (CONCERN — MEDIUM)

**Evidence:**
- Email verification via `app/production/auth/email_verification_routes.py`
- Token generation and verification
- Token timeout/one-time-use not verified in this audit

**Risk:** If verification tokens are reusable or have long expiry, account takeover is possible.

---

## 2. Authorization

### Finding 2.1: Authorization at decorator layer only (CONFIRMED — HIGH)

**Evidence:**
- `@require_permission(permission)` decorator in `app/authz/decorators.py`
- Resources protected at route level, NOT at service/mutation level
- KernelRuntime._resolve_object() has ZERO authorization checks
- Any code calling `process_intent()` programmatically bypasses route-level auth

**Risk:** A backend component or future API endpoint that calls `process_intent("create_object", ...)` without first checking `@require_permission("rel.create")` can create objects without authorization. The authorization boundary is at the HTTP routing layer, not at the domain mutation layer.

### Finding 2.2: Two authorization frameworks (CONCERN — MEDIUM)

**Evidence:**
- `app/authz/decorators.py:require_permission` — Canonical, org-aware
- `app/production/auth/authorization_middleware.py:require_permission` — Production, resource-action based

**Risk:** Inconsistent authorization models. Some routes use canonical, some use production, some use neither. Unknown coverage of all ~700 routes.

### Finding 2.3: Missing authorization on key endpoints (CONFIRMED — MEDIUM)

**Evidence:**
- Several founder routes lack `@require_permission`:
  - `api_executive_home` (GET /api/v1/founder/executive-home)
  - `api_pipeline_health` (GET /api/v1/founder/pipeline/health)
  - `founder_home` (GET /founder/home)
  - `api_founder_signin` (POST /api/v1/founder/signin — auth endpoint)
  - Various others

**Note:** Some of these are informational endpoints with no side effects. Some are auth endpoints that intentionally lack permission checks (anyone should be able to sign in).

---

## 3. Tenant Isolation

### Finding 3.1: Org-level isolation via workspace_context (ARCHITECTURAL WEAKNESS — MEDIUM)

**Evidence:**
- `app/authz/workspace_context.py` provides `resolve_caller_organization()`
- `authorized_workspace_ids()` returns workspace IDs scoped to organization
- ObjectService.search() accepts organization_id parameter
- **However**, many routes query `sh_workspaces` directly using `text()` SQL without org scope

**Risk:** Inconsistent tenant isolation. Routes that use raw SQL via `db.session.execute(text(...))` may not consistently filter by org_id. Manual audit of all raw SQL queries needed.

### Finding 3.2: In-memory registry bypasses tenant isolation (CONFIRMED — MEDIUM)

**Evidence:**
- KernelRuntime._registry dict has NO tenant/org scoping
- UniversalObjects created through pipeline have `tenant_id` field but no enforcement
- Pipeline context passes identity_id but authority for cross-tenant access is never verified

**Risk:** If the pipeline were used more broadly, tenant isolation would be absent at the pipeline level.

---

## 4. API Access

### Finding 4.1: No rate limiting (ARCHITECTURAL WEAKNESS — MEDIUM)

**Evidence:**
- No rate-limiting middleware found in source inspection
- Auth endpoints, API endpoints all lack per-client throttling

**Risk:** Brute force attacks on auth endpoints, API abuse, DoS vulnerability.

### Finding 4.2: No API key / service-to-service auth (CONCERN — MEDIUM)

**Evidence:**
- All authorization relies on Flask session cookies
- No bearer token, API key, or service-to-service authentication mechanism
- Internal services call each other without authentication

**Risk:** If a service is exposed without session middleware, it has no authentication.

---

## 5. Secrets Handling

### Finding 5.1: Credential store exists (CONFIRMED — ADDRESSED)

**Evidence:**
- `app/shunya/infrastructure/credential_store.py` exists with `authorize()` method
- `.env` pattern for configuration
- Test for plaintext credentials: `tests/test_no_plaintext_credentials.py`

**Status:** Secrets handling appears addressed at infrastructure level but full audit of credential storage was not within scope.

---

## 6. Document Permissions

### Finding 6.1: Document access model (CONCERN — LOW)

**Evidence:**
- Documents handled by `app/document_runtime/routes.py`
- No verification of document-level access controls in this session

**Risk:** Document access model needs verification for tenant isolation and per-document permissions.

---

## 7. Integrations

### Finding 7.1: Gmail OAuth integration (CONCERN — MEDIUM)

**Evidence:**
- Gmail OAuth in `app/integration/routes.py` (85 routes in this file)
- OAuth tokens stored in database
- Token refresh mechanism unknown

**Risk:** Stored OAuth tokens are a high-value target. If the database is compromised, all connected email accounts are compromised.

---

## 8. AI Trust Boundaries

### Finding 8.1: AI provider access to user data (CONCERN — MEDIUM)

**Evidence:**
- AI conversation routes pass user context to external AI providers
- No data sanitization or minimization boundary found
- AI provider receives whatever context the calling route provides

**Risk:** User data may be sent to external AI providers without minimization. No explicit trust boundary between SHUNYA data and AI provider.

### Finding 8.2: AI approval model (CONCERN — LOW)

**Evidence:**
- `app/ai/approval_routes.py` handles AI approval workflows
- Approval model not fully verified in this session

**Risk:** Approval model may not be comprehensive for all AI actions.

---

## 9. Audit Trails

### Finding 9.1: No canonical audit trail (CONFIRMED — HIGH)

**Evidence:**
- Pipeline trace is ephemeral (in-memory, lost after request)
- `app/audit/routes.py` exists but scope unknown
- No systematic audit-first pattern found in any route family
- `engagement_logs` table used inconsistently

**Risk:** No tamper-evident log of who did what, when. Compromise cannot be detected, ownership of actions cannot be proven.

### Finding 9.2: No decision records (CONFIRMED — HIGH)

**Evidence:**
- Pipeline has no decision recording step
- Authorization decisions are not recorded
- Object creation decisions are not recorded
- State mutations have no "why" trail

**Risk:** Cannot determine why the system took an action. No evidence for dispute resolution.

---

## 10. External Actions

### Finding 10.1: Automation evaluation runs async (CONCERN — MEDIUM)

**Evidence:**
- `AutomationRuntimeAdapter` runs async via asyncio.run()
- Automation rules could trigger external actions (webhooks, emails)
- No confirmation mechanism for external action completion

**Risk:** Automation could trigger external actions without the caller knowing. No reliable way to confirm external action succeeded.

### Finding 10.2: No external action verification (CONFIRMED — MEDIUM)

**Evidence:**
- External actions (email sending, webhooks, API calls) have no verification step
- No idempotency for external actions
- No compensation/rollback for failed external actions

**Risk:** Failed external actions leave the system in an inconsistent state with no recovery path.

---

## 11. False Success Conditions

### Finding 11.1: Pipeline returns success for non-persisted objects (CONFIRMED — HIGH)

**Evidence:**
- Documented in Pipeline report §2 and Journey 3
- Pipeline returns state="completed" even though objects exist only in memory
- Route handler trusts pipeline result without verification

**Risk:** Caller believes an object was created and persisted when it wasn't. Downstream consumers cannot find the object.

### Finding 11.2: Pipeline signin returns success without full auth (CONFIRMED — HIGH)

**Evidence:**
- Documented in Journey 2
- Pipeline returns success for "sign_in" intent but does NOT verify password or check MFA
- Route handler then does its own authentication, making pipeline stage redundant

**Risk:** Pipeline sign_in stage could be called independently and would confirm identity exists without actually authenticating.

### Finding 11.3: WORKSPACE_UPDATE overwrites projection_id (CONFIRMED — MEDIUM)

**Evidence:**
- Documented in Pipeline report §3
- API response can contain "projection_id": "none" when real projection exists
- Frontend relying on this field receives incorrect data

---

## Summary

### Confirmed vulnerabilities

| ID | Finding | Severity | Path |
|----|---------|----------|------|
| SEC-01 | Authorization at decorator layer only, not at mutation point | HIGH | All mutation routes |
| SEC-02 | Pipeline returns success for non-persisted objects (false completion) | HIGH | founder routes using create_object |
| SEC-03 | Pipeline sign_in does not verify password or MFA | HIGH | Pipeline sign_in intent |
| SEC-04 | No canonical audit trail for any action | HIGH | All routes |
| SEC-05 | No decision records for state mutations | HIGH | All state-changing routes |
| SEC-06 | Parallel signin paths with inconsistent MFA checking | MEDIUM | Founder vs auth routes |
| SEC-07 | Two authorization frameworks with uncertain coverage | MEDIUM | Authz layer |
| SEC-08 | No session revocation mechanism | MEDIUM | Session management |
| SEC-09 | Inconsistent tenant isolation (raw SQL without org scope) | MEDIUM | Many routes |
| SEC-10 | No API rate limiting | MEDIUM | All API endpoints |
| SEC-11 | No external action verification or idempotency | MEDIUM | Automation, integrations |
| SEC-12 | Stored OAuth tokens for integrations | MEDIUM | Gmail integration |
| SEC-13 | AI provider trust boundary not defined | MEDIUM | AI conversation routes |
| SEC-14 | WORKSPACE_UPDATE overwrites projection_id in API response | MEDIUM | Pipeline routes |

### Unverified concerns

| ID | Concern | Requires |
|----|---------|----------|
| SEC-U01 | Email verification token reusability | Source-level inspection of token generation/verification |
| SEC-U02 | Document-level access controls | Inspection of document routes |
| SEC-U03 | Automation rule security boundaries | Inspection of automation trigger/execution |
| SEC-U04 | Credential storage encryption strength | Inspection of credential_store.py |
| SEC-U05 | Database injection via raw SQL | Comprehensive review of all text() queries |
| SEC-U06 | Cross-tenant data access via direct SQL | Review of all db.session.execute() calls for org filtering |
| SEC-U07 | Secret/SSH key exposure in repository | Scan for embedded credentials |
| SEC-U08 | Webhook execution trust | Automation webhook endpoint access control |
| SEC-U09 | Push notification channel security | VAPID key management |
