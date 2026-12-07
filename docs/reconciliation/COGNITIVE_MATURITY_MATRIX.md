# Cognitive Responsibility Maturity Matrix

**Date:** 2026-12-07

---

## 1. Observer

| Aspect | Status | Evidence |
|--------|--------|----------|
| Implementation | **Integrated** — `attention_items` table captures attention-relevant signals. `app/attention/models.py`, `app/reality_engine/engine.py` | Code exists |
| Called by Kernel? | No — Kernel not wired | Gap |
| Receives execution context? | No — standalone | Gap |
| Affects system state? | Yes — creates attention records | Partial |
| Frontend exposure? | Attention workspace panel | Integrated |
| Verifiable? | Unit tests | Partial |
| **Maturity** | **Implemented** — standalone, not functionally composed |

## 2. Memory

| Aspect | Status | Evidence |
|--------|--------|----------|
| Implementation | **Operational** — memory_records, memory_provenances, MemoryCandidate, consolidation logic | Full stack |
| Called by Kernel? | No | Gap |
| Receives execution context? | Via AI context builder | Partial |
| Affects system state? | Yes — CRUD on memory_records | Yes |
| Frontend exposure? | Memory workspace panels | Integrated |
| Verifiable? | API + unit tests | Yes |
| Consolidation automated? | Code exists but not triggered by production schedule | Gap |
| **Maturity** | **Integrated** — works end-to-end, consolidation not production-wired |

## 3. Knowledge

| Aspect | Status | Evidence |
|--------|--------|----------|
| Implementation | **Operational** — knowledge_facts, ImmutableKnowledgeStore, search | Full stack |
| Called by Kernel? | No | Gap |
| Affects system state? | Yes — knowledge CRUD | Yes |
| Frontend exposure? | Knowledge browser, search | Integrated |
| **Maturity** | **Operational** — actively used, duplicate KnowledgeEntry exists |

## 4. Reasoner

| Aspect | Status | Evidence |
|--------|--------|----------|
| Implementation | **Operational** — AI chat routes with context assembly | Full stack |
| Called by Kernel? | No — direct route handler | N/A |
| Receives execution context? | Yes — conversation history, object context | Yes |
| Affects system state? | No — LLM response is not persisted directly | Correct by design |
| Frontend exposure? | AI workspace | Integrated |
| **Maturity** | **Operational** — LLM-powered reasoning through AI provider chain |

## 5. Planner

| Aspect | Status | Evidence |
|--------|--------|----------|
| Implementation | **Implemented** — `core/planning/` module | Code exists |
| Called by Kernel? | No — Kernel not wired | Gap |
| Called by production? | **No** — not invoked by any route | Critical gap |
| Frontend exposure? | **None** — no planning UI exists | Critical gap |
| **Maturity** | **Implemented** — standalone code, **not production-wired** |

## 6. Executive (Executor)

| Aspect | Status | Evidence |
|--------|--------|----------|
| Implementation | **Operational** — execution_runs, sh_outcomes, execution lifecycle | Full stack |
| Called by Kernel? | No — direct route handlers | Partial |
| Receives execution context? | Yes | Yes |
| Affects system state? | Yes — creates outcomes | Yes |
| Frontend exposure? | Action/outcome panels | Integrated |
| **Maturity** | **Operational** — execution framework is complete |

## 7. Evaluator

| Aspect | Status | Evidence |
|--------|--------|----------|
| Implementation | **Partial** — evidence_records exist, outcome comparison is manual | Partial |
| Automated outcome verification? | **No** — outcomes are recorded but not compared against intents | Critical gap |
| **Maturity** | **Implemented** — evidence module exists, evaluation automation missing |

## 8. Learner

| Aspect | Status | Evidence |
|--------|--------|----------|
| Implementation | **Implemented** — `core/learning/` module, LearningWeight, LearningEvent | Code exists |
| Called by Kernel? | No — Kernel not wired | Gap |
| Called by production? | **No** — not invoked by any route | Critical gap |
| Frontend exposure? | **None** | Gap |
| **Maturity** | **Implemented** — standalone, **not production-wired** |

## 9. Governance

| Aspect | Status | Evidence |
|--------|--------|----------|
| Implementation | **Operational** — RBAC (auth_roles, OrgMemberRole), permission decorators | Full stack |
| Called by Kernel? | N/A — applied at route level | N/A |
| Receives execution context? | Yes — Flask g, session | Yes |
| Affects system state? | Yes — blocks unauthorized writes | Yes |
| Frontend exposure? | Permission-based UI gating | Integrated |
| **Maturity** | **Operational** — solid RBAC implementation |

---

## Summary

| Responsibility | Maturity | Production-Wired? | Gap |
|---------------|----------|-------------------|-----|
| Observer | Implemented | Partial | Not functionally composed |
| Memory | Integrated | Yes | Consolidation not automated |
| Knowledge | Operational | Yes | Duplicate store |
| Reasoner | Operational | Yes | None critical |
| Planner | **Implemented** | **NO** | **Not production-wired** |
| Executive | Operational | Yes | None critical |
| Evaluator | Implemented | Partial | **Outcome verification not automated** |
| Learner | **Implemented** | **NO** | **Not production-wired** |
| Governance | Operational | Yes | None critical |

**Three critical gaps:** Planner, Learner, and Evaluator (automated) are not production-wired. The Execution framework (Executive) is complete.