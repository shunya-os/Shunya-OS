# Universal Ontology × Product Model Correction

**Date:** 2026-12-07  
**Governing ontology:** Universal Ontology v1, OS Constitution v1.1, ADM-001  
**Purpose:** Reconcile the Whole-OS Product Model against the complete set of 15 universal primitives

---

## The 15 Universal Primitives — Implementation Trace

For each primitive: constitutional definition → canonical implementation → data model → service → API → frontend → verification

### 1. Entity

| Layer | Location | Status |
|-------|----------|--------|
| Constitutional definition | Universal Ontology v1: "anything that can be identified" | Current |
| Canonical implementation | `app.identity.service.Person` + `app.auth.TeamMember` | Two parallel authorities |
| Data model | `persons` table (app/models.py), `team_members` table (app/auth.py) | Duplicated |
| Authoritative service | `app.identity.service` (Person CRUD) + `app.auth` (auth) | Split |
| API exposure | `GET /api/v1/identities`, `GET /api/v1/me` | Partial |
| Frontend representation | Profile page, org membership view | Integrated |
| Dependencies | Auth, OrgMember, IdentityRepository | Multiple |
| **Gap** | No single Entity authority. Person vs TeamMember vs OrgMember vs shunya_identities exist. | **HIGH** |

### 2. Identity

| Layer | Location | Status |
|-------|----------|--------|
| Constitutional definition | "who is acting" — resolved authority | Current |
| Canonical implementation | `TeamMember` (auth) → `OrgMember` → `Person` | Chain of resolution |
| Data model | `team_members.identity_id` (derived) + `org_members.identity_id` | Duplicated |
| Authoritative service | `app.production.identity_repository.SHUNYAIdentityModel` | Storage adapter |
| API exposure | Session, X-Identity-Id header | Operational |
| **Gap** | Identity is stored as `sid_xxx` string but the SQLAlchemy model lacks a unified identity table. Three identity stores exist. | **HIGH** |

### 3. Object

| Layer | Location | Status |
|-------|----------|--------|
| Definition | "Universal container for state, relationships, evidence, timeline" | Current |
| Canonical implementation | `sh_objects` (app/objects/legacy_models.py:ShunyaObject) | Production canonical |
| Alternative implementation | `objects` (app/objects/models.py:Object — PROD-05) | Newer protocol |
| Kernel implementation | `core.kernel.object.UniversalObject` (dataclass) | Unused by production |
| Data model | `sh_objects` table | Operational |
| Authoritative service | `app.objects.canonical.get_canonical_object()` | Operational |
| API exposure | `/api/v1/objects/<id>`, `/api/v1/workspace/objects` | Operational |
| Frontend | object-workspace-viewer.tsx | Operational |
| **Gap** | Three object representations (sh_objects, objects, UniversalObject). sh_objects is production authority. Objects and UOPObject are parallel. | **MEDIUM** |

### 4. Relationship

| Layer | Location | Status |
|-------|----------|--------|
| Definition | "Directed connection between entities with type and properties" | Current |
| Canonical implementation | `app.relationship.models.CanonicalRelationship` | Operational |
| Data model | `rel_relationships` table | Operational |
| Graph | `app.graph.models.ObjectRelation` (`object_relations` table) | Parallel |
| API exposure | `/api/v1/relationships`, `/api/v1/graph/relations` | Operational |
| Frontend | Relationship workspace | Integrated |
| **Gap** | CanonicalRelationship and ObjectRelation are separate tables for different purposes (business relationships vs object graph edges). Verify this is intentional. | **LOW** |

### 5. State

| Layer | Location | Status |
|-------|----------|--------|
| Definition | "Current condition of an object within its lifecycle" | Current |
| Implementation | `status` columns on every model, state machines in execution | Pervasive |
| Authoritative source | Each model's status field | Distributed |
| **Gap** | No universal state machine or state registry. Each domain manages status independently. | **MEDIUM** |

### 6. Event

| Layer | Location | Status |
|-------|----------|--------|
| Definition | "Something that happened — timestamped, immutable" | Current |
| Implementation | `inbound_events` (app/communication/inbound.py) | Implemented |
| Alternative | `timeline entries` (object_timeline concept) | Partial |
| **Gap** | No universal event bus. Events are stored in `inbound_events` but there is no cross-domain event subscription mechanism. The Automation Runtime (app/automation/) polls rather than subscribes. | **MEDIUM** |

### 7. Observation

| Layer | Location | Status |
|-------|----------|--------|
| Definition | "A recorded perception of state or event" | Current |
| Implementation | `attention_items`, `observations.Observation` | Implemented |
| **Gap** | Observation is partially implemented but not consistently wired to the AI context. | **LOW** |

### 8. Evidence

| Layer | Location | Status |
|-------|----------|--------|
| Definition | "Verifiable record of an observation or outcome" | Current |
| Implementation | `evidence_records` (app/evidence/models_db.py) | Implemented |
| Decision traces | `decision_traces` (app/evidence/decision_trace.py) | Implemented |
| API exposure | `/api/v1/evidence/*` | Operational |
| **Gap** | Evidence is well-implemented as a standalone module but not universally consumed by all object operations. | **LOW** |

### 9. Decision

| Layer | Location | Status |
|-------|----------|--------|
| Definition | "A choice that produces a binding outcome" | Current |
| Implementation | `DecisionTrace` + approval workflows (fin_approval_requests) | Partial |
| Frontend | Approval list in finance workspace | Integrated |
| **Gap** | Decision recording exists for finance. No universal decision abstraction. | **MEDIUM** |

### 10. Action

| Layer | Location | Status |
|-------|----------|--------|
| Definition | "Something done that changes state" | Current |
| Implementation | `Outcome` (sh_outcomes), execution_runs | Operational |
| **Gap** | Action is implemented through execution framework. Well-structured. | **LOW** |

### 11. Outcome

| Layer | Location | Status |
|-------|----------|--------|
| Definition | "The actual result of an action" | Current |
| Implementation | `sh_outcomes`, evidence_records | Operational |
| **Gap** | Outcome verification (comparing intent vs actual) exists conceptually but is not automated. | **MEDIUM** |

### 12. Knowledge

| Layer | Location | Status |
|-------|----------|--------|
| Definition | "Verified, contextually relevant information" | Current |
| Implementation | `knowledge_facts` (app/shunya/knowledge_store.py) | Operational |
| Alternative | `KnowledgeEntry` (app/models.py — legacy) | Duplicate |
| API exposure | `/api/v1/knowledge/*` | Operational |
| Frontend | Knowledge browser panel | Integrated |
| **Gap** | knowledge_facts and KnowledgeEntry are parallel stores. ImmutableKnowledgeStore is authoritative. | **MEDIUM** |

### 13. Memory

| Layer | Location | Status |
|-------|----------|--------|
| Definition | "Persistent context across sessions" | Current |
| Implementation | `memory_records` (app/memory/models.py) | Operational |
| Provenance | `memory_provenances` | Operational |
| Consolidation | `MemoryCandidate`, consolidation logic | Implemented |
| **Gap** | Memory works but consolidation (promotion from working→knowledge) is not automated. Learner responsibility not production-wired. | **MEDIUM** |

### 14. Context

| Layer | Location | Status |
|-------|----------|--------|
| Definition | "The surrounding circumstances that give meaning to an action" | Current |
| Implementation | Workspace context, conversation context, identity context | Distributed |
| **Gap** | Context is assembled ad-hoc per request. No universal context manager. | **MEDIUM** |

### 15. Workspace

| Layer | Location | Status |
|-------|----------|--------|
| Definition | "Composition of objects, capabilities, and context for a purpose" | Current |
| Implementation | `user_workspaces` (app/workspace/models.py) | Operational |
| Alternative | `sh_workspaces` (legacy — auth bridge) | Coexists |
| Frontend | executive-home.tsx → workspace router → type-specific panels | Operational |
| **Gap** | workspace_id VARCHAR(20) limit on sh_objects causes truncation risk. Multiple workspace models (user_workspaces, sh_workspaces, workspaces) need continued documented coexistence. | **LOW** |

---

## Summary

| Primitive | Canonical Implementation | Duplicate Representations | Production Wired | Gaps |
|-----------|------------------------|--------------------------|-----------------|------|
| Entity | `Person` / `TeamMember` | 3 identity stores | Yes | No single Entity authority |
| Identity | `TeamMember` → `OrgMember` bridge | 3 stores | Yes | No unified identity table |
| Object | `sh_objects` | 3 representations | Yes | Kernel UniversalObject unused |
| Relationship | `CanonicalRelationship` | 2 stores | Yes | Intentional overlap |
| State | Distributed status fields | 0 | Yes | No universal state machine |
| Event | `inbound_events` | 0 | Partial | No event bus |
| Observation | `attention_items` | 0 | Partial | Not wired to AI |
| Evidence | `evidence_records` | 0 | Yes | Not universally consumed |
| Decision | `DecisionTrace` | 0 | Partial | No universal decision abstraction |
| Action | `sh_outcomes` | 0 | Yes | Solid |
| Outcome | `sh_outcomes` | 0 | Yes | Verification not automated |
| Knowledge | `knowledge_facts` | 2 stores | Yes | Duplicate KnowledgeEntry |
| Memory | `memory_records` | 0 | Yes | Consolidation not automated |
| Context | Ad-hoc assembly | 0 | Yes | No universal manager |
| Workspace | `user_workspaces` | 3 stores | Yes | Documented coexistence |