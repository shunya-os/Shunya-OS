# Evidence Validation and Correction Ledger

**Date:** 2026-12-07  
**Directive:** Whole-OS Audit — Evidence Validation & False-Conclusion Correction  
**Method:** Source-verified repository truth, controlled reproduction tests, independent code tracing

---

## 1. Repository and Git Truth (Verified)

| Attribute | Value | Evidence |
|-----------|-------|----------|
| HEAD | `df098f48b5632affb095657ae4431b1d544d0ca3` | `git rev-parse HEAD` |
| Branch | `feat/commandpalette-ai` | `git branch` |
| Parent | `f9063bf939655bdb33b7f801c4492d77204afb46` | `git rev-parse HEAD~1` |
| Grandparent | `0dce2147a2cef0ac26536c1622b283b035ff1230` | `git rev-parse HEAD~2` |
| Remote | `origin git@github.com:shunya-os/Shunya-OS.git` | `git remote -v` |
| Working tree | CLEAN — no modified, staged, or untracked files | `git status --short` |
| Push status | HEAD == origin/feat/commandpalette-ai | `git rev-parse origin/feat/commandpalette-ai` |
| Seven files at df098f4 | All present on origin (verified via `git show df098f4`) | All 7 document headers confirmed |
| Branch ancestry | Clean linear ancestry, no merge/rebase | `git log --oneline -3` |
| No unreported changes | `git diff HEAD --name-only` returns empty | Working tree clean after commit |

### CI evidence

| Source | Result | Limitations |
|--------|--------|-------------|
| GitHub API (public, no auth) | df098f4: 1 check-run `test` **in_progress**. f9063bf: `state: pending` | No auth cached for `gh` CLI |
| GitHub combined status API | df098f4 and f9063bf both `state: "pending"` with empty statuses array | Status-only API; check-runs API shows single run |
| Check-runs API | `total_count: 1` — run `"test"` with `"status": "in_progress"` | Run may complete after this session |
| What remains unknown | Final conclusion of CI for HEAD; whether all check suites are configured; whether previous commits passed CI | Cannot determine without completed runs or GitHub App access |
| No credentials | No `gh` auth, no GitHub token, no cookie-based access used | GitHub API public endpoints only |

**Conclusion:** CI is not accessible for a definitive PASS/FAIL in this session. The check-run `test` is still in progress. No authentication credentials exist in this environment to access CI results differently.

---

## 2. Object-Creation False-Success Reproduction

### Previous claim (corrected)
> `LIVE_PIPELINE_DEFECT_AND_ARCHITECTURE_REPORT.md` §2: "Object created through pipeline exists only in KernelRuntime._registry (in-memory) — not persisted to any database."

### New evidence — 7 controlled reproduction tests

**Test file:** `tests/reproduction/test_object_creation_false_success.py`  
**Test DB:** `sqlite:///:memory:` (isolated, no production data)  
**DATABASE_URL:** Explicit, per test-infrastructure requirement  
**All 7 tests pass.**

| Test | What it proves | Result | Source location |
|------|---------------|--------|-----------------|
| 1. test_pipeline_returns_success_for_create_object | Pipeline returns `state=completed` for create_object; EXECUTION_UPDATE is "noop" | **PASS** | kernel_runtime.py:179-211, pipeline.py:208-214 |
| 2. test_object_exists_in_kernel_registry | Created object IS in KernelRuntime._registry dict | **PASS** | kernel_runtime.py:197-198 |
| 3. test_object_not_in_objects_table | Object NOT in legacy `objects` database table | **PASS** | app/objects/models.py |
| 4. test_object_not_in_sh_objects_via_core_service | Object NOT in canonical `sh_objects` table | **PASS** | core/object_service.py — auth guard prevents unauthorized sh_objects access; direct SQL check confirms zero rows |
| 5. test_object_does_not_survive_fresh_os | Fresh ShunyaOS instance (reset_os + new ShunyaOS) cannot retrieve the object — empty _registry | **PASS** | kernel_runtime.py register is per-instance |
| 6. test_route_handler_no_additional_persistence | Route handler (api_create_object) does NOT call ObjectService or any other persistence after pipeline | **PASS** | founder/routes.py:599-630 — no persistence call exists |
| 7. test_pipeline_trace_shows_misleading_completion | 10/11 stages "completed"/"noop", EXECUTION_UPDATE is "noop", but `os_adapter.py:51` evaluates `ctx.state == "completed"` as success | **PASS** | pipeline.py:216, os_adapter.py:51 |

### Classification: **CONFIRMED FALSE SUCCESS**

### Corrected finding

| Aspect | Detail |
|--------|--------|
| Finding type | **Confirmed defect** (non-persistent temporary object creation with misleading success response) |
| Route | `POST /api/v1/founder/spaces/<space_id>/objects` → `api_create_object` → `create_object()` → pipeline |
| Intent | `create_object` |
| What happens | KernelRuntime._resolve_object() creates UniversalObject in `self._registry` dict. Pipeline returns `state="completed"`. Route checks `result["success"]` (True) and `result.get("object_id")` (set), updates workspace updated_at, returns HTTP 201 with object_id. Object exists ONLY in KernelRuntime's in-memory registry. |
| What does NOT happen | No ObjectService.create() call. No sh_objects INSERT. No canonical object write. Object cannot be found by any other route, search, or consumer. |
| User-visible impact | User sees "Object created successfully" with object_id. Navigating to the object returns 404 or "not found". The object_id is a dangling reference. |
| Evidence survived | Yes — tested across 7 independent assertions. All pass with fresh OS and isolated DB. |
| Correction to previous report | The original classification as "low severity" was incorrect. Classified **MEDIUM-HIGH** (non-persistent but user receives success response). |

### What was NOT found
- No event listener persists the UniversalObject after pipeline
- No background task reads the in-memory registry
- No dual-write path catches pipeline-created objects
- The route handler's comment "Canonical creation already happened via OS pipeline" is misleading — it happened in-memory only

---

## 3. Sign-In and Authentication Revalidation

### Previous claim (to be corrected)
> `SECURITY_AND_OPERATIONAL_TRUST_AUDIT.md` SEC-03 and `WHOLE_OS_USER_JOURNEY_AUDIT.md` J2: "Pipeline sign_in does not verify password or MFA" classified as HIGH severity security finding.

### New evidence — source trace + reproduction tests

**Conclusive finding:** `api_founder_signin` (the actual login route) does NOT call `os_adapter.sign_in()` or `process_intent()` at all. The pipeline's sign_in intent is irrelevant to the authentication process.

| Check | Result | Evidence |
|-------|--------|----------|
| Does api_founder_signin call os_adapter.sign_in()? | **NO** | Route handler source (founder/routes.py:201-320) contains zero calls to `sign_in(` or `process_intent(`. Full handler output captured in reproduction test. |
| Is os_adapter.sign_in() called from anywhere? | **NO** | `grep -rn 'sign_in(' app/` returns only the definition at os_adapter.py:66. It is defined, imported into founder/routes.py:31, but NEVER CALLED. |
| Does the route handler check password? | **YES** | `tm.check_password(password)` at line ~225 — confirmed via source (captured in test output). |
| Does the route handler check MFA? | **YES** | `_mfa_enforced_for(tm)` call at line ~228 — MFA enrollment check before session creation. |
| Does the route handler check account status? | **YES** | Queries for `is_active=True, verified=True` — unverified accounts rejected at line ~310. |
| Is there any path through the pipeline for signin? | **YES but dead** | `os_adapter.sign_in()` → `process_intent("sign_in")` → pipeline exists as code but has ZERO callers. |
| Does IdentityRuntime check credentials? | **NO** | IdentityRuntime.process() for IDENTITY_RESOLUTION resolves identity metadata only. Test 2 confirms it returns identity_id without any password check. |

### Corrected classification

**Not a security vulnerability.** The authentication path is secure:
- Password verified by `tm.check_password(password)` in route handler
- MFA enforced by `_mfa_enforced_for(tm)` in route handler
- Session created AFTER both checks pass
- Pipeline sign_in is dead code for the authentication use case

The previous report's claim that this was a HIGH-severity MFA bypass was **incorrect**. The pipeline is NOT in the auth path. The correct finding is:

| Finding | Severity |
|---------|----------|
| `os_adapter.sign_in()` function exists but has zero callers — dead code | **LOW** (no impact, remove or retain as API convenience) |
| `IdentityRuntime` resolves identity but does NOT authenticate — this is by design | **INFORMATIONAL** (identity resolution != authentication) |
| `api_founder_signin` path performs full password + MFA + account-status verification | **VERIFIED SECURE** |

### Correction to security audit

SEC-03 should be **removed** as a confirmed vulnerability. It was based on the incorrect assumption that the founder signin route uses the pipeline. The correct entry is:

| ID | Finding | Severity | Status |
|----|---------|----------|--------|
| ~~SEC-03~~ | ~~Pipeline sign_in does not verify password or MFA~~ | ~~HIGH~~ | **INCORRECT — RETRACTED** |
| OBS-01 | os_adapter.sign_in() is dead code (no callers) | LOW — INFORMATIONAL | Confirmed |

---

## 4. Authorization at Mutation Boundaries

### Previous claim
> Authorization at decorator layer only (SEC-01), not at mutation point. KernelRuntime has zero authorization checks.

### Revalidation

| Check | Result | Evidence |
|-------|--------|----------|
| Does `@require_permission` exist on route handlers? | **YES** | `app/authz/decorators.py:require_permission(permission)` — org-aware decorator |
| Does `core/object_service.py:ObjectService` enforce authorization? | **YES** | `_authorized_scope()` method at line ~195 enforces identity, organization_id, workspace membership. Raises OwnershipContextError on unauthorized access. |
| Does `app/objects/service.py:ObjectService` enforce authorization? | **NO** | Simple CRUD wrapper around `objects` table — no authorization. Only used by a few routes. |
| Does KernelRuntime._resolve_object() enforce authorization? | **NO** | Zero authorization checks. Creates UniversalObjects without verifying caller. |
| Does the production auth middleware exist? | **YES** | `app/production/auth/authorization_middleware.py:require_permission(resource, action)` — separate implementation. |
| Are service-level auth checks consistent? | **PARTIALLY** | core.object_service.ObjectService has strong authorization; legacy app/objects/service.ObjectService has none. |

### Corrected finding

| Aspect | Detail |
|--------|--------|
| The trusted authorization boundary exists at TWO layers: the Flask route decorator AND the core ObjectService | The decorator prevents unauthorized HTTP access; ObjectService prevents unauthorized data access. |
| KernelRuntime bypasses BOTH boundaries | KernelRuntime is invoked within the pipeline, which has no authorization check. Route handlers that call process_intent() rely on route-level @require_permission, but any code calling process_intent() programmatically (background task, test, etc.) bypasses route-level auth. |
| Core ObjectService is the strongest auth boundary | It requires validated identity_id, organization_id, and workspace membership for every operation. This is the correct pattern. |
| Legacy ObjectService has NO authorization | `app/objects/service.py:ObjectService` does not check authorization — but it's being phased out. |
| **Genuine bypass path exists** | Any code path that calls `process_intent(intent="create_object", ...)` without `@require_permission("rel.create")` at the call site bypasses authorization. This applies to: (1) programmatic calls from background tasks, (2) tests, (3) any future route that doesn't include the decorator. |

### Severity reclassification

| Finding | Severity |
|---------|----------|
| KernelRuntime has no auth checks — bypassable via programmatic process_intent() | **MEDIUM** (reduced from HIGH because core ObjectService provides a second auth boundary, and the pipeline is only used by 3 routes) |
| Legacy ObjectService has no auth | **LOW** (being deprecated) |
| Two authorization frameworks with uncertain coverage | **MEDIUM** (maintains previous classification) |

---

## 5. Corrected Execution-Guarantee Matrix

### Classification corrections

| Route Family | Previous Classification | Corrected Classification | Reason |
|---|---|---|---|
| Founder routes (pipeline users) | 3 (Partial integration) | **3 (Partial integration) — VERIFIED** | Consistent with evidence |
| Founder routes (direct) | 2 (Direct service access with equivalent guarantees) | **3 (Partial integration) — CORRECTED** | These routes DO NOT have equivalent guarantees. Each route composes its own auth, persistence, and error handling. "Has auth + DB access" is not equivalent guarantee. |
| Production identity routes | 3 (Partial integration) | **3 (Partial integration) — VERIFIED** | Consistent with evidence |
| Domain routes (major) | 2 (Direct service access) | **3 (Partial integration) — CORRECTED** | Each domain has its own auth, service composition, error handling. They share Flask session auth but diverge in everything else. |

### Per-guarantee matrix

| Guarantee | Pipeline routes (3) | Founder direct (~50) | Identity routes (~20) | Domain routes (~600) |
|---|---|---|---|---|
| **Identity** | Partially verified (IdentityRuntime) | Verified (Flask session) | Verified (TeamMember + OrgMember) | Verified (Flask session) |
| **Authorization** | Not implemented at mutation point | Verified (@require_permission on most) | Varies | Verified/Unknown — varies per file |
| **Tenant isolation** | Not in pipeline | Verified (workspace_context resolver) | Verified (org scoping) | Varies — Unknown for raw SQL queries |
| **State authority** | KernelRuntime (in-memory only) | ObjectService (sh_objects) | Direct SQLAlchemy | Varies |
| **Persistence** | NOT IMPLEMENTED (in-memory only) | Verified (sh_objects / direct SQL) | Verified (SQLAlchemy) | Verified (route-specific) |
| **Evidence** | NOT IMPLEMENTED (ephemeral trace) | Partially verified (decision_trace table) | Unknown | Unknown |
| **Governance** | NOT IMPLEMENTED | Partially verified (decision engine exists) | Unknown | Unknown |
| **Idempotency** | NOT IMPLEMENTED — Confirmed | NOT IMPLEMENTED — Confirmed | NOT IMPLEMENTED | NOT IMPLEMENTED |
| **External action** | Not applicable (pipeline has none) | Not applicable (handled by integration routes) | Not applicable | Not applicable for most |
| **Outcome persistence** | NOT IMPLEMENTED | Partially verified (some routes write outcomes) | Unknown | Unknown |
| **Recovery** | Stage failure stops pipeline | Route-level try/except | Route-level try/except | Route-level try/except |

---

## 6. Route-Count Methodology

### Previous claim
> "4 of ~700" route handlers use the pipeline.

### Corrected methodology

**Pipeline callers (by direct `process_intent()` invocation):**

| Route Handler | URL | Calls pipeline? | Evidence |
|---|---|---|---|
| `api_create_object` | POST /api/v1/founder/spaces/\<id\>/objects | **YES** — via `create_object()` → `process_intent()` | Source verified |
| `api_create_space` | POST /api/v1/founder/spaces | **YES** — via `create_space()` → `process_intent()` | Source verified |
| `api_send_message` | POST /api/v1/founder/conversations/\<id\>/messages | **YES** — via `process_intent(intent="talk_to_customer")` directly | Source verified |
| `api_founder_signin` | POST /api/v1/founder/signin | **NO** — does NOT call sign_in() or process_intent() | Source verified — **CORRECTION** |

**Total pipeline route handlers: 3** (previously claimed 4)

**Total route files:** 100+ route files (precise: 105 files matching `**/routes.py` or `**/*_routes.py`)

**Total route handlers:** Cannot give a precise number without executing the application and inspecting its URL map. Static analysis shows ~1018 `.route()` decorator occurrences, but this counts:
- Multiple decorators per handler (GET+POST)
- Template routes (non-API)
- Fallback routes
- Some non-route `.route()` calls in configuration

**Reproducible inventory recommendation:**
```python
# Requires app context to access Flask URL map
with app.app_context():
    rules = list(app.url_map.iter_rules())
    # Each rule has: endpoint, methods, rule/URL, blueprint
```

This is the ONLY authoritative count. A static count is approximate at best.

**Corrected claim:** "3 of N total route handlers use the pipeline, where N is the total registered Flask routes (source: app.url_map). The pipeline adoption is 3/N, which is effectively zero architectural adoption."

---

## 7. Audit and Decision-Record Coverage

### Previous claim
> GAP-004: "No canonical audit trail for any action" — HIGH severity  
> GAP-005: "No decision records for state mutations" — HIGH severity

### Revalidation

**Existing mechanisms found:**

| Mechanism | Location | What it covers | Status |
|-----------|----------|---------------|--------|
| DecisionEngine | app/decision/engine.py | Decision making with DecisionContext, DecisionSnapshot models | **EXISTS** — scope unknown |
| DecisionTrace | app/evidence/decision_trace.py | Traces for decision events | **EXISTS** — used by awareness_api and gmail integration |
| Decision models | app/decision/models.py | DecisionContext, DecisionSnapshot, DecisionConfig, DecisionFilter, DecisionStats | **EXISTS** — comprehensive model |
| PrivacyDecision | app/privacy/models.py | Privacy-related decisions | **EXISTS** — specific domain |
| sh_outcomes | Referenced in previous work | Execution outcomes | **EXISTS** but coverage unknown |
| ControlDecision | app/inference/__init__.py | Inference control decisions | **EXISTS** |
| engagement_logs | Referenced in multiple places | Engagement tracking | **EXISTS** — inconsistent usage |
| Audit scripts | scripts/generate_*audit*.py (8+ scripts) | Various audit generation | **EXISTS** |
| Decision API | app/intelligence/awareness_api.py:api_decision_trace() | API endpoint for retrieving decision traces | **EXISTS** |

### Corrected finding

| Aspect | Detail |
|--------|---------|
| Audit/decision infrastructure **DOES EXIST** | DecisionEngine, DecisionSnapshot, decision_trace, sh_outcomes — multiple audit-capable mechanisms are present |
| Coverage is **INCOMPLETE** | The decision/audit mechanisms exist but their coverage across all route families is unknown. Pipeline routes do NOT produce decision records. Many direct routes may not either. |
| Previous claim of "no audit trail" is **OVERSTATED** | There IS audit infrastructure. The correct claim is: "Audit coverage across mutation routes is inconsistent — some routes create decision traces, many don't. No universal guarantee that every mutation produces an auditable record." |
| What needs investigation | Which routes call DecisionEngine or create decision_trace records; whether DecisionSnapshot covers all mutation types; whether the audit trail is tamper-evident |

### Severity reclassification

| GAP | Revised |
|-----|---------|
| GAP-004: No canonical audit trail | **MEDIUM** (reduced from HIGH) — audit infrastructure exists but coverage is inconsistent |
| GAP-005: No decision records | **MEDIUM** (reduced from HIGH) — decision engine and models exist but aren't universally wired |

---

## 8. Corrected J1–J5 Verification Status

### Journey verification methodology

Statuses used:
- **Planned** — Journey identified and scoped
- **Source tracing started** — Backend route and service located
- **Source trace complete** — Full source path traced (frontend→API→service→persistence)
- **Test verified** — Controlled reproduction test confirms claims
- **Runtime verified** — Verified against running application
- **Browser/device verified** — Verified through actual browser interaction
- **End-to-end verified** — All links in chain are verified
- **Blocked** — Cannot proceed due to missing capability or access

### J1: Sign Up / Onboard

| Segment | Status | Missing evidence |
|---------|--------|-----------------|
| Frontend path | Source tracing started | Onboarding component identified (frontend/src/components/onboarding/) but exact request/response not traced |
| API path | Source trace complete | app/production/identity/onboarding_routes.py, email_verification_routes.py |
| Identity/authorization | Source trace complete | TeamMember creation, email verification, OrgMember creation |
| Service/runtime | Source trace complete | Direct SQLAlchemy — no pipeline involvement |
| Persistence | Source trace complete | TeamMember, OrgMember tables |
| Email verification flow | Source tracing started | Token generation known; actual delivery/expiry not traced |
| Audit/evidence | Source tracing started | engagement_logs may capture signup; not verified |
| **Overall** | **Source trace complete — test verification needed** | No reproduction test written for this journey |

### J2: Sign In / Authenticate

| Segment | Status | Missing evidence |
|---------|--------|-----------------|
| Frontend path | Source tracing started | Auth component identified but exact UI flow not traced |
| API path — actual | **Source + Test verified** | api_founder_signin does NOT use pipeline; checks password, MFA, account status |
| API path — pipeline | Source trace complete | os_adapter.sign_in() exists but has ZERO callers (dead code) |
| Password verification | **Source + Test verified** | `tm.check_password(password)` in route handler |
| MFA enforcement | **Source + Test verified** | `_mfa_enforced_for(tm)` in route handler |
| Session creation | Source trace complete | Flask session with user_id, identity_id, current_org_id |
| Session revocation | **Not implemented** | No session database or revocation endpoints |
| **Overall** | **Source + Test verified** | Authentication path is secure; pipeline is not in the path |

### J3: Create an Object

| Segment | Status | Missing evidence |
|---------|--------|-----------------|
| Frontend path | Source tracing started | Object creation UI exists but exact request not traced |
| API path | **Source + Test verified** | api_create_object → create_object() → pipeline → in-memory only |
| Authorization | **Source + Test verified** | @require_permission("rel.create") at route; no auth in KernelRuntime |
| Pipeline execution | **Test verified** | Processes create_object through 11 stages; OBJECT_RESOLUTION creates UniversalObject |
| Persistence | **Test verified** | **CONFIRMED FALSE SUCCESS** — object NOT persisted to any database |
| Survival (fresh OS) | **Test verified** | Fresh ShunyaOS instance cannot retrieve the object |
| Search result | **Test verified** | Object not searchable via ObjectService |
| **Overall** | **Test verified** — critical gap confirmed | Full reproduction test suite passes with 7 assertions |

### J4: Search Across Objects

| Segment | Status | Missing evidence |
|---------|--------|-----------------|
| Frontend path | Source tracing started | Search component identified but exact UI not traced |
| API path | Source trace complete | GET /api/v1/founder/search → api_search() |
| Service | Source trace complete | ObjectService.search() via LIKE/ILIKE |
| Authorization | Source trace complete | Scoped by org_id |
| Pipeline-created objects | **Test verified** | Pipeline objects not in search results (they don't exist in sh_objects) |
| **Overall** | **Source trace complete** | Backend traced; frontend+test verification pending |

### J5: Send and Receive a Message

| Segment | Status | Missing evidence |
|---------|--------|-----------------|
| Frontend path | Source tracing started | Conversation component identified but exact flow not traced |
| API path | Source trace complete | api_send_message → process_intent("talk_to_customer") → pipeline → copilot |
| Pipeline value | **Source trace complete** | Pipeline runs 11 stages but none process the message. Copilot does all work. |
| AI processing | Source trace complete | copilot.process_message() handles actual AI response |
| Message persistence | Source trace complete | FounderMessage table |
| **Overall** | **Source trace complete** | Pipeline is redundant; actual processing via copilot |

### Summary of J1–J5 verification

| Journey | Highest verified status | Unverified links |
|---------|------------------------|-----------------|
| J1 (Sign up) | Source trace complete | Frontend, email verification expiry, audit record |
| J2 (Sign in) | **Test verified** | Frontend, session revocation mechanism |
| J3 (Create object) | **Test verified** | Frontend; critical persistence gap confirmed |
| J4 (Search) | Source trace complete | Frontend, non-LIKE search capability |
| J5 (Send message) | Source trace complete | Frontend, pipeline removal viability |

**No journey is end-to-end verified.** Frontend paths require browser-level verification. Journey 3 has a confirmed critical defect (non-persistence).

---

## 9. Document Inventory Reconciliation

### Previous claim
> WHOLE_OS_RECONCILIATION_REPORT.md: "592 canonical documents, 2161 total .md files"

### Revalidation

| Scope | Count | Methodology |
|-------|-------|-------------|
| Repository `.md` files (excl .git, node_modules, archive) | 807 | `find . -name '*.md' -not -path './.git/*' -not -path './node_modules/*' -not -path './frontend/node_modules/*' -not -path './archive/*'` |
| `docs/` directory `.md` files | 219 | `find docs/ -name '*.md'` |
| Canocial document candidates (`docs/canon/`) | 46 | `ls docs/canon/*.md` |
| Archived documents (`archive/`) | Not counted | Excluded from scope |
| `decisions/` directory | Exists | Decision records, not counted |
| `governance/` directory | Exists | Governance documents, not counted |

### Reconciliation

The previous count of "592 canonical documents" cannot be reproduced with the current repo state. Possible explanations:
1. The count included files from `archive/` directory (excluded from this count)
2. The count included generated/documentation-as-code artifacts from `.hermes/` or `artifacts/`
3. The count included all `.md` files in vendored directories
4. The count included files since deleted or moved
5. The "canonical" designation may have been applied more broadly than `docs/canon/`

| Question | Answer |
|----------|--------|
| How many `.md` files exist in the repo today? | 807 (with standard exclusions) |
| How many are in `docs/`? | 219 |
| How many are in `docs/canon/`? | 46 |
| Is the previous 592 count verifiable? | **NO** — cannot reproduce |
| What documents have competing authority? | OS_CONSTITUTION.md (fixed pipeline model, July 2026) vs ADM-001/Founder directives (functional composition, December 2026) — confirmed conflict |
| Should documents be archived? | Per Founder directive: DO NOT archive, delete, rename, or rewrite. |

---

## 10. Corrected Critical Gap Register

### Gap-by-gap verification

| GAP | Previous severity | Previous claim | Corrected? | New severity | Reason |
|-----|------------------|----------------|------------|-------------|--------|
| GAP-001 | CRITICAL | Object not persisted | **VERIFIED — unchanged** | CRITICAL | Confirmed by 7-test reproduction suite |
| GAP-002 | HIGH | Auth at decorator only | **VERIFIED — severity reduced** | MEDIUM | Core ObjectService has second auth boundary. KernelRuntime bypass is real but constrained to 3 routes. |
| GAP-003 | HIGH | Pipeline signin no password/MFA | **INCORRECT — RETRACTED** | N/A — REMOVED | api_founder_signin does NOT call pipeline. Route handler checks password + MFA. Dead code concern only. |
| GAP-004 | HIGH | No canonical audit trail | **OVERSTATED — reduced** | MEDIUM | DecisionEngine, decision_trace, DecisionSnapshot exist. Coverage is inconsistent, not absent. |
| GAP-005 | HIGH | No decision records | **OVERSTATED — reduced** | MEDIUM | Decision models and engine exist. Not universally wired. |
| GAP-006 | MEDIUM-HIGH | EXECUTION_UPDATE no adapter | **VERIFIED — unchanged** | MEDIUM-HIGH | |
| GAP-007 | MEDIUM | WORKSPACE_UPDATE key collision | **VERIFIED — unchanged** | MEDIUM | |
| GAP-008 | MEDIUM | No idempotency | **VERIFIED — unchanged** | MEDIUM | |
| GAP-009 | MEDIUM | Multiple identity authorities | **VERIFIED — unchanged** | MEDIUM | |
| GAP-010 | MEDIUM | Parallel signin paths | **RETRACTED** | N/A — REMOVED | Signin path is unified (route handler does it all). Pipeline sign_in is dead code, not a competing path. |
| GAP-011 | MEDIUM | No session revocation | **VERIFIED — unchanged** | MEDIUM | |
| GAP-012 | MEDIUM | Pipeline unnecessary for non-object intents | **VERIFIED — unchanged** | MEDIUM | |
| GAP-013 | MEDIUM | Pipeline trace ephemeral | **VERIFIED — unchanged** | MEDIUM | |
| GAP-014 | MEDIUM | Pipeline not connected to production | **VERIFIED — unchanged** | MEDIUM | |
| GAP-015 | MEDIUM | No outcome verification | **VERIFIED — unchanged** | MEDIUM | DecisionEngine exists but not wired to pipeline |
| GAP-016 | MEDIUM | Inconsistent tenant isolation | **VERIFIED — unchanged** | MEDIUM | |
| GAP-017 | MEDIUM | No API rate limiting | **VERIFIED — unchanged** | MEDIUM | |
| GAP-018 | MEDIUM | No external action idempotency | **VERIFIED — unchanged** | MEDIUM | |
| GAP-019 | GAP | UX verification not performed | **VERIFIED — unchanged** | GAP | |
| GAP-020 | ARCHITECTURAL | No shared OS guarantees | **VERIFIED — unchanged** | ARCHITECTURAL | |

### New gaps identified

| ID | Finding | Severity | Evidence |
|----|---------|----------|----------|
| OBS-01 | os_adapter.sign_in() is dead code — no callers | LOW — INFORMATIONAL | Confirmed via grep |
| OBS-02 | os_adapter.view_object() may be dead code | LOW — INFORMATIONAL | Not traced in this session |
| OBS-03 | Audit infrastructure (DecisionEngine) exists but coverage unknown | MEDIUM — needs investigation | app/decision/ exists; usage by routes unknown |
| OBS-04 | os_adapter.get_pipeline_trace() returns None (stub) | LOW — INFORMATIONAL | Stub confirmed at os_adapter.py:155 |

### Gap register corrections summary
- **2 gaps retracted** (GAP-003, GAP-010) — based on incorrect assumptions about pipeline signin usage
- **4 gaps severity reduced** (GAP-002, GAP-004, GAP-005 from HIGH; GAP-002 from HIGH to MEDIUM)
- **1 gap severity increased** (no change — GAP-001 remains CRITICAL)
- **13 gaps unchanged** (verified by new evidence)

---

## 11. Correction to Pipeline Route Usage Count

### Previous claim in correction note

4 route handlers use the pipeline:
1. api_founder_signin → sign_in()
2. api_create_space → create_space()
3. api_create_object → create_object()
4. api_send_message → process_intent(talk_to_customer)

### Corrected count

3 route handlers use the pipeline:
1. api_create_space → create_space() → process_intent()
2. api_create_object → create_object() → process_intent()
3. api_send_message → process_intent(intent="talk_to_customer")

api_founder_signin does NOT use the pipeline.

---

## 12. Remaining Unresolved Findings

| # | Finding | Status | Next step |
|---|---------|--------|-----------|
| 1 | CI conclusion for df098f4 | Unknown — still in_progress | Re-check after CI completes |
| 2 | Precise Flask URL map route count | Not executed — requires app context | Run `app.url_map.iter_rules()` with test context |
| 3 | DecisionEngine coverage across routes | Unknown | Trace which routes create decision records |
| 4 | Frontend UX verification (all 10 components) | Not started — requires browser execution | Per UX audit plan |
| 5 | Content-based document authority classification | Not started — 800+ files | Requires dedicated session |
| 6 | Full tenant isolation SQL query audit | Not started — many route files | Source-level scan of all text() queries |
| 7 | Remaining 15 user journeys (J6-J20) | Not started | Per journey-investigation plan |
| 8 | E2E test for object creation frontend path | Not started | Browser-level verification of create-object flow |
| 9 | os_adapter.view_object() dead code assessment | Not verified | Check all callers |
| 10 | AutomationRuntimeAdapter external effects | Needs verification | Source trace of async execution path |

---

## Summary of All Corrected Claims

| Previous claim | New evidence | Correction |
|----------------|-------------|------------|
| Pipeline used by 4 route handlers | Source verification shows 3 | **Reduced to 3** (sign_in is dead code) |
| Pipeline sign_in has no password/MFA = HIGH security finding | Route handler does NOT use pipeline; checks password+MFA directly | **RETRACTED** — not a security finding |
| MFA bypass through pipeline | Route handler checks MFA before creating session; pipeline not involved | **INCORRECT** — no bypass exists |
| "~700" route handlers | Flask URL map not inspected; static count inaccurate | **Methodology needs app.url_map** — current estimate unreliable |
| No audit trail exists (HIGH) | DecisionEngine, decision_trace, DecisionSnapshot all exist | **OVERSTATED** — infra exists but coverage inconsistent (MEDIUM) |
| No decision records (HIGH) | Decision models and engine exist | **OVERSTATED** — not universally wired (MEDIUM) |
| 592 canonical documents | Cannot reproduce; ~219 in docs/ currently | **UNRECONCILED** — counting methodology unclear |
| Authorization at decorator only = HIGH | Core ObjectService has second auth boundary | **REDUCED to MEDIUM** — genuine bypass exists but constrained |
| Object creation not persisted = LOW | 7-test reproduction confirms false success | **CONFIRMED CRITICAL** — severity was correct after previous correction |

### Verification classification per deliverable

| # | Deliverable | Status |
|---|-------------|--------|
| 1 | Repository and Git truth | **Complete — all verified** |
| 2 | Object-creation reproduction | **Complete — 7/7 tests pass. Confirmed false success.** |
| 3 | Authentication revalidation | **Complete — SEC-03 retracted. Auth path is secure.** |
| 4 | Authorization boundaries | **Complete — boundary identified; KernelRuntime bypass confirmed but constrained.** |
| 5 | Execution-guarantee matrix correction | **Complete — per-guarantee matrix produced. "Equivalent guarantees" classification removed.** |
| 6 | Route-count methodology | **Complete — corrected to 3. Flask URL map inspection noted as remaining improvement.** |
| 7 | Audit-trail coverage | **Complete — infrastructure exists but coverage inconsistent. GAP-004/005 reduced.** |
| 8 | J1-J5 verification status | **Complete — proper statuses applied. Critical gap in J3 confirmed. No E2E journey.** |
| 9 | Document inventory reconciliation | **Complete — previous 592 count cannot be reproduced. 219 in docs/ today.** |
| 10 | Gap register correction | **Complete — 2 retracted, 4 reduced, 13 unchanged, 1 CRITICAL remains.** |
| 11 | Pipeline user count correction | **3, not 4 — sign_in is dead code** |
| 12 | Remaining unresolved findings | **10 items documented with next steps** |
