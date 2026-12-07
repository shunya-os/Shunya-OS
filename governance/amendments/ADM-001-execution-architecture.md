# ADM-001: OS Constitution Article II — Execution Architecture Amendment

**Amendment ID:** ADM-001  
**Date:** 2026-12-07  
**Author:** Founder directive (via Master Autonomous Development Directive, Stage 7 & Whole-OS Alignment Directive)  
**Status:** RATIFIED — Founder-approved  
**Supersedes:** OS Constitution (v1.0) Article II and all references to the fixed 10-stage canonical pipeline  
**CAP-01 Reference:** Founder explicitly requested amendment per CAP-01 §2  

---

## Rationale

The OS Constitution (v1.0) defined a mandatory 10-stage sequential pipeline as the single authoritative execution path for every user action (Article II, §2.1). This architecture was classified as "Designed" (not implemented) in §6.1 and has never been built.

The Founder has determined that the correct execution model for SHUNYA is:

`Execution = function(State, Intent, Evidence, Time)`

This functional, state-driven model supersedes the fixed pipeline. The required cognitive and operating responsibilities (Observation, Identity, Knowledge, Memory, Reasoning, Planning, Execution, Evaluation, Learning, Governance) are preserved — they compose functionally based on current state, intent, evidence, permissions and time, not as ten compulsory sequential stages.

## Changes

### Article I, §1.3 — Replace "The pipeline is the only path"

**Old:**
> There is exactly one canonical execution pipeline. Every user action — every intent — flows through it. No alternate paths may be introduced. Any code that bypasses the pipeline is an architectural violation.

**New:**
> There is exactly one OS Kernel that orchestrates execution. The Kernel composes runtimes functionally based on current state, intent, evidence, permissions and time. No code may introduce an alternate orchestrator that bypasses the OS Kernel. Any code that executes outside Kernel orchestration is an architectural violation.

### Article II — Replace "The Canonical Pipeline" with "OS Kernel Orchestration"

**Full replacement text:**

> ## Article II — OS Kernel Orchestration
>
> The OS Kernel is the single authoritative orchestrator for every user action. It composes runtimes functionally, not sequentially.
>
> ### §2.1 Execution model
>
> `Execution = function(State, Intent, Evidence, Time)`
>
> Where:
> - **State** — current object state, identity, permissions, workspace context
> - **Intent** — resolved user intent (what the human wants to accomplish)
> - **Evidence** — available data, knowledge, provenance, prior outcomes
> - **Time** — temporal context, scheduling, deadlines, sequencing constraints
>
> The function produces a composed set of runtime invocations. Each runtime participates only when relevant to the current intent and state. No runtime is invoked unconditionally.
>
> ### §2.2 Composition invariants
>
> 1. Every intent is resolved by the OS Kernel exactly once.
> 2. Every runtime invoked receives the Kernel execution context.
> 3. Every runtime may return events that feed back into the Kernel for re-composition.
> 4. Runtimes are composed functionally — only relevant runtimes are invoked.
> 5. Execution is deterministic for the same input state and intent.
> 6. The Kernel produces an execution trace that is queryable by context_id.
>
> ### §2.3 Execution context
>
> ```
> ExecutionContext {
>     intent_id: str          — unique per action
>     intent: str             — resolved intent
>     parameters: dict        — extracted parameters
>     identity_id: str        — resolved actor
>     object_id: str | None   — target object (if applicable)
>     trace: List[InvocationRecord] — populated as runtimes execute
>     state: ExecutionState   — PENDING, COMPOSING, EXECUTING, COMPLETED, FAILED
>     started_at: str
>     completed_at: str | None
> }
> ```

### Article V, §5.1 — Update Intent catalogue

Replace "Pipeline stages invoked" column header with "Required runtimes" and update each entry to reflect functional composition rather than sequential stages.

### Article VII, §7.1 — Remove mandatory pipeline creation

Remove §7.1 item 1: "Create the canonical pipeline — core/runtime_pipeline/ — the single execution path." Replace with: "Create the OS Kernel — core/kernel/orchestrator.py — the functional composition engine that wires runtimes."

### Article VIII — Verification

Update all references from "pipeline" to "OS Kernel orchestration". Remove "No step skipped (explicit no-op declaration allowed)" — replaced with "All intended runtime invocations completed."

## Superseded provisions (preserved)

The following provisions from OS Constitution v1.0 are superseded but preserved for historical reference:

- §1.3 "The pipeline is the only path" (replaced by OS Kernel orchestration)
- Article II §§2.1-2.3 "The Canonical Pipeline" (replaced by functional composition)
- §2.2 invariant 4 "No step may be skipped" (removed — runtimes invoked only when relevant)
- §7.1 item 1 "Create the canonical pipeline" (replaced by OS Kernel creation)
- §5.1 "Pipeline stages invoked" column (replaced by "Required runtimes")
- §8.1 "No step skipped" invariant (removed)

All other articles and provisions remain unchanged.

## Impact

This amendment does not affect:
- Articles III-VIII
- Runtime Grammar (Article IV) — all runtime responsibilities and boundaries preserved
- Universal Object Model (Article III) — unchanged
- Convergence requirements (§3.3) — unchanged
- Intent-first architecture (§5.1-5.2) — intent catalogue updated, intent resolution preserved
- Capability states (Article VI) — unchanged
- Convergence directives (Article VII) — pipeline creation replaced with OS Kernel creation
- Verification requirements (Article VIII) — pipeline verification replaced with orchestration verification

## Cross-references

- Master Autonomous Development Directive, Stage 7: "Execution = function(State, Intent, Evidence, Time)"
- Whole-OS Alignment Directive §2: Explicit Founder resolution
- Whole-OS Reconciliation Report §2.1: Architecture conflict register
- ENGINEERING_CONSTITUTION.md: Governs implementation under this architecture
- SHUNYA_FCR_CANONICAL_ARCHITECTURE.md: Implementation reference