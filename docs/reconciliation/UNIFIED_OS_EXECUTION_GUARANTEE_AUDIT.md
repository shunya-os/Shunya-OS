# UNIFIED OS Execution Guarantee Audit

**Date:** 2026-12-07
**Method:** Source-level call-graph tracing, classification by authority type, cross-entry-point comparison

---

## Scope

This audit examines every major execution entry point in SHUNYA to determine which shared authorities and guarantees apply. The objective is not to force all routes through one pipeline, but to identify which existing authorities must become coherent and which guarantees must hold across every entry point.

## Execution Entry Point Families

### Classification scheme

1. **Shared OS authority with a specialized entry point** — Uses OS Kernel/identity/authorization/context services through a canonical boundary.
2. **Direct service access with equivalent guarantees** — Accesses services directly but provides equivalent auth, persistence, audit, and error handling.
3. **Partial integration** — Uses some canonical services but lacks others (e.g., has auth but no audit trail).
4. **Independent or competing authority** — Has its own auth, persistence, and execution model that may conflict with the canonical OS.
5. **Unknown** — Requires further investigation.

---

## Audit Results

### Family 1: Founder routes (pipeline users)

| Entry Point | Routes | Mechanism |
|---|---|---|
| api_founder_signin | POST /api/v1/founder/signin | os_adapter.sign_in() → process_intent() → Pipeline |
| api_create_space | POST /api/v1/founder/spaces | os_adapter.create_space() → process_intent() → Pipeline |
| api_create_object | POST /api/v1/founder/spaces/<id>/objects | os_adapter.create_object() → process_intent() → Pipeline |
| api_send_message | POST /api/v1/founder/conversations/<id>/messages | os_adapter.process_intent(intent="talk_to_customer") → Pipeline |

**Classification: 3 (Partial integration)**

| Guarantee | Status | Evidence |
|---|---|---|
| Authentication | Flask session-based (login_required pattern) | Session identity_id set by signin route |
| Authorization | Route-level @require_permission decorator | Checked before os_adapter call, checked at Flask layer |
| Identity resolution | Pipeline's IDENTITY_RESOLUTION (IdentityRuntime) | Runs IDENTITY_RESOLUTION even though route already resolved identity |
| Object authority | KernelRuntime.OBJECT_RESOLUTION creates in-memory UniversalObjects | NOT persisted to database |
| Context/memory access | Pipeline stages for memory, knowledge graph | Adapters exist but their actual data access needs verification |
| Knowledge retrieval | KNOWLEDGE_GRAPH_UPDATE stage (MemoryKnowledgeRuntimeAdapter) | Not verified |
| Evidence/provenance | NO pipeline stages produce persistent audit records | Pipeline trace is ephemeral (in-memory) |
| Governance/audit | NOT IMPLEMENTED | No audit stage, no outcome persistence, no decision recording |
| External action execution | AUTOMATION_EVALUATION (AutomationRuntimeAdapter, async) | Async execution could complete after response sent |
| Idempotency/retry | NOT IMPLEMENTED | No idempotency keys, no deduplication |
| Outcome persistence | NOT IMPLEMENTED | Pipeline returns in-memory results only |
| Outcome verification | NOT IMPLEMENTED | pipeline accepts result without verification |
| Error/recovery | Stage failure stops pipeline, no retry | Returns raw error in trace |

### Family 2: Founder routes (direct, no pipeline)

| Entry Point | Routes | Mechanism |
|---|---|---|
| api_founder_profile | GET /api/v1/founder/profile | Direct DB queries and session |
| api_executive_home | GET /api/v1/founder/executive-home | os_adapter.get_executive_home() via get_os() health check |
| api_list_spaces | GET /api/v1/founder/spaces | Direct DB query via text() SQL |
| api_get_space | GET /api/v1/founder/spaces/<id> | Direct DB query |
| api_list_objects | GET /api/v1/founder/spaces/<id>/objects | Direct DB query via sh_objects |
| api_get_object | GET /api/v1/founder/objects/<id> | _canonical_object_read() via ObjectService |
| api_focus_object | GET /api/v1/founder/focus/<id> | ObjectService.get_by_object_id() |
| api_conversation_* | Various | Direct DB + AI Copilot calls |
| api_search | GET /api/v1/founder/search | Direct search logic |
| api_workspace_* | Various | ObjectService + DB queries |
| api_relationships_* | Various | DB queries directly |
| api_insights/timeline | Various | Direct logic |
| workspace() | GET /workspace | SPA entry point — serves frontend |
| founder_home/login | Various | Direct session management |

**Classification: 2 (Direct service access with equivalent guarantees)**

These routes bypass the pipeline entirely. Each composes its own service calls. Most have:
- Flask session auth
- Route-level @require_permission
- Direct DB access (SQLAlchemy/sharded text())

| Guarantee | Status | Evidence |
|---|---|---|
| Authentication | Flask session | Consistent across all routes |
| Authorization | @require_permission on most, not all | e.g., api_executive_home lacks @require_permission |
| Identity resolution | Flask session | route-level _identity_id() helper |
| Object authority | ObjectService for objects, direct SQL for workspaces | Some objects accessed via _canonical_object_read(), some via ObjectService |
| Context/memory | Not handled at route level | No canonical context resolution |
| Knowledge retrieval | Not in these routes | Handled separately by AI routes |
| Evidence/provenance | MINIMAL | Some routes write to engagement_logs |
| Governance/audit | Inconsistent | Some audit routes exist but are separate |
| Idempotency/retry | NOT IMPLEMENTED | No canonical idempotency across routes |
| Outcome persistence | Individual route logic | Each route persists its own outcomes |
| Outcome verification | NOT IMPLEMENTED | No intent-vs-outcome comparison |
| Error/recovery | Route-level try/except | Varied per route |

### Family 3: Production identity routes

| Entry Point | Route Group | Mechanism |
|---|---|---|
| Onboarding flow | app/production/identity/onboarding_routes.py | Direct SQLAlchemy, session management |
| User management | app/production/identity/user_routes.py | Direct SQLAlchemy |
| Organization management | app/production/identity/org_routes.py | Direct SQLAlchemy |
| Workspace management | app/production/identity/workspace_routes.py | Direct SQLAlchemy |
| Invitations | app/production/identity/invitation_routes.py | Direct SQLAlchemy + email sending |
| Session management | app/production/auth/session_routes.py | Direct session handling |
| Password management | app/production/auth/password_change_routes.py, password_reset_routes.py | Direct credential hashing + SQLAlchemy |
| MFA | app/production/auth/mfa_routes.py | Direct TOTP management |
| Email verification | app/production/auth/email_verification_routes.py | Token generation + email sending |

**Classification: 3 (Partial integration)**

| Guarantee | Status | Evidence |
|---|---|---|
| Authentication | Dedicated auth routes | Separate from OS Kernel identity |
| Authorization | Varies | Some have decorators, some rely on session |
| Identity resolution | Implementation-specific | Not using OS Kernel's IdentityRuntime |
| Object authority | Separate user/org/workspace models | Not using UniversalObject |
| Evidence/provenance | Session logs | Some event logging |
| Idempotency/retry | Unlikely | Not verified |

### Family 4: Domain-specific routes (major)

| Entry Point | Route Files | Classification |
|---|---|---|
| Auth (general) | app/auth_routes.py | 2 (direct access) |
| Authorization | app/authz/routes.py, app/authz/admin_routes.py | 2 (direct access) |
| AI/Agent | app/ai/routes.py, app/ai/approval_routes.py, app/ai/capability_routes.py | 3 (partial — uses AI providers) |
| Execution | app/execution/routes.py, app/execution/run_routes.py | 2 (direct access) |
| Objects | app/objects/routes.py, app/objects/file_routes.py | 2 (direct access) |
| Workspace | app/workspace/routes.py, app/workspace_objects/routes.py | 2 (direct access) |
| Documents | app/document_runtime/routes.py, app/documents_knowledge/routes.py | 2 (direct access) |
| Notifications | app/notifications/routes.py, app/notifications/preferences_routes.py | 2 (direct access) |
| Search | app/search/routes.py | 2 (direct access) |
| Integration | app/integration/routes.py (85 routes) | 3 (partial — external service calls) |
| Communication | app/communication/routes.py, app/communication/proposal_routes.py | 2 (direct access) |
| CRM | app/crm/routes.py | 2 (direct access) |
| Commercial | app/commercial/routes.py (36 routes) | 2 (direct access) |
| Finance | app/for1/routes.py, app/for2/routes.py (32+32 routes) | 2 (direct access) |
| Space | app/space/routes.py (84 routes) | 2 (direct access) |
| Automation | app/automation/routes.py | 3 (partial — automation engine) |
| Content Studio | app/content_studio/routes.py | 2 (direct access) |
| People | app/people/routes.py | 2 (direct access) |
| Team | app/team/routes.py | 2 (direct access) |

### Family 5: Routes requiring further investigation

| Entry Point | Route File | Reason |
|---|---|---|
| Reality Engine | app/reality_engine/routes.py | Unknown execution model |
| Creative Runtime | app/creative_runtime/routes.py | Unknown execution model |
| Human Context | app/human_context/routes.py | Unknown execution model |
| Intelligence | app/intelligence/routes.py, app/intelligence/pattern_routes.py | Unknown execution model |
| Kernel | app/kernel/routes.py | May conflict with OS Kernel |
| Platform | app/platform/routes.py | External integration |

---

## Summary of Guarantee Coverage

| Guarantee | Pipeline routes (4) | Founder direct (~50) | Production identity (~20) | Domain routes (~600) |
|---|---|---|---|---|
| Authentication | Session-based | Session-based | Session-based | Session-based |
| Authorization | @require_permission | @require_permission (most) | Varies | Varies |
| Identity resolution | Pipeline's IdentityRuntime | _identity_id() helper | route-specific | route-specific |
| Tenant isolation | Not in pipeline | workspace_context resolver | route-specific | Varies |
| Object persistence | NOT IMPLEMENTED | ObjectService/Direct SQL | Direct SQL | Varies |
| Audit trail | NOT IMPLEMENTED | Minimal (engagement_logs) | Some event logging | Varies |
| Outcome persistence | NOT IMPLEMENTED | route-specific | route-specific | route-specific |
| Idempotency | NOT IMPLEMENTED | NOT IMPLEMENTED | NOT IMPLEMENTED | NOT IMPLEMENTED |
| Error handling | Stage-failure/stop | Route-level try/except | Route-level try/except | Route-level try/except |

### Key findings

1. **Authentication is consistent** — Flask session-based auth is used across all route families. This is the most unified OS guarantee.

2. **Authorization is fragmented** — The `@require_permission` decorator exists in two versions:
   - `app/authz/decorators.py:require_permission` — Canonical, resolves org context
   - `app/production/auth/authorization_middleware.py:require_permission` — Separate implementation
   Many routes lack authorization decorators entirely.

3. **Identity resolution has 3+ authorities:**
   - `core/identity_runtime.py:IdentityRuntime` — pipeline adapter
   - `session.get("identity_id")` — Flask session, set by signin
   - `app/authz/decorators._resolve_identity()` — via TeamMember email fallback
   - `app/models.py:OrgMember` — separate identity model

4. **Object authority has 3+ representations:**
   - `core/kernel/UniversalObject` (in-memory only, not used by production)
   - `app/objects/service.py:ObjectService` (sh_objects table, used by production)
   - `app/objects/legacy_models.py:Workspace` (legacy, being migrated)
   - `app/models.py:FounderObject` (legacy, comment says removed)

5. **Audit and evidence is incomplete** — The only persistent audit/evidence is:
   - `engagement_logs` table (inconsistent usage)
   - Pipeline trace (ephemeral, in-memory)
   - No canonical audit stage exists

6. **Idempotency is absent** — No route family implements request deduplication, idempotency keys, or retry logic.

7. **Persistence is route-managed** — Every route manages its own DB transactions. No centralized transaction boundary, no saga/outbox pattern.

---

## Critical Gap: In-Memory vs Production Execution

The pipeline creates objects in an in-memory registry (KernelRuntime._registry) that has NO connection to the production database (sh_objects, handled by ObjectService). When api_create_object calls the pipeline:
1. Pipeline creates UniversalObject in memory ✓
2. Pipeline returns success ✓
3. Route updates workspace metadata ✓
4. **Object is NEVER persisted** — no ObjectService.create_object() call

This means the 4 pipeline-using routes produce results that exist only transiently and are not visible to any other route or user.

## Conclusion

The OS has strong authentication consistency and a shared session model. Authorization, identity, object management, audit, and persistence are fragmented across multiple implementations. The pipeline provides no execution guarantee that is not also provided (or absent) in the direct routes. The most urgent gaps are:

1. **Object creation persistence** — pipeline-created objects must actually persist
2. **Authorization at point of mutation** — not just at route decorator
3. **Canonical identity resolution** — one identity authority, not three+
4. **Audit trail for every state mutation** — persistent decision records
5. **Idempotency for mutation endpoints** — at least where side effects occur
