# Live Pipeline Defect and Architecture Investigation Report — CORRECTED

**Date:** 2026-12-07 (corrected edition)  
**Method:** Source-level execution path tracing, call graph analysis, comprehensive route counting, side-effect tracing

---

## CORRECTION NOTE

This document corrects the original report committed at f9063bf. The following corrections are the result of independent validation:

1. **Route count:** The original "~5 of ~111" claim undercounts both denominator and numerator. Actual: 4 founder route handlers use the pipeline out of ~700 total Flask route handlers across 100+ route files. The denominator was off by a factor of ~6x.
2. **Severity reclassification:** EXECUTION_UPDATE defect was understated at "low severity." OBJECT_RESOLUTION creates UniversalObjects (consequential mutations) with no authorization check, no persistence, and no audit trail. Reclassified to **medium-to-high**.
3. **WORKSPACE_UPDATE** severity reclassified: key collision affects API response payload, not just internal trace metadata.
4. **OBJECT_RESOLUTION** identified as performing consequential mutations that should belong in an execution stage, not a resolution/investigation stage.

---

## 1. Execution Path Verification

### Core/os.py → pipeline.py chain

```
app/founder/routes.py (4 route handlers)
  → app/adapters/os_adapter.py (process_intent, sign_in, create_object, create_space, talk_to_customer)
    → core/os.py (ShunyaOS.process_intent())
      → core/runtime_pipeline/pipeline.py (RuntimePipeline.execute())
        → iterates CANONICAL_STAGES in fixed order
          → for each stage, calls _execute_stage()
            → invokes all registered RuntimeInterface.process() for that stage
            → results merged via dict.update()
```

### Scope of pipeline usage (corrected)

- **Pipeline is used by exactly 4 founder route handlers:**
  1. `api_founder_signin` → os_adapter.sign_in() → process_intent()
  2. `api_create_space` → os_adapter.create_space() → process_intent()
  3. `api_create_object` → os_adapter.create_object() → process_intent()
  4. `api_send_message` → direct process_intent(intent="talk_to_customer")
- **4 of ~700 total route handlers** across 100+ route files
- The remaining ~696 route handlers bypass the pipeline entirely
- The pipeline is NOT the universal execution path described in OS Constitution v1.0

**About the original "~111" count:** The original report used an imprecise count. A comprehensive scan of `app/` shows 1018 `.route()` decorator occurrences across 100+ route files. Even accounting for multiple HTTP methods per handler (POST+GET on same handler), the actual count of unique route handlers is approximately 700. The original "111" is significantly lower than any reasonable manual or automated count.

**About the original "~5" count:** The original count included `view_object` which is wrapped but not called as a standalone route handler. The correct count is 4.

---

## 2. EXECUTION_UPDATE — No Registered Runtime (severity: corrected to MEDIUM-HIGH)

### Finding: CONFIRMED

**The EXECUTION_UPDATE stage has ZERO registered adapters.** The stage always records "noop" in the execution trace.

### Root cause

In `core/os.py:bootstrap()`, the following adapters are registered:

| Stage | Adapter(s) |
|-------|-----------|
| INTENT_RESOLUTION | KernelRuntime |
| IDENTITY_RESOLUTION | IdentityRuntime |
| OBJECT_RESOLUTION | KernelRuntime |
| KNOWLEDGE_GRAPH_UPDATE | MemoryKnowledgeRuntimeAdapter |
| MEMORY_UPDATE | MemoryKnowledgeRuntimeAdapter |
| PLANNING_UPDATE | PlanningRuntimeAdapter |
| REASONING_UPDATE | CognitiveRuntimeAdapter |
| **EXECUTION_UPDATE** | **(none)** |
| AUTOMATION_EVALUATION | AutomationRuntimeAdapter |
| PROJECTION_ASSEMBLY | ProjectionRuntimeAdapter |
| WORKSPACE_UPDATE | ProjectionRuntimeAdapter + WorkspaceRuntimeAdapter |

### Impact — MEDIUM-HIGH (corrected from LOW)

The original report classified this as "low severity" because "actual execution happens in earlier stages." This classification is incorrect. **OBJECT_RESOLUTION performs consequential mutations — creating UniversalObjects — in what is supposed to be an investigation/resolution stage:**

1. **Consequential mutation in OBJECT_RESOLUTION:** `KernelRuntime._resolve_object()` (core/kernel_runtime.py lines 179-211) creates `UniversalObject` instances, registers them in an in-memory registry, and mutates the pipeline context's object_id. This IS execution — not resolution.
2. **No authorization checked:** OBJECT_RESOLUTION runs with zero authorization checks. No `@require_permission`, no identity verification at the point of mutation. The only authorization is at the Flask route decorator level (`@require_permission`), which is bypassable when calling `process_intent()` programmatically.
3. **No persistence:** Created objects live only in KernelRuntime's in-memory `_registry` dict. They are NEVER written to the database. The `api_create_object` route handler that calls the pipeline also does NOT persist the object — it only updates workspace metadata (`sh_workspaces.updated_at`). Querying any production endpoint for the "created" object returns nothing.
4. **False completion risk:** The pipeline returns `state="completed"` with OBJECT_RESOLUTION marked "completed" and EXECUTION_UPDATE marked "noop". `os_adapter.py` line 51 evaluates `ctx.state == "completed"` as success. The caller sees a success response without knowing the object exists only in an in-memory registry not connected to production.
5. **Not idempotent:** Each `process_intent(intent="create_object", ...)` creates a new UniversalObject with a new object_id. No deduplication key, no idempotency check.

### Affected journeys

All journeys using `process_intent()` with intent "create_object" — the object creation happens in OBJECT_RESOLUTION, not EXECUTION_UPDATE, and is never persisted to production storage.

---

## 3. WORKSPACE_UPDATE — Dual Handler Registration (severity: corrected to MEDIUM)

### Finding: CONFIRMED — latent bug with API-response exposure

**Two adapters register for WORKSPACE_UPDATE:**
1. `ProjectionRuntimeAdapter` (registered first — projection_adapter.py)
2. `WorkspaceRuntimeAdapter` (registered second — adapters.py)

### The overwrite mechanism

In `runtime_pipeline.py:_execute_stage()` (line 239-248):

```python
merged_result: dict[str, Any] = {}
for name in runtime_names:
    runtime = self._runtimes.get(name)
    if runtime is None:
        continue
    result = runtime.process(ctx, stage)
    merged_result.update(result)  # ← SECOND HANDLER OVERWRITES FIRST ON KEY COLLISION
```

Both handlers return dicts with the following overlapping keys:

**"status"** — both return "completed" (no data loss)
**"updated_at"** — both set this; WorkspaceRuntimeAdapter overwrites ProjectionRuntimeAdapter's value (both are timestamps — actual impact depends on which consumer reads this field)
**"projection_id"** — ProjectionRuntimeAdapter sets the actual projection_id. WorkspaceRuntimeAdapter reads `projection.get("projection_id", "none")` and may set "none". **This is the bug** — the real projection_id can be overwritten.

### Impact — MEDIUM (corrected from LOW)

The original report classified this as "low severity, affecting trace metadata only." This understates the impact:

1. **API response exposure:** `os_adapter.py:process_intent()` (line 60-62) returns `runtime_results` which includes the merged result from WORKSPACE_UPDATE. The API response sent to the frontend can contain `projection_id: "none"` even when a real projection was assembled by ProjectionRuntimeAdapter. If any frontend component reads this field from the response, it receives incorrect data.
2. **Silent data loss in response:** No error or warning when workspace overwrites projection. The overwrite is silent and invisible in logs.
3. **Context still correct:** `PipelineContext.projection` is set separately and is not affected by the merged_result overwrite. The projection data is preserved in the context object but lost in the API response payload.

---

## 4. All Pipeline Guarantee Evaluation

| Guarantee | Status | Evidence |
|-----------|--------|----------|
| Identity propagation | **Partial** | identity_id passed through PipelineContext, but only 5/111 routes use the pipeline |
| Authorization at action point | **Partial** | Pipeline has no authorization checks. Route-level @require_permission exists |
| Tenant/workspace isolation | **Implemented at app layer** | Not enforced within pipeline stages |
| Evidence and provenance | **Not implemented in pipeline** | PipelineContext trace is in-memory only, not persisted |
| Idempotency/retry | **Not implemented** | No idempotency keys or retry logic in pipeline |
| State consistency | **Partial** | No transaction boundaries across stages |
| Transaction boundaries | **None** | Each stage manages its own DB session independently |
| Error propagation | **Stage failure stops pipeline** | Pipeline stops on first failed stage (line 211-214) |
| Timeout/cancellation | **Not implemented** | No timeout enforcement in execute() |
| Outcome persistence | **Not in pipeline** | sh_outcomes written by direct routes, not pipeline |
| Outcome verification | **Not implemented** | No comparison of intent vs actual outcome |
| Projection correctness | **See §3 above** | WORKSPACE_UPDATE key collision bug |
| Human-readable failure feedback | **Not in pipeline** | Errors returned as raw trace strings |

### False completion risk

**The pipeline can report "completed" state even when EXECUTION_UPDATE (which has no adapter) records "noop".** The outer `execute()` method at line 211-214 stops only on "failed" status. Since no stage fails, the pipeline completes with state="completed". A consumer inspecting `ctx.state == "completed"` would see success without realizing no actual execution occurred through the designated execution stage.

---

## 5. Component-Level Disposition

| Component | Status | Disposition |
|-----------|--------|-------------|
| `core/runtime_pipeline/pipeline.py` | Active, superseded architecture | **Adapt** — replace sequential stage iteration with functional composition per ADM-001 |
| `core/runtime_pipeline/adapters.py` (5 adapters) | Active, each wraps real runtime | **Retain unchanged** — adapter pattern is sound, only invocation mechanism changes |
| `core/runtime_pipeline/projection_adapter.py` | Active | **Retain with adaptation** — projection logic is valuable |
| `core/os.py` (ShunyaOS) | Active, wired to founder routes | **Adapt** — replace pipeline.execute() with functional composition |
| `core/kernel_runtime.py` | Active | **Integrate into Kernel** — core logic should not be a pipeline adapter |
| `core/identity_runtime.py` | Active | **Retain** — closest to functional model |
| `app/adapters/os_adapter.py` | Active, thin wrapper | **Retain** — valuable abstraction boundary |
| `app/founder/routes.py` | Active | **Retain** — will call new Kernel interface post-adaptation |

Key point: since only 4 of ~700 routes use the pipeline, the pipeline can be adapted without affecting most of the application. The adapter pattern used by `app/adapters/os_adapter.py` provides a clean abstraction boundary.

---

## 6. OBJECT_RESOLUTION — Consequential Mutation Analysis

This section addresses the Founder Directive requirement: trace every operation that mutates state, creates objects, sends communications, triggers an external action, or captures a decision within the pipeline.

### OBJECT_RESOLUTION (KernelRuntime) — the only consequential mutation in the pipeline

| Question | Answer | Evidence |
|----------|--------|----------|
| Does it perform consequential mutations? | **YES** | Creates `UniversalObject` instances via `KernelRuntime._resolve_object()` lines 185-211, registers them in `self._registry` dict, mutates `context.object_id` |
| Which service performs them? | **KernelRuntime** (core/kernel_runtime.py) — a runtime wrapping core/kernel/ object primitives |
| What authorization is checked? | **NONE** — KernelRuntime has zero authorization checks. No identity verification, no permission check, no tenant isolation |
| Is the operation idempotent? | **NO** — each call creates a new UniversalObject with a new `object_id`. No deduplication key |
| Is there an explicit decision or action record? | **NO** — no audit log, no decision trace, no event emitted. Only a StepRecord in the pipeline trace |
| Is the outcome persisted? | **NO** — objects exist only in KernelRuntime's in-memory `_registry` dict. Not written to sh_objects or any database |
| Is the result independently verified? | **NO** — pipeline accepts OBJECT_RESOLUTION's result without verification |
| Can a caller mistake object resolution for completed execution? | **YES** — `os_adapter.py` returns `success=True` when `ctx.state == "completed"` regardless of where the mutation happened. The pipeline trace shows 10/11 stages "completed" — the caller must inspect individual stages to see no execution occurred |

### Distinction: Legitimate state-driven composition vs misplaced responsibility

The adapter pattern itself is legitimate — a state-driven pipeline where each stage reads context, produces results, and passes them along is a valid compositional pattern. However, the current implementation is **misplaced responsibility**:

1. Object creation belongs in an execution stage, not a resolution stage. The stage is called "OBJECT_RESOLUTION" — its purpose is to RESOLVE (look up/find) an existing object, not CREATE one.
2. The fact that EXECUTION_UPDATE has no registered adapters means no actual execution ever happens through the designated execution stage. The pipeline is architecturally misconfigured.
3. The original "low severity" classification was incorrect because the mutation happens without authorization, persistence, audit, or idempotency.

### Other pipeline stages — mutation assessment

| Stage | Consequential Mutation? | Details |
|-------|----------------------|---------|
| INTENT_RESOLUTION | No | Returns intent metadata only |
| IDENTITY_RESOLUTION | No | IdentityRuntime resolves identity — read-only lookup |
| OBJECT_RESOLUTION | **YES** | Creates UniversalObjects (in-memory only, no authorization) |
| KNOWLEDGE_GRAPH_UPDATE | Unknown | MemoryKnowledgeRuntimeAdapter — needs source verification |
| MEMORY_UPDATE | Unknown | MemoryKnowledgeRuntimeAdapter — needs source verification |
| PLANNING_UPDATE | Unknown | PlanningRuntimeAdapter — needs source verification |
| REASONING_UPDATE | No | CognitiveRuntimeAdapter — reasoning calls, no state mutation |
| EXECUTION_UPDATE | No adapter | Stage has no registered adapters — always noop |
| AUTOMATION_EVALUATION | Unknown | AutomationRuntimeAdapter — runs async; could trigger external actions |
| PROJECTION_ASSEMBLY | No | ProjectionRuntimeAdapter — assembly, no external state change |
| WORKSPACE_UPDATE | Partial | Metadata returns; workspace state needs verification |

**Key finding:** OBJECT_RESOLUTION (KernelRuntime) is the only stage confirmed to create new objects, and it does so without authorization, persistence, audit, or idempotency. Other stages require further verification.

---

## 7. Summary (corrected)

Two confirmed defects (corrected severity):

1. **EXECUTION_UPDATE: no registered runtime** — **MEDIUM-HIGH severity**. OBJECT_RESOLUTION creates objects (consequential mutation) instead of EXECUTION_UPDATE. No authorization, no persistence, no audit, no idempotency. Objects created through the pipeline exist only in an in-memory registry never persisted to production storage.
2. **WORKSPACE_UPDATE: dual-handler key collision** — **MEDIUM severity**. projection_id overwrite in merged_result propagates to the API response payload, not just internal trace metadata.

Neither defect causes silent data persistence loss — but the EXECUTION_UPDATE defect means pipeline-created objects are NEVER stored in the database. The api_create_object handler receives a success response for an object that exists only in memory, then updates workspace metadata — but the object itself is not persisted.

The pipeline remains architecturally superseded by ADM-001's functional composition model. It powers only 4 of ~700 route handlers. The remaining ~696 routes handle execution directly, consistent with ADM-001's functional model: each route composes the services it needs rather than passing through mandatory stages.

The critical architectural finding is not that most routes bypass the pipeline — it's that **the 4 routes that DO use the pipeline receive a misleading success response**. The system reports success for work that is not persisted, not authorized, not audited, and not independently verifiable. From the route handler's perspective, the pipeline returns success but the created object exists nowhere.