# Whole-OS Product Model — v1.1 (Post ADM-001)

**Last updated:** 2026-12-07  
**Governing documents:** OS Constitution v1.1, Product Constitution, Experience Constitution, ADM-001

---

## 1. Purpose and central promise

SHUNYA is a Compounding Intelligence Operating System for human endeavour.

Its purpose is to free humans from the mechanical so they can be fully human — spending their time on family, love, creation, relationships, rest, and joy rather than administration, coordination, and information retrieval.

It compounds intelligence by capturing outcomes, updating knowledge, and improving future recommendations without compromising human authority.

## 2. Universal ontology (what exists)

| Concept | Definition | Implementation |
|---------|-----------|----------------|
| Entity | Anything that can be identified — person, organization, object, concept | Person, TeamMember, Organization models |
| Object | Universal container for state, relationships, evidence, timeline | sh_objects (Production), UniversalObject (core) |
| Relationship | Directed connection between entities with type and properties | rel_relationships, object_relations |
| State | Current condition of an object within its lifecycle | status fields across models |
| Event | Something that happened — timestamped, immutable | inbound_events, timeline entries |
| Evidence | Verifiable record of an observation or outcome | evidence_records, decision_traces |
| Intent | What a human wants to accomplish | intent catalogue (§5.1 OS Const) |
| Execution | Function(State, Intent, Evidence, Time) → Outcome | sh_outcomes, execution_runs |
| Memory | Persistent context across sessions | memory_records, memory/provenance |
| Workspace | Composition of objects, capabilities, and context for a purpose | user_workspaces, executive-home.tsx |
| Time | Temporal context for scheduling, ordering, and causality | created_at/updated_at, observed_at |

## 3. Universal foundation (the OS Kernel)

| Component | Purpose | Status |
|-----------|---------|--------|
| Kernel | Orchestrate runtimes functionally; own types, state, objects | core/kernel/ — Implemented, partially used |
| Identity & Access | Resolve who is acting, authenticate, authorize | app/auth.py, authz/ — Integrated |
| Object Authority | Create, read, update, archive objects | sh_objects, ObjectService — Operational |
| Relationships & Graph | Store and traverse connections | rel_relationships, object_relations — Integrated |
| Events & Timeline | Record what happened, when, in what order | inbound_events, timeline patterns — Implemented |
| Memory & Context | Persist working, episodic, knowledge layers | memory_records — Integrated |
| Knowledge Retrieval | Query internal structured knowledge | knowledge_facts, sh_objects — Operational |
| Evidence & Provenance | Immutable audit trail with integrity | evidence_records, decision_traces — Implemented |
| Governance & Audit | Permission enforcement, audit logging | sh_audit_logs — Integrated |
| Persistence & Recovery | Reliable storage, backup, migration | PostgreSQL, Alembic — Operational |
| Workspace & Projection | Compose views from object state | executive-home.tsx, workspace routes — Operational |
| Integration Boundary | External connector management (Gmail, Telegram, WhatsApp) | integration/models.py — Partial |

## 4. Cognitive responsibilities

| Responsibility | Function | Implementation Status |
|---------------|----------|----------------------|
| Observer | Monitor state changes, detect patterns | attention_items, signals — Implemented |
| Memory | Store, retrieve, consolidate across layers | memory_records, MemoryCandidate — Integrated |
| Knowledge | Query, validate, and compose facts | knowledge_facts, search — Operational |
| Reasoner | Infer, analyze, evaluate options | AI chat with context — Operational (via LLM) |
| Planner | Decompose goals, generate sequences | core/planning/ — Implemented, unused by UI |
| Executive | Execute commitments, manage lifecycle | sh_outcomes, execution_runs — Integrated |
| Evaluator | Assess outcomes against intent | evidence verification — Partial |
| Learner | Capture outcomes, update confidence, consolidate | core/learning/ — Implemented, not production-wired |
| Governance | Enforce permissions, consent, audit | authz, audit_logs — Integrated |

## 5. Universal capabilities

| Capability | Implementation | User-facing |
|-----------|---------------|-------------|
| Natural-language understanding | AI chat, intent routing | AI workspace |
| Contextual conversation | Conversation history, object context | AI workspace, object workspace |
| Internal knowledge retrieval | sh_objects query, search | Search, company context |
| Internet research | Web search via AI provider | AI workspace (when enabled) |
| Search and discovery | /api/v1/search | Universal search |
| Reasoning and analysis | LLM with context | AI workspace |
| Planning and simulation | core/planning/ | Not connected to UI |
| Document ingestion | Upload → extraction → enrichment | Document browser |
| Artifact generation | Document creation, proposals | Document workspace |
| Communication | Email, Telegram, WhatsApp | Integration settings |
| External actions (Gmail) | OAuth, send email | Integration settings |
| Scheduling and monitoring | Commitment reminders | Commitment workspace |
| Automation | Rule-based triggers | Automation settings |
| Evidence collection | Evidence records, decision traces | Backend only |
| Outcome verification | Execution outcomes | Backend only |
| Learning and memory consolidation | core/learning/ | Not connected to UI |

## 6. Human experiences

| Experience | Scope | Status |
|-----------|-------|--------|
| Personal | Individual user workspace | Operational |
| Founder | Small business / sole proprietor | Primary focus — most developed |
| Organization | Multi-user with roles | Integrated |
| Team / Shared | Workspace membership | Integrated |
| Domain-specific | Finance, marketing, sales, etc. | Partial (finance most complete) |

## 7. Device-native interaction

| Class | Target | Status |
|-------|--------|--------|
| Compact | Mobile phone | SPA responsive — not fully native |
| Personal | Tablet/desktop personal use | Operational |
| Shared | Collaborative workspace | Operational |
| Workstation | Desktop power use | Operational |
| Studio | Creative/intensive | Partial |
| Orchestration | Administrative | Partial |

## 8. Knowledge and intelligence integration

AI is not a separate product. It is the OS's cognitive layer:
- Context-aware (current object, workspace, user history)
- Multi-provider (configurable, fallback chain)
- Source-provenanced (distinguishes internal knowledge from internet)
- Evidence-grounded (outcomes feed back into knowledge)

## 9. Execution and integration

Execution is not a pipeline. It is:
- Authorized (permissions, consent, approval)
- Traced (execution_runs, decision_traces)
- Verifiable (outcome vs intent)
- Idempotent (safely retriable)

## 10. Trust, privacy, governance

- Authentication: password, email verification, MFA
- Authorization: role-based (OrgMemberRole), permission-based
- Tenant isolation: organization-scoped queries
- Data boundaries: personal / business / shared / sensitive
- Audit: security audit log, activity log
- Evidence: immutable records with provenance

## 11. Memory, evaluation, learning

- Working memory: conversation context (AI session)
- Episodic memory: session history, object timeline
- Knowledge memory: knowledge_facts
- Evaluation: execution outcomes vs intents
- Learning: confidence updates, pattern detection — not yet production-wired

## 12. Compounding intelligence

The OS learns from:
- User corrections (classification, relationship, extraction)
- Execution outcomes (success/failure patterns)
- Knowledge consolidation (promoted facts)
- Pattern detection (anomalies, trends)

This is ARCHITECTURALLY DEFINED but NOT OPERATIONAL in the frontend. The feedback loops exist in the backend but are not exposed to users or wired into the AI context for iterative improvement across sessions.