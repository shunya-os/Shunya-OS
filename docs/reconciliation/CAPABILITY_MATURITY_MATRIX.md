# Universal Capability Maturity Matrix

**Date:** 2026-12-07  

---

## 1. Natural-Language Understanding

| Link | Status | Evidence |
|------|--------|----------|
| Human intention → Frontend | AI workspace chat input | Operational |
| Frontend → API | POST /api/v1/intelligence/ask | Operational |
| API → Service | AI route with context assembly | Operational |
| Service → Intelligence | Multi-provider LLM chain | Operational |
| Result → Frontend | Streamed AI response | Operational |
| **Maturity** | **Operational** — end-to-end works |

## 2. Contextual Conversation

| Link | Status | Evidence |
|------|--------|----------|
| Conversation history persistence | Conversation records in sh_objects | Operational |
| Object context injection | Context builder reads current object | Operational |
| Session continuity | Session persists across requests | Operational |
| Cross-session memory | Memory retrieval in context | Integrated |
| **Maturity** | **Operational** — conversation with context works across sessions |

## 3. Internal Knowledge Retrieval

| Link | Status | Evidence |
|------|--------|----------|
| Company data context | sh_objects query in AI context | Operational |
| Knowledge facts | ImmutableKnowledgeStore queryable | Operational |
| Search | /api/v1/search | Operational |
| **Maturity** | **Operational** — internal knowledge is retrieved and used |

## 4. Internet Research

| Link | Status | Evidence |
|------|--------|----------|
| AI provider internet access | Available on some providers (web search tool) | Config-dependent |
| Source verification | URLs provided in AI response | Config-dependent |
| **Maturity** | **Operational** — available when AI provider supports it. Not independently tested in this audit. |

## 5. Search and Discovery

| Link | Status | Evidence |
|------|--------|----------|
| Frontend search input | Universal search bar | Integrated |
| Backend search API | /api/v1/search | Operational |
| Cross-store results | sh_objects, knowledge_facts, documents | Operational |
| **Maturity** | **Operational** — universal search works across stores |

## 6. Reasoning and Analysis

| Link | Status | Evidence |
|------|--------|----------|
| LLM-based reasoning | AI route with full context | Operational |
| Structured analysis | Extraction pipeline, classification | Operational |
| **Maturity** | **Operational** — LLM-powered reasoning works |

## 7. Planning and Simulation

| Link | Status | Evidence |
|------|--------|----------|
| core/planning/ module | Code exists | Implemented |
| Production route | **NO route invokes planning** | **Critical gap** |
| Frontend exposure | **None** | **Critical gap** |
| **Maturity** | **Implemented** — NOT production-wired |

## 8. Artifact Generation

| Link | Status | Evidence |
|------|--------|----------|
| Document upload | Upload route + storage | Operational |
| Document intelligence | Extraction + classification | Operational |
| Document viewing | Document browser | Operational |
| AI-generated content | AI workspace output | Operational |
| **Maturity** | **Operational** — document lifecycle works end-to-end |

## 9. Communication

| Link | Status | Evidence |
|------|--------|----------|
| Email sending (Gmail) | Gmail adapter + OAuth | Operational |
| Email verification | Verification email on signup | Operational |
| Invitation emails | Team invitation flow | Operational |
| **Maturity** | **Operational** — email communication works. Telegram/WhatsApp configured but use provider-dependent. |

## 10. Connected Applications (Integrations)

| Link | Status | Evidence |
|------|--------|----------|
| Gmail (OAuth + send) | Gmail adapter, OAuth flow | Operational |
| Telegram webhook | Webhook handler + verification | Implemented |
| WhatsApp webhook | Webhook handler + verification | Implemented |
| Integration configuration UI | Integrations settings panel | Integrated |
| **Maturity** | **Implemented** — Gmail operational, others configured but provider-dependent |

## 11. External Actions

| Link | Status | Evidence |
|------|--------|----------|
| Email send via Gmail | send_email() | Operational |
| Approval workflows | fin_approval_requests | Operational |
| **Maturity** | **Partial** — Gmail actions work, broader external action framework not universal |

## 12. Scheduling and Monitoring

| Link | Status | Evidence |
|------|--------|----------|
| Commitment reminders | raise_due_commitment_notifications() | Operational |
| Background execution loop | runtime/loop.py | Operational |
| **Maturity** | **Operational** — scheduling works via loop + reminders |

## 13. Permitted Automation

| Link | Status | Evidence |
|------|--------|----------|
| Automation rules | app/automation/models.py | Implemented |
| Rule execution | app/automation/service.py | Implemented |
| Frontend automation settings | Automation panel | Integrated |
| **Maturity** | **Implemented** — rules exist, not heavily used in production |

## 14. Evidence Collection

| Link | Status | Evidence |
|------|--------|----------|
| Evidence records | evidence_records table | Implemented |
| Decision traces | decision_traces table | Implemented |
| API exposure | /api/v1/evidence/* | Operational |
| **Maturity** | **Implemented** — module exists, not universally consumed |

## 15. Outcome Verification

| Link | Status | Evidence |
|------|--------|----------|
| Execution outcomes | sh_outcomes table | Operational |
| Outcome vs intent comparison | **Not automated** | **Critical gap** |
| **Maturity** | **Partial** — outcomes recorded, verification not automated |

## 16. Learning and Memory Consolidation

| Link | Status | Evidence |
|------|--------|----------|
| core/learning/ module | Code exists | Implemented |
| Production route | **NO route invokes learning** | **Critical gap** |
| Memory consolidation | MemoryCandidate exists | Implemented |
| Consolidation automated? | **Not triggered by production schedule** | **Critical gap** |
| **Maturity** | **Implemented** — NOT production-wired |

---

## Summary

| Capability | Maturity | Production-Wired? | Critical Issue |
|-----------|----------|-------------------|----------------|
| NLU | Operational | Yes | — |
| Contextual conversation | Operational | Yes | — |
| Internal knowledge | Operational | Yes | — |
| Internet research | Operational | Config-dependent | Not independently tested |
| Search & discovery | Operational | Yes | — |
| Reasoning & analysis | Operational | Yes | — |
| Planning & simulation | **Implemented** | **NO** | **Not wired to production or UI** |
| Artifact generation | Operational | Yes | — |
| Communication | Operational | Yes | Only Gmail live |
| Connected applications | Implemented | Partial | Only Gmail live |
| External actions | Partial | Partial | Narrow scope |
| Scheduling & monitoring | Operational | Yes | — |
| Permitted automation | Implemented | Yes | Light adoption |
| Evidence collection | Implemented | Yes | Not universally consumed |
| Outcome verification | **Partial** | **NO** | **Verification not automated** |
| Learning & consolidation | **Implemented** | **NO** | **Not wired to production** |