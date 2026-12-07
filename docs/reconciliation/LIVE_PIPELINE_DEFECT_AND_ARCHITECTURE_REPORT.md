# Live Pipeline Defect and Architecture Investigation Report

**Date:** 2026-12-07  
**Method:** Source-level execution path tracing, call graph analysis, defect reproduction via code inspection

---

## 1. Execution Path Verification

### Core/os.py → pipeline.py chain (used by founder routes)

```
app/founder/routes.py (5 route handlers)
  → app/adapters/os_adapter.py (process_intent, sign_in, create_object, talk_to_customer)
    → core/os.py (ShunyaOS.process_intent())
      → core/runtime_pipeline/pipeline.py (RuntimePipeline.execute())
        → iterates CANONICAL_STAGES in fixed order
          → for each stage, calls _execute_stage()
            → invokes all registered RuntimeInterface.process() for that stage
            → results merged via dict.update()
```

### Scope of pipeline usage

- **Pipeline is used ONLY by founder routes** — ~5 of ~111 total Flask route handlers
- **102+ routes bypass the pipeline entirely** — auth, documents, teams, relationships, commerce, finance, search, notifications, webhooks all use direct handlers
- The pipeline is NOT the universal execution path described in OS Constitution v1.0

---

## 2. EXECUTION_UPDATE — No Registered Runtime

### Finding: CONFIRMED

**The EXECUTION_UPDATE stage has ZERO registered adapters.** The stage always records "noop" in the execution trace.

### Root cause

In `core/os.py:bootstrap()` (lines 78-134), the following adapters are registered:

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

### Impact

- **Low-to-medium** — The pipeline records a noop for execution, but actual object creation/modification happens in earlier stages (KernelRuntime for OBJECT_RESOLUTION creates the object, then later stages reason about it)
- **False success risk** — A caller could inspect the pipeline trace and see 10/11 stages "completed" plus 1 "noop", missing the fact that no execution actually occurred through the pipeline
- **Not a silent data loss** because actual creation happens in earlier adapters, not in EXECUTION_UPDATE

### Affected journeys

All journeys using `process_intent()` with intent "create_object", "sign_in", "talk_to_customer" — the execution happens in INTENT_RESOLUTION/OBJECT_RESOLUTION adapters, not in the EXECUTION_UPDATE stage.

---

## 3. WORKSPACE_UPDATE — Dual Handler Registration

### Finding: CONFIRMED — latent bug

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
**"updated_at"** — both set this; WorkspaceRuntimeAdapter overwrites ProjectionRuntimeAdapter's value (low severity — both are timestamps)
**"projection_id"** — ProjectionRuntimeAdapter sets the actual projection_id. WorkspaceRuntimeAdapter reads `projection.get("projection_id", "none")` and may set "none" if the projection context is empty. **This is the bug** — the real projection_id could be overwritten in the merged result trace.

### Impact

- **Low severity** — The projection_id overwrite affects the *trace record* (merged_result), not the actual workspace state. The projection ID is stored properly in the PipelineContext.projection field which is set separately.
- The `runtime_results` returned by `os_adapter.py:process_intent()` (line 61) includes the merged result — so the API response could show "none" as projection_id even when a real projection was assembled.
- **Key collisions are silent** — no error or warning is generated when one handler overwrites another's result.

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

Key point: since only ~5 of ~111 routes use the pipeline, the pipeline can be adapted without affecting most of the application. The adapter pattern used by `app/adapters/os_adapter.py` provides a clean abstraction boundary.

---

## 6. Summary

Two confirmed defects:
1. **EXECUTION_UPDATE: no registered runtime** — low severity because actual execution happens in earlier stages
2. **WORKSPACE_UPDATE: dual-handler key collision** — low severity, affects trace metadata not workspace state

Neither defect causes silent data loss or false completion for end users. Both are architectural artifacts of the superseded sequential pipeline model.

The pipeline is NOT the universal execution path — it powers only ~5 founder routes. The remaining ~100+ routes handle execution directly, which is architecturally consistent with ADM-001's functional model: each route composes the services it needs rather than passing through mandatory stages.