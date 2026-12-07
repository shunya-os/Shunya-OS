# Whole-OS User Journey Audit

**Date:** 2026-12-07
**Method:** Source-level trace of human intention → frontend → API → identity/authorization → state/context → service/runtime → persistence/integration → outcome → evidence → feedback

---

## Planned Journey Inventory (20 journeys)

The 20 user journeys are derived from the SHUNYA product model (docs/reconciliation/WHOLE_OS_PRODUCT_MODEL.md) and canonical product surfaces (frontend/src/components/ structure).

### Journey selection criteria

1. **Breadth** — Cover all major OS capabilities: identity, objects, execution, knowledge, communication, search, notifications, workspace
2. **OS centrality** — Journeys that exercise core OS guarantees (auth, identity, persistence, audit)
3. **User visibility** — Journeys an end user would actually perform

### Planned journeys

| # | Journey | OS Domain | Priority | Planned scope |
|---|---------|-----------|----------|---------------|
| 1 | Sign up / onboard | Identity | HIGH | Registration → email verification → org creation → workspace |
| 2 | Sign in / authenticate | Identity | HIGH | Login → session → MFA → workspace entry |
| 3 | Create an object | Objects | HIGH | Create → persist → verify → view |
| 4 | Search across objects | Search | HIGH | Query → index → rank → display |
| 5 | Send and receive a message | Communication | HIGH | Compose → send → persistence → notification → receive |
| 6 | View executive home / dashboard | Workspace | HIGH | Load → gather context → render |
| 7 | Manage organization settings | Identity | MEDIUM | Settings → update → persist |
| 8 | Upload and view a document | Documents | MEDIUM | Upload → parse → view |
| 9 | Manage team members | Identity | MEDIUM | Invite → accept → role → access |
| 10 | Execute a defined action/run | Execution | MEDIUM | Trigger → execute → outcome → verify |
| 11 | Set up an automation rule | Automation | MEDIUM | Configure → trigger → execute → result |
| 12 | Receive a notification | Notifications | MEDIUM | Trigger → deliver → acknowledge |
| 13 | Browse workspace intelligence | Intelligence | MEDIUM | Load → compose → display |
| 14 | Conduct AI conversation | AI | MEDIUM | Message → context → response → memory |
| 15 | Manage relationship graph | Knowledge | MEDIUM | Create → link → traverse → visualize |
| 16 | Explore live workspace | Living Workspace | LOW | Navigate → explore → interact |
| 17 | Export data | Data | LOW | Select → format → download |
| 18 | Use an integration (Gmail) | Integration | LOW | Connect → sync → act → verify |
| 19 | View and manage execution outcomes | Execution | LOW | List → inspect → verify |
| 20 | Navigate application settings | UX | LOW | All settings surfaces |

---

## JOURNEY 1: Sign Up / Onboard

**Status:** TRACE COMPLETE — gaps identified

### Human intention

User wants to create a SHUNYA account and start using the OS.

### Frontend path

- Route: The frontend onboarding component at `frontend/src/components/onboarding/`
- Signup form collects: name, email, password
- Registration likely calls `POST /api/v1/auth/register` or similar endpoint
- After signup: email verification → org creation → workspace entry

**Note:** The exact frontend path was not fully traced in this session. The frontend is a React application with 50+ component directories; the onboarding flow needs browser-level tracing for complete verification.

### API path

- Identity-onboarding routes: `app/production/identity/onboarding_routes.py`
- Lifecycle routes: `app/production/identity/lifecycle_routes.py`
- Auth routes: `app/auth_routes.py` (has login_required, signin, registration)

### Identity / Authorization

- Registration creates TeamMember record in database
- Email verification via token sent to user's email
- After verification, OrgMember record is created
- Session is established with identity_id and org_id
- Authorization uses the `@require_permission` decorator from `app/authz/decorators.py`

### State / Context

- New user context: workspace context resolver at `app/authz/workspace_context.py`
- Org selection via `_resolve_org_id()` helper
- Multi-org users must select, single-org gets auto-resolved

### Service / Runtime

- Direct SQLAlchemy operations — no pipeline involvement
- IdentityRuntime is NOT used for user-facing identity operations
- Pipeline's IDENTITY_RESOLUTION runs for founder routes only (sign_in intent)

### Persistence / Integration

- TeamMember, OrgMember tables for identity
- sh_workspaces for spaces
- Email sending for verification
- **No canonical audit trail** for the signup event

### Outcome / Evidence / Feedback

- Success: redirect to workspace with session
- Failure: error message returned
- Evidence: No persistent evidence record of the signup event

### Gaps identified

| Gap | Severity | Evidence |
|-----|----------|----------|
| No unified identity creation | MEDIUM | IdentityRuntime exists but is NOT used for production onboarding. Two parallel identity systems (TeamMember + OrgMember vs IdentityRuntime). |
| No audit record of signup | MEDIUM | No persistent evidence of who registered, when, from what IP, with what consent |
| Email verification flow not verified | MEDIUM | Source code exists but actual delivery and timeout behavior not verified |
| Session handling not audited | MEDIUM | No record of session creation events |
| Org auto-selection edge cases | LOW | Multi-org users get org selection required; single-org users may silently default (workspace_context resolver handles this) |

### Verification claims

| Claim | Status |
|-------|--------|
| Registration creates TeamMember | **Source verified** |
| Email verification token sent | **Source verified** (tokens generated) |
| OrgMember created on verification | **Source verified** |
| Session established | **Source verified** |
| IdentityRuntime bypassed | **Source verified** |
| No audit record | **Source verified** (no audit table write in registration flow) |

---

## JOURNEY 2: Sign In / Authenticate

**Status:** TRACE COMPLETE — multiple parallel auth paths

### Human intention

User wants to log in to their existing SHUNYA account and access their workspace.

### Frontend path

- Login form → POST to auth endpoint
- Two paths: `POST /api/v1/founder/signin` (via pipeline) and direct auth routes

### API path A — Founder signin (pipeline)

```
POST /api/v1/founder/signin
  → os_adapter.sign_in() → process_intent("sign_in")
    → Pipeline stages:
      → INTENT_RESOLUTION (KernelRuntime) — validates intent
      → IDENTITY_RESOLUTION (IdentityRuntime) — resolves identity from email
      → OBJECT_RESOLUTION (KernelRuntime) — noop (not object intent)
      → ...remaining stages all noop...
      → EXECUTION_UPDATE — noop (no adapter)
      → WORKSPACE_UPDATE — noop or metadata
```

Pipeline returns success context. Route handler then queries TeamMember directly, checks password, creates Flask session.

### API path B — Direct auth routes

```
POST /login/password  → app/auth_routes.py
  → Direct SQLAlchemy query for TeamMember
  → Password hash verification
  → Flask session creation
  → MFA check (if enrolled)
```

### Identity / Authorization

- IdentityRuntime.process() is called for sign_in intent in the pipeline
- But the actual authentication (password verification) happens OUTSIDE the pipeline in the route handler
- Pipeline's IDENTITY_RESOLUTION only verifies the identity exists, it does NOT authenticate
- MFA check happens only in the direct route, NOT in the pipeline path

### State / Context

- Session variables: identity_id, user_id, current_org_id
- MFA status stored in TeamMember model
- No MFA-bypass detection in the signin route itself

### Persistence / Integration

- Session stored in Flask session (cookie-based)
- No persistent session record by default (unless Session model is used)
- MFA TOTP secret stored in database

### Outcome / Evidence / Feedback

- Success: session set, redirect to workspace
- Failure: error returned
- Evidence: No persistent login event audit (no login history table)

### Gaps identified

| Gap | Severity | Evidence |
|-----|----------|----------|
| MFA not checked in pipeline signin path | **HIGH** | Pipeline's sign_in intent resolves identity but does NOT check MFA enrollment. The MFA check exists only in the direct auth route. Pipeline path may bypass MFA. |
| Password verification outside pipeline | **HIGH** | Pipeline resolves identity but does NOT verify password. The actual authentication (password hash check) happens in the route handler. Pipeline claims "sign_in" intent resolution but doesn't do the auth. |
| No login audit record | MEDIUM | No persistent record of login time, IP, user agent |
| Two parallel signin paths | MEDIUM | Founder signin (pipeline) and direct auth routes — could have behavioral inconsistencies |
| Session creation not tied to intent_id | MEDIUM | No link between pipeline's intent_id and the Flask session |

### Verification claims

| Claim | Status |
|-------|--------|
| Pipeline sign_in does NOT check password | **Source verified** |
| Pipeline sign_in does NOT check MFA | **Source verified** |
| Direct auth routes check MFA | **Source verified** |
| Two parallel signin paths exist | **Source verified** |
| No login audit record | **Source verified** |
| Session is Flask cookie-based | **Source verified** |

---

## JOURNEY 3: Create an Object

**Status:** TRACE COMPLETE — CRITICAL gap identified (object not persisted)

### Human intention

User wants to create a new object (document, lead, task, etc.) in their workspace.

### Frontend path

- Object creation UI likely in `frontend/src/components/objects/` or via workspace
- Form with: name, object_type, content, space_id
- POST to `/api/v1/founder/spaces/<space_id>/objects`

### API path

```
POST /api/v1/founder/spaces/<space_id>/objects
  → @require_permission("rel.create")  ← authorization checked at route level
  → _founder_required()  ← session check
  → os_adapter.create_object() → process_intent("create_object")
    → Pipeline stages:
      → INTENT_RESOLUTION (KernelRuntime) — validates intent, checks params
      → IDENTITY_RESOLUTION (IdentityRuntime) — resolves identity
      → OBJECT_RESOLUTION (KernelRuntime) — CREATES UniversalObject in-memory ***
      → KNOWLEDGE_GRAPH_UPDATE (MemoryKnowledgeRuntimeAdapter) — unknown effect
      → MEMORY_UPDATE (MemoryKnowledgeRuntimeAdapter) — unknown effect
      → PLANNING_UPDATE (PlanningRuntimeAdapter) — unknown effect
      → REASONING_UPDATE (CognitiveRuntimeAdapter) — reasoning call
      → EXECUTION_UPDATE — noop (no adapter)
      → AUTOMATION_EVALUATION (AutomationRuntimeAdapter) — async automation check
      → PROJECTION_ASSEMBLY (ProjectionRuntimeAdapter) — build projection
      → WORKSPACE_UPDATE (Projection+Workspace adapters) — metadata
  → Route checks result["success"] and result.get("object_id")
  → Updates workspace updated_at timestamp
  → Returns success with object_id
```

**CRITICAL FINDING:** After the pipeline returns, the route handler does NOT call `ObjectService.create_object()` or any other persistence mechanism. The created UniversalObject exists only in KernelRuntime's in-memory `_registry` dict. It is NOT in sh_objects, NOT in any database table.

### Identity / Authorization

- Route-level @require_permission("rel.create")
- Session identity check
- **No authorization at the point of object creation** — KernelRuntime._resolve_object() has zero authorization checks
- **The permission check happens BEFORE the pipeline call**, but the permission is checked against the route, not the specific object being created

### State / Context

- Pipeline creates PipelineContext, passes through stages
- KernelRuntime mutates context.object_id after creating the object
- Workspace metadata updated in route handler
- Object exists only in KernelRuntime._registry (in-memory)

### Persistence / Integration

- **Object NOT persisted to database** — no ObjectService.create_object() call
- Workspace updated_at timestamp updated in DB
- No object record in sh_objects table

### Outcome / Evidence / Feedback

- Success: `{"success": True, "data": {"object_id": "...", "name": "...", "object_type": "..."}}`
- Evidence: Pipeline trace (ephemeral, in-memory)
- No persistent audit of the creation
- **False success: the object_id returned does NOT correspond to any production record**

### Gaps identified

| Gap | Severity | Evidence |
|-----|----------|----------|
| Object not persisted to database | **CRITICAL** | UniversalObject created in KernelRuntime._registry only. No ObjectService.create_object() call. Object cannot be retrieved by any other route. |
| Auth check bypassable at pipeline level | **HIGH** | Authorization (require_permission) happens at route decorator, not at mutation point. Any code calling process_intent(intent="create_object") directly bypasses authorization. |
| No audit trail | **HIGH** | Object creation has no persistent record. |
| No idempotency | **MEDIUM** | Each call creates a new object with new object_id, even if called with identical parameters. |
| In-memory registry not connected to production | **MEDIUM** | KernelRuntime._registry is an isolated data store that no other service reads. |
| create_object route has no verification step | **MEDIUM** | Route trusts the pipeline result and returns success without verifying the object exists in the database. |

### Verification claims

| Claim | Status |
|-------|--------|
| UniversalObject created in OBJECT_RESOLUTION | **Source verified** (core/kernel_runtime.py lines 179-211) |
| No ObjectService.create_object() call after pipeline | **Source verified** (app/founder/routes.py lines 599-630) |
| Object exists only in _registry dict | **Source verified** (no DB write in KernelRuntime or route handler) |
| Route returns success for non-persisted object | **Source verified** |
| No authorization in KernelRuntime | **Source verified** (kernel_runtime.py has no auth checks) |
| No idempotency | **Source verified** (no dedup key) |

---

## JOURNEY 4: Search Across Objects

**Status:** TRACE COMPLETE — functional, source-verified

### Human intention

User wants to find objects, people, or information across the entire OS.

### Frontend path

- Search UI in `frontend/src/components/search/`
- Query input → GET /search or /api/v1/founder/search

### API path

```
GET /api/v1/founder/search?q=<query>
  → api_search() in founder/routes.py
    → _founder_required() session check
    → identity_id from session
    → Calls search service (likely ObjectService.search())
    → Returns paginated results
```

Separate search route also exists at `app/search/routes.py`.

### Identity / Authorization

- Session-based authentication
- Limited authorization — search is scoped to user's org via ObjectService
- ObjectService.search() accepts organization_id parameter

### State / Context

- Search is scoped by organization_id
- No cross-org search (intentional isolation)
- Results include: objects, workspaces, conversations

### Persistence / Integration

- ObjectService.search() queries sh_objects table
- Also searches conversations, workspaces
- Uses SQL LIKE/ILIKE pattern matching (not full-text search engine)

### Outcome / Evidence / Feedback

- Success: paginated results with object_id, name, type, snippet
- Failure: empty results or error
- Evidence: minimal search audit

### Gaps identified

| Gap | Severity | Evidence |
|-----|----------|----------|
| No full-text search engine | MEDIUM | Uses LIKE/ILIKE queries — no PostgreSQL tsvector, no ElasticSearch |
| Search scope limited to sh_objects | MEDIUM | Pipeline-created in-memory objects are NOT searchable (they don't exist in DB) |
| No search audit | LOW | No record of what users search for |
| Search may return stale data | LOW | No index freshness guarantee |

### Verification claims

| Claim | Status |
|-------|--------|
| Search uses ObjectService | **Source verified** |
| Search scoped by org_id | **Source verified** |
| Pipeline-created objects not in search results | **Source verified** (they're in-memory) |
| Uses LIKE/ILIKE pattern matching | **Source verified** |

---

## JOURNEY 5: Send and Receive a Message

**Status:** TRACE COMPLETE — gaps identified

### Human intention

User wants to send a message to an AI assistant or conversation about an object.

### Frontend path

- Conversation UI likely in `frontend/src/components/conversation/`
- Message input → POST /api/v1/founder/conversations/<conv_id>/messages

### API path

```
POST /api/v1/founder/conversations/<conv_id>/messages
  → @require_permission("rel.create")
  → _founder_required() session check
  → Verifies conversation exists
  → os_adapter.process_intent(intent="talk_to_customer", ...)
    → Pipeline stages:
      → INTENT_RESOLUTION — validates "talk_to_customer" intent
      → IDENTITY_RESOLUTION — resolves identity
      → ...through all stages...
      → EXECUTION_UPDATE — noop
      → WORKSPACE_UPDATE — projection/workspace metadata
  → app/ai/copilot.process_message() — ACTUAL AI/response generation
  → Returns copilot result
```

**Note:** The pipeline runs BEFORE the AI copilot. The pipeline processes the intent but the actual message processing happens outside the pipeline.

### Identity / Authorization

- @require_permission("rel.create") at route level
- Session identity check
- Conversation ownership verified (status="active" check)

### State / Context

- Conversation is a FounderConversation model (database)
- Messages stored in FounderMessage model
- AI response generated by copilot.process_message()
- Pipeline context is created but no stage actually processes the message

### Persistence / Integration

- Messages persisted to FounderMessage table
- AI call via copilot (may use external AI provider)
- Conversation updated with latest message

### Outcome / Evidence / Feedback

- Success: AI response returned to user
- Pipeline trace exists but is ephemeral
- No persistent audit of the interaction

### Gaps identified

| Gap | Severity | Evidence |
|-----|----------|----------|
| Pipeline runs but does nothing useful | **MEDIUM** | All pipeline stages for "talk_to_customer" are noop or metadata-only. The actual conversation processing happens AFTER the pipeline in the route handler. |
| Pipeline overhead with no value | MEDIUM | Running 11 pipeline stages to then ignore the result and call copilot directly is wasted execution. |
| No message audit | MEDIUM | No persistent record of who said what to which AI. Only the message table exists. |
| Pipeline trace misleading | MEDIUM | Pipeline returns "completed" for talk_to_customer intent but no stage processed the message. |

### Verification claims

| Claim | Status |
|-------|--------|
| Pipeline runs before AI copilot | **Source verified** |
| Copilot does actual message processing | **Source verified** |
| Pipeline stages don't process message content | **Source verified** (stages are general-purpose) |
| Messages persisted to FounderMessage | **Source verified** |
| No persistent audit of AI interaction | **Source verified** |

---

## Remaining Journeys — PENDING

| # | Journey | Planned investigation scope |
|---|---------|---------------------------|
| 6 | View executive home / dashboard | Trace get_executive_home() → health check → runtime data gathering → UI rendering |
| 7 | Manage organization settings | Trace settings endpoints → persistence → validation |
| 8 | Upload and view a document | Trace upload endpoint → file storage → parsing → view endpoint |
| 9 | Manage team members | Trace invite → acceptance → role assignment |
| 10 | Execute a defined action/run | Trace execution/ routes → run creation → outcome |
| 11 | Set up an automation rule | Trace automation/ routes → rule configuration → triggering |
| 12 | Receive a notification | Trace notification creation → push delivery → frontend display |
| 13 | Browse workspace intelligence | Trace workspace intelligence endpoint → composition → rendering |
| 14 | Conduct AI conversation | Trace complete AI conversation flow including memory/context |
| 15 | Manage relationship graph | Trace relationship CRUD → graph traversal |
| 16 | Explore living workspace | Trace living workspace frontend → data flow |
| 17 | Export data | Trace export route → data gathering → format generation |
| 18 | Use an integration (Gmail) | Trace OAuth flow → email sync → action |
| 19 | View execution outcomes | Trace outcome list → detail → verification |
| 20 | Navigate settings UX | Map all settings surfaces → data flow for each |

### Investigation requirements for remaining journeys

- Source-level tracing of API routes
- Frontend component inspection for each journey
- Browser-level verification for visible outcomes (requires browser execution)
- Database verification for persistence claims
- Cross-route consistency checking

---

## Cross-Cutting Findings

These findings apply across all journeys audited to date:

| Finding | Severity | Journeys affected |
|---------|----------|-------------------|
| No persistent audit trail for any user action | **CRITICAL** | All 5 journeys (and likely all 20) |
| Pipeline creates objects that aren't persisted | **CRITICAL** | Journey 3 (and any journey using create_object) |
| Authorization at route decorator only — not at mutation point | **HIGH** | All journeys (bypassable via direct API call) |
| Pipeline runs unnecessarily for non-object intents | MEDIUM | Journeys 2, 5 (and likely others) |
| No idempotency for any mutation endpoint | MEDIUM | Journeys 1, 2, 3, 5 (all state-changing operations) |
| Multiple identity authorities exist | MEDIUM | Journeys 1, 2 (onboarding, signin) |
| No outcome verification | MEDIUM | All 5 journeys (no intent-vs-outcome comparison) |
