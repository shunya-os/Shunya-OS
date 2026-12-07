# Universal Foundation Maturity Matrix

**Date:** 2026-12-07  
**Method:** Source-level inspection across every foundation component  
**Statuses:** Designed / Implemented / Integrated / Operational / Independently Verified / Founder Accepted

---

## 1. Kernel and Orchestration

| Criterion | Finding |
|-----------|---------|
| Intended responsibility | Orchestrate runtimes functionally; own types, state, objects |
| Canonical code location | `core/kernel/` — exists with dataclass definitions |
| Data ownership | None — kernel owns no tables |
| Runtime entry point | None — no production route calls the kernel |
| Backend implementation | `core/kernel/object.py` — UniversalObject dataclass |
| Frontend integration | None — kernel is not exposed |
| Service dependencies | None — kernel is standalone |
| Tests | `core/tests/` — unit tests exist |
| Actual observed behaviour | Kernel is not invoked by any production route |
| Failure conditions | Untested — no production path exercises it |
| **Maturity** | **Implemented** — code exists, unit tests pass, standalone module, never wired to production |

## 2. Identity and Access

| Criterion | Finding |
|-----------|---------|
| Intended responsibility | Resolve who is acting, authenticate, authorize |
| Canonical code location | `app/auth.py` (TeamMember, password, sessions), `app/authz/` (RBAC) |
| Data ownership | `team_members`, `org_members`, `auth_roles`, `auth_member_roles` |
| Runtime entry point | `@session_required` decorator, `@require_permission` decorator |
| Backend implementation | Flask session + password verification + OrgMember resolution |
| Frontend integration | Login page, session cookie, identity header |
| Service dependencies | Redis (sessions), PostgreSQL |
| Tests | `tests/test_production/identity/` — integration tests exist |
| Actual observed behaviour | Login/register/session/identity resolution works end-to-end |
| Failure conditions | Session expiry, token expiry, MFA config |
| **Maturity** | **Operational** — production-tested. Multiple identity stores remain a data-integrity concern. |

## 3. Universal Ontology

| Criterion | Finding |
|-----------|---------|
| Intended responsibility | Define what exists — entities, objects, relationships, events |
| Canonical code location | `UNIVERSAL_ONTOLOGY_v1.md` (document), loose across models |
| Data ownership | Distributed across models |
| Runtime entry point | None — ontology is a conceptual specification |
| Backend implementation | No runtime component |
| Frontend integration | None |
| Service dependencies | None |
| Tests | None |
| Actual observed behaviour | Ontology is documented but not enforced by any runtime component |
| **Maturity** | **Designed** — documented constitutionally, no runtime enforcer |

## 4. Object and State Authority

| Criterion | Finding |
|-----------|---------|
| Intended responsibility | Create, read, update, archive objects; own authoritative state |
| Canonical code location | `app/objects/legacy_models.py` (ShunyaObject), `app/objects/canonical.py` |
| Data ownership | `sh_objects` table |
| Runtime entry point | `ObjectService.create()`, `get_canonical_object()` |
| Backend implementation | SQLAlchemy model + ObjectService wrapper |
| Frontend integration | object-workspace-viewer.tsx — reads via API |
| Service dependencies | PostgreSQL, upload service |
| Tests | `tests/test_objects/` |
| Actual observed behaviour | End-to-end: routes → ObjectService → sh_objects → API → frontend |
| Failure conditions | Tenant/workspace scope errors, FK violations |
| **Maturity** | **Operational** — production authority for object CRUD |

## 5. Relationships and Graph

| Criterion | Finding |
|-----------|---------|
| Intended responsibility | Store and traverse connections between entities |
| Canonical code location | `app/relationship/` (CanonicalRelationship), `app/graph/` (ObjectRelation) |
| Data ownership | `rel_relationships`, `object_relations` |
| Runtime entry point | `/api/v1/relationships/*`, `/api/v1/graph/*` |
| Backend implementation | SQLAlchemy models with relationship traversal |
| Frontend integration | Relationship workspace |
| Tests | `tests/test_relationship/` |
| **Maturity** | **Integrated** — two parallel stores for different purposes |

## 6. Events and Timeline

| Criterion | Finding |
|-----------|---------|
| Intended responsibility | Record what happened, when, in what order |
| Canonical code location | `app/communication/inbound.py` (InboundEvent) |
| Data ownership | `inbound_events` table |
| Runtime entry point | Webhook handlers, email ingestion |
| **Maturity** | **Implemented** — events stored, no cross-domain event subscription |

## 7. Memory and Context

| Criterion | Finding |
|-----------|---------|
| Intended responsibility | Persist working, episodic, knowledge layers |
| Canonical code location | `app/memory/` |
| Data ownership | `memory_records`, `memory_provenances` |
| Runtime entry point | Memory CRUD routes, AI context builder |
| Frontend integration | Conversation history, memory UI |
| **Maturity** | **Operational** — integrated, consolidation not automated |

## 8. Knowledge Retrieval

| Criterion | Finding |
|-----------|---------|
| Intended responsibility | Query internal structured knowledge |
| Canonical code location | `app/shunya/knowledge_store.py` (ImmutableKnowledgeStore) |
| Data ownership | `knowledge_facts` |
| API exposure | `/api/v1/knowledge/*`, `/api/v1/search` |
| **Maturity** | **Operational** — integrated with AI context, search |

## 9. Evidence and Provenance

| Criterion | Finding |
|-----------|---------|
| Intended responsibility | Immutable audit trail with integrity |
| Canonical implementation | `evidence_records`, `decision_traces` |
| **Maturity** | **Implemented** — module exists, not universally consumed by all object operations |

## 10. Governance and Audit

| Criterion | Finding |
|-----------|---------|
| Intended responsibility | Permission enforcement, audit logging |
| Canonical implementation | `app/authz/` (RBAC), `sh_audit_logs` |
| **Maturity** | **Operational** — RBAC gates routes, audit logs record activity |

## 11. Persistence and Recovery

| Criterion | Finding |
|-----------|---------|
| Intended responsibility | Reliable storage, backup, migration |
| Implementation | PostgreSQL + SQLAlchemy + Alembic |
| **Maturity** | **Operational** — Alembic-managed schema, tested migrations |

## 12. Workspace and Projection

| Criterion | Finding |
|-----------|---------|
| Intended responsibility | Compose views from object state |
| Canonical implementation | `user_workspaces`, executive-home.tsx → workspace type router |
| **Maturity** | **Operational** — end-to-end workspace composition works |

## 13. Integration Boundary

| Criterion | Finding |
|-----------|---------|
| Intended responsibility | External connector management |
| Canonical implementation | `app/integration/` (Gmail adapter, config models) |
| **Maturity** | **Implemented** — Gmail connected, Telegram/WhatsApp configured, Live providers: Gmail only |

---

## Overall Status

| Component | Maturity | Critical Issues |
|-----------|----------|----------------|
| Kernel/Orchestration | Implemented | **Not wired to production** |
| Identity/Access | Operational | 3 parallel stores |
| Universal Ontology | Designed | No runtime enforcer |
| Object/State | Operational | 3 representations coexist |
| Relationships/Graph | Integrated | 2 stores, intentional |
| Events/Timeline | Implemented | No event bus |
| Memory/Context | Operational | Consolidation not automated |
| Knowledge Retrieval | Operational | Duplicate KnowledgeEntry |
| Evidence/Provenance | Implemented | Not universally consumed |
| Governance/Audit | Operational | Solid |
| Persistence/Recovery | Operational | Solid |
| Workspace/Projection | Operational | 3 workspace models |
| Integration Boundary | Implemented | Only Gmail live-connected |

**Most critical gaps:** Kernel not wired to production (blocking functional execution model), identity/entity store duplication (blocking single identity authority), ontology not runtime-enforced (conceptual only).