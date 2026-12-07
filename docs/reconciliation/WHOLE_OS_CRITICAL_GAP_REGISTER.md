# SHUNYA Whole-OS Critical Gap Register

**Date:** 2026-12-07
**Method:** Consolidated from pipeline audit, execution guarantee audit, user journey audit (first 5/20), security audit, and UX audit.

---

## Gap Register

### GAP-001: Pipeline creates objects without persistence (CRITICAL)

| Field | Value |
|-------|-------|
| ID | GAP-001 |
| Title | Object created through pipeline is never persisted to database |
| Evidence | KernelRuntime._resolve_object() creates UniversalObject in _registry dict (in-memory). No ObjectService.create_object() call in route handler or pipeline. |
| Severity | **CRITICAL** |
| Affected journeys | J3 (Create an object), any journey using create_object intent |
| Source | core/kernel_runtime.py:179-211, app/founder/routes.py:599-630 |
| Dependencies | GAP-002 (no authorization at mutation point) |
| Proposed resolution | ObjectService.create_object() call after pipeline returns, or replace pipeline with direct ObjectService call |
| Acceptance conditions | Object appears in sh_objects table, is searchable, is retrievable by ObjectService |
| Status | CONFIRMED — UNRESOLVED |

### GAP-002: Authorization at decorator layer only, not at mutation point (HIGH)

| Field | Value |
|-------|-------|
| ID | GAP-002 |
| Title | Authorization checked at Flask route decorator, not at domain mutation layer |
| Evidence | KernelRuntime._resolve_object() has zero authorization checks. Only route-level @require_permission exists. Any code calling process_intent() programmatically bypasses authorization. |
| Severity | **HIGH** |
| Affected journeys | J2 (Sign in), J3 (Create object), J5 (Send message) — all pipeline routes |
| Source | core/kernel_runtime.py, app/authz/decorators.py |
| Dependencies | None |
| Proposed resolution | Authorization check at each mutation point, not just route decorator |
| Acceptance conditions | process_intent() called from any source enforces authorization |
| Status | CONFIRMED — UNRESOLVED |

### GAP-003: Pipeline sign_in does not verify password or MFA (HIGH)

| Field | Value |
|-------|-------|
| ID | GAP-003 |
| Title | Pipeline sign_in intent resolves identity but does not verify credentials |
| Evidence | Pipeline IDENTITY_RESOLUTION stage only checks identity exists. Password hash verification and MFA checks happen outside the pipeline in the route handler. |
| Severity | **HIGH** |
| Affected journeys | J2 (Sign in) |
| Source | app/founder/routes.py:201-220, core/identity_runtime.py |
| Dependencies | None |
| Proposed resolution | Either move authentication into the pipeline stage or remove the sign_in intent from the pipeline |
| Acceptance conditions | sign_in intent verifies password OR pipeline not used for sign_in |
| Status | CONFIRMED — UNRESOLVED |

### GAP-004: No canonical audit trail for any user action (HIGH)

| Field | Value |
|-------|-------|
| ID | GAP-004 |
| Title | No persistent audit trail for state mutations |
| Evidence | Pipeline trace is ephemeral (in-memory). No audit-first pattern in any route family. engagement_logs used inconsistently. audit/routes.py exists but scope unknown. |
| Severity | **HIGH** |
| Affected journeys | ALL |
| Source | Pipeline, all route files |
| Dependencies | None |
| Proposed resolution | Audit-first pattern: every state mutation creates a persistent audit record before executing |
| Acceptance conditions | Every mutation endpoint creates a verifiable audit record |
| Status | CONFIRMED — UNRESOLVED |

### GAP-005: No decision records for state mutations (HIGH)

| Field | Value |
|-------|-------|
| ID | GAP-005 |
| Title | No "why" record for any state mutation |
| Evidence | No decision recording in pipeline or any route family. Authorization decisions not recorded. Object creation decisions not recorded. |
| Severity | **HIGH** |
| Affected journeys | ALL |
| Source | All mutation endpoints |
| Dependencies | GAP-004 |
| Proposed resolution | Decision records created for every authorization decision and state mutation |
| Acceptance conditions | Each mutation has a decision record with intent, actor, authority, timestamp |
| Status | CONFIRMED — UNRESOLVED |

### GAP-006: EXECUTION_UPDATE stage has no adapters (MEDIUM-HIGH)

| Field | Value |
|-------|-------|
| ID | GAP-006 |
| Title | Pipeline execution stage has no registered adapters; execution happens in OBJECT_RESOLUTION |
| Evidence | EXECUTION_UPDATE maps to zero adapters in core/os.py bootstrap. OBJECT_RESOLUTION (KernelRuntime) creates objects instead. |
| Severity | **MEDIUM-HIGH** |
| Affected journeys | J3 (Create an object) |
| Source | core/os.py:78-134, core/kernel_runtime.py:179-211 |
| Dependencies | GAP-001 |
| Proposed resolution | Register execution adapter(s) for EXECUTION_UPDATE OR move object creation from OBJECT_RESOLUTION to EXECUTION_UPDATE |
| Acceptance conditions | Execution happens in execution stage, not resolution stage |
| Status | CONFIRMED — UNRESOLVED |

### GAP-007: WORKSPACE_UPDATE dual-handler key collision (MEDIUM)

| Field | Value |
|-------|-------|
| ID | GAP-007 |
| Title | Two adapters in WORKSPACE_UPDATE stage overwrite projection_id in merged result |
| Evidence | ProjectionRuntimeAdapter sets projection_id. WorkspaceRuntimeAdapter overwrites it with "none" default. Merged result propagates to API response. |
| Severity | **MEDIUM** |
| Affected journeys | J3 (Create an object), any pipeline route |
| Source | core/runtime_pipeline/pipeline.py:239-248, adapters.py, projection_adapter.py |
| Dependencies | None |
| Proposed resolution | Resolve key collision — avoid overlapping keys or use namespaced results |
| Acceptance conditions | projection_id in API response is correct when projection exists |
| Status | CONFIRMED — UNRESOLVED |

### GAP-008: No idempotency for mutation endpoints (MEDIUM)

| Field | Value |
|-------|-------|
| ID | GAP-008 |
| Title | No endpoint has request deduplication or idempotency keys |
| Evidence | Pipeline creates new object_id per call. No idempotency key anywhere in pipeline or route code. |
| Severity | **MEDIUM** |
| Affected journeys | ALL mutation journeys |
| Source | All mutation endpoints |
| Dependencies | None |
| Proposed resolution | Idempotency key support for all mutation endpoints |
| Acceptance conditions | Duplicate requests with same idempotency key produce exactly one mutation |
| Status | CONFIRMED — UNRESOLVED |

### GAP-009: Multiple identity authorities (MEDIUM)

| Field | Value |
|-------|-------|
| ID | GAP-009 |
| Title | Three+ parallel identity resolution mechanisms |
| Evidence | IdentityRuntime (pipeline), Flask session.get("identity_id"), _resolve_identity() via TeamMember email, OrgMember model |
| Severity | **MEDIUM** |
| Affected journeys | ALL |
| Source | core/identity_runtime.py, app/authz/decorators.py:_resolve_identity(), app/models.py |
| Dependencies | None |
| Proposed resolution | Single canonical identity authority, all other paths delegate to it |
| Acceptance conditions | All routes use the same identity resolution path |
| Status | CONFIRMED — UNRESOLVED |

### GAP-010: Parallel signin paths with inconsistent MFA checking (MEDIUM)

| Field | Value |
|-------|-------|
| ID | GAP-010 |
| Title | Two signin paths exist; pipeline path does not check MFA |
| Evidence | Founder signin (pipeline) and direct auth routes have different MFA behavior |
| Severity | **MEDIUM** |
| Affected journeys | J2 (Sign in) |
| Source | app/founder/routes.py:201-220, app/auth_routes.py |
| Dependencies | GAP-003 |
| Proposed resolution | Unify signin paths or disable pipeline signin |
| Acceptance conditions | All signins enforce the same security policies |
| Status | CONFIRMED — UNRESOLVED |

### GAP-011: No session revocation mechanism (MEDIUM)

| Field | Value |
|-------|-------|
| ID | GAP-011 |
| Title | No way to revoke a session once created |
| Evidence | Flask session is cookie-based. No session database or revocation endpoints found. |
| Severity | **MEDIUM** |
| Affected journeys | J1 (Sign up), J2 (Sign in) |
| Source | app/auth_routes.py, session management |
| Dependencies | None |
| Proposed resolution | Session database with revocation capability |
| Acceptance conditions | Admin can revoke any session; user can revoke their own sessions |
| Status | CONFIRMED — UNRESOLVED |

### GAP-012: Pipeline runs unnecessarily for non-object intents (MEDIUM)

| Field | Value |
|-------|-------|
| ID | GAP-012 |
| Title | Pipeline runs 11 stages even when intents don't need them |
| Evidence | J5 (talk_to_customer) pipeline runs all stages but all are noop; actual processing happens after pipeline in route handler. J2 (sign_in) pipeline runs but auth happens outside. |
| Severity | **MEDIUM** |
| Affected journeys | J2, J5 |
| Source | Pipeline execution, route handlers |
| Dependencies | None |
| Proposed resolution | Route-specific execution compositions, not fixed 11-stage pipeline |
| Acceptance conditions | Routes compose only the execution they need |
| Status | CONFIRMED — UNRESOLVED |

### GAP-013: Pipeline trace ephemeral (MEDIUM)

| Field | Value |
|-------|-------|
| ID | GAP-013 |
| Title | Pipeline execution trace exists only in memory |
| Evidence | PipelineContext trace is not persisted. get_pipeline_trace() returns None (stub). |
| Severity | **MEDIUM** |
| Affected journeys | ALL pipeline routes |
| Source | app/adapters/os_adapter.py:get_pipeline_trace() (returns None stub), pipeline.py |
| Dependencies | GAP-004 |
| Proposed resolution | Persist pipeline traces to audit store |
| Acceptance conditions | Pipeline traces retrievable after request completes |
| Status | CONFIRMED — UNRESOLVED |

### GAP-014: Pipeline not connected to production persistence (MEDIUM)

| Field | Value |
|-------|-------|
| ID | GAP-014 |
| Title | Pipeline uses in-memory KernelRuntime._registry, not production ObjectService |
| Evidence | KernelRuntime maintains its own in-memory _registry dict. No connection to sh_objects table or ObjectService. |
| Severity | **MEDIUM** |
| Affected journeys | J3 |
| Source | core/kernel_runtime.py, app/objects/service.py |
| Dependencies | GAP-001 |
| Proposed resolution | Wire KernelRuntime to ObjectService for persistence |
| Acceptance conditions | Pipeline-created objects appear in sh_objects table |
| Status | CONFIRMED — UNRESOLVED |

### GAP-015: No outcome verification (MEDIUM)

| Field | Value |
|-------|-------|
| ID | GAP-015 |
| Title | Pipeline and routes do not compare intent vs actual outcome |
| Evidence | No verification step in pipeline or any route family |
| Severity | **MEDIUM** |
| Affected journeys | ALL |
| Source | All routes |
| Dependencies | None |
| Proposed resolution | Outcome verification step for every mutation — compare intent with actual result |
| Acceptance conditions | Each mutation endpoint can confirm its expected outcome was achieved |
| Status | CONFIRMED — UNRESOLVED |

### GAP-016: Inconsistent tenant isolation via raw SQL (MEDIUM)

| Field | Value |
|-------|-------|
| ID | GAP-016 |
| Title | Many routes use raw SQL without consistent org scoping |
| Evidence | Multiple routes use db.session.execute(text(...)). Org scoping via authorized_workspace_ids() exists but not universally applied. |
| Severity | **MEDIUM** |
| Affected journeys | ALL |
| Source | Multiple route files |
| Dependencies | None |
| Proposed resolution | Audit all raw SQL for org scoping; create query builder that enforces tenant isolation |
| Acceptance conditions | Every database query respects org boundaries |
| Status | CONFIRMED — UNRESOLVED |

### GAP-017: No API rate limiting (MEDIUM)

| Field | Value |
|-------|-------|
| ID | GAP-017 |
| Title | No rate limiting on any API endpoint |
| Evidence | No rate-limiting middleware in source |
| Severity | **MEDIUM** |
| Affected journeys | ALL |
| Source | All API endpoints |
| Dependencies | None |
| Proposed resolution | Rate limiting on auth endpoints (burst) and API endpoints (sustained) |
| Acceptance conditions | Brute force and DoS attacks mitigated |
| Status | CONFIRMED — UNRESOLVED |

### GAP-018: No external action verification or idempotency (MEDIUM)

| Field | Value |
|-------|-------|
| ID | GAP-018 |
| Title | External actions (email, webhooks, API calls) not verified or idempotent |
| Evidence | No verification step for external actions. No idempotency keys. No compensation for failures. |
| Severity | **MEDIUM** |
| Affected journeys | Integration, automation, notification journeys |
| Source | app/integration/, app/automation/ |
| Dependencies | GAP-008 |
| Proposed resolution | External action idempotency and verification for all integration points |
| Acceptance conditions | External actions are verifiably completed; duplicates are prevented |
| Status | CONFIDENT — UNRESOLVED |

### GAP-019: UX visual verification not performed (GAP)

| Field | Value |
|-------|-------|
| ID | GAP-019 |
| Title | No browser-level visual or device-native UX verification |
| Evidence | UX audit (DEVICE_NATIVE_UX_AND_VISUAL_AUDIT.md) establishes infrastructure but makes NO claims about visual quality |
| Severity | **GAP** |
| Affected journeys | ALL (visual quality) |
| Source | Frontend source |
| Dependencies | Browser execution capability |
| Proposed resolution | 10-component browser verification per recommended order in UX audit |
| Acceptance conditions | All critical components verified at 4 viewport sizes with accessibility checks |
| Status | GAP — NOT STARTED |

### GAP-020: No canonical execution guarantees across route families (ARCHITECTURAL)

| Field | Value |
|-------|-------|
| ID | GAP-020 |
| Title | No shared OS guarantees apply consistently across all route families |
| Evidence | UNIFIED_OS_EXECUTION_GUARANTEE_AUDIT.md shows fragmented identity, authorization, persistence, and audit. Only authentication (Flask session) is consistent. |
| Severity | **ARCHITECTURAL** |
| Affected journeys | ALL |
| Source | All route files |
| Dependencies | Multiple (GAP-004, GAP-005, GAP-008, GAP-009, GAP-015) |
| Proposed resolution | Identify which OS guarantees must be universal (auth, audit, identity, idempotency) and implement them in a shared layer |
| Acceptance conditions | Every route family demonstrates equivalent guarantees for auth, audit, identity, idempotency, outcome persistence |
| Status | CONFIRMED — UNRESOLVED |

---

## Gap Register Summary

### By severity

| Severity | Count | Gap IDs |
|----------|-------|---------|
| CRITICAL | 1 | GAP-001 |
| HIGH | 4 | GAP-002, GAP-003, GAP-004, GAP-005 |
| MEDIUM-HIGH | 1 | GAP-006 |
| MEDIUM | 12 | GAP-007, GAP-008, GAP-009, GAP-010, GAP-011, GAP-012, GAP-013, GAP-014, GAP-015, GAP-016, GAP-017, GAP-018 |
| GAP (not verified) | 1 | GAP-019 |
| ARCHITECTURAL | 1 | GAP-020 |

**Total: 20 gaps** (not counting unverified concerns)

### By affected journey

| Journey | Gaps |
|---------|------|
| J1 (Sign up) | GAP-004, GAP-005, GAP-009, GAP-011, GAP-019, GAP-020 |
| J2 (Sign in) | GAP-003, GAP-004, GAP-005, GAP-009, GAP-010, GAP-011, GAP-012, GAP-019, GAP-020 |
| J3 (Create object) | GAP-001, GAP-002, GAP-004, GAP-005, GAP-006, GAP-007, GAP-008, GAP-014, GAP-015, GAP-019, GAP-020 |
| J4 (Search) | GAP-016, GAP-019, GAP-020 |
| J5 (Send message) | GAP-002, GAP-004, GAP-005, GAP-008, GAP-012, GAP-015, GAP-019, GAP-020 |

---

## Next Session: Bounded Work Package

### Priority order

1. **Pipeline persistence fix** (GAP-001, GAP-006, GAP-014) — Wire pipeline object creation to ObjectService or remove pipeline for create_object
2. **Authorization at mutation point** (GAP-002) — Authorization checks inside KernelRuntime/process_intent
3. **Audit trail** (GAP-004, GAP-005, GAP-013) — First persistent audit records
4. **Signin path unification** (GAP-003, GAP-010) — One secure signin
5. **Identity convergence** (GAP-009) — Canonical identity authority
6. **Remaining 15 user journeys** — Continue audit to J20
7. **Browser UX verification** (GAP-019) — Visual and device-native testing
8. **Tenant isolation audit** (GAP-016) — Comprehensive review of all SQL queries
9. **Rate limiting** (GAP-017)
10. **External action idempotency** (GAP-018)

### Files modified in this session

- docs/reconciliation/REPOSITORY_TRUTH_VERIFICATION.md (updated for f9063bf)
- docs/reconciliation/LIVE_PIPELINE_DEFECT_AND_ARCHITECTURE_REPORT.md (corrected severity, route count, OBJECT_RESOLUTION analysis)
- docs/reconciliation/UNIFIED_OS_EXECUTION_GUARANTEE_AUDIT.md (NEW)
- docs/reconciliation/WHOLE_OS_USER_JOURNEY_AUDIT.md (NEW — first 5 journeys)
- docs/reconciliation/SECURITY_AND_OPERATIONAL_TRUST_AUDIT.md (NEW)
- docs/reconciliation/DEVICE_NATIVE_UX_AND_VISUAL_AUDIT.md (NEW)
- docs/reconciliation/WHOLE_OS_CRITICAL_GAP_REGISTER.md (NEW)

### Unresolved questions

1. What is the exact CI status for f9063bf? — Needs GitHub API query, deferred as not required for documentation
2. What do the MemoryKnowledgeRuntimeAdapter, PlanningRuntimeAdapter, and AutomationRuntimeAdapter actually do? — Pipeline mutation assessment needs completion
3. What is the state of frontend Storybook stories? — Stories are the primary visual verification vehicle
4. How many documents have authority conflicts between OS Constitution (fixed pipeline) and ADM-001 (functional composition)? — Partial assessment done; full content-based classification remains
5. What is the precise count of route handlers across all ~100 route files? — Estimated ~700, but exact count needs programmatic counting
6. Does the PipelineContext's state == "completed" bifurcate the route handler logic anywhere? — Only checked in os_adapter.py but may have broader usage

### Implementation restriction note

Per Founder Directive, this session is investigation and documentation only. No production behavior has been changed. The directive states: "Do not rewrite or reset history. Do not replace RuntimePipeline. Do not create a replacement Kernel orchestrator. Do not migrate production execution. Do not change production behaviour. Do not delete or archive existing code."
