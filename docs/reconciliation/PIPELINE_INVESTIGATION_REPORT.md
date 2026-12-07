# core/runtime_pipeline/ — Investigation Report

**Date:** 2026-12-07  
**HEAD:** 8e5e92d  
**Method:** Full source read + import/caller tracing

---

## Files in the directory

| File | Lines | Purpose | Status |
|------|-------|---------|--------|
| `__init__.py` | 19 | Public API re-export of pipeline.py symbols | Active |
| `pipeline.py` | 308 | Core orchestrator: PipelineStage, PipelineContext, RuntimeInterface, RuntimePipeline, StepRecord | Active |
| `adapters.py` | 445 | Five runtime adapters bridging external runtimes into the pipeline | Active |
| `projection_adapter.py` | 187 | Adapter bridging core/projection/ProjectionEngine | Active |

## Complete call graph

```
app/founder/routes.py
  → core/os.py (ShunyaOS.process_intent())
    → core/runtime_pipeline/pipeline.py (RuntimePipeline.execute())
      For each CANONICAL_STAGE (fixed order):
        → All adapters registered for that stage via RuntimeInterface.process(ctx)

app/founder/executive_home_service.py
  → get_os().health_check()
  → get_os().get_runtime("identity")

static/scripts/phase1_bootstrap.py, phase1_pipeline_trace.py,
  phase1_cognitive_count.py, phase1_unknown_intent.py
  → get_os().bootstrap()
  → get_os().process_intent()
```

## Adapters registered (from core/os.py)

| Stage | Adapters |
|-------|----------|
| INTENT_RESOLUTION | KernelRuntimeAdapter, CognitiveRuntimeAdapter |
| IDENTITY_RESOLUTION | IdentityRuntimeAdapter |
| OBJECT_RESOLUTION | KernelRuntimeAdapter |
| KNOWLEDGE_GRAPH_UPDATE | MemoryKnowledgeRuntimeAdapter |
| MEMORY_UPDATE | MemoryKnowledgeRuntimeAdapter |
| PLANNING_UPDATE | PlanningRuntimeAdapter |
| REASONING_UPDATE | CognitiveRuntimeAdapter |
| EXECUTION_UPDATE | No registered adapter |
| AUTOMATION_EVALUATION | AutomationRuntimeAdapter (async via asyncio.run) |
| PROJECTION_ASSEMBLY | ProjectionRuntimeAdapter |
| WORKSPACE_UPDATE | ProjectionRuntimeAdapter, WorkspaceRuntimeAdapter |

## Is it dead code?

**NO.** The pipeline is actively wired through:
- `app/founder/routes.py` — calls `ShunyaOS.process_intent()` for multiple founder API routes
- `app/founder/executive_home_service.py` — calls `get_os().health_check()`
- Bootstrap scripts — verify the pipeline boots

However, it was classified as "Designed" (not implemented) in OS Constitution §6.1, which was incorrect. It was built as a Phase L deliverable with 75+ tests across 3 test files.

## Architectural conflict (post ADM-001)

The pipeline implements a fixed sequential execution through CANONICAL_STAGES. This conflicts with ADM-001's functional composition model (`Execution = function(State, Intent, Evidence, Time)`). The code works, but its architecture is superseded.

## Component-level disposition

| Component | Current state | Disposition |
|-----------|---------------|-------------|
| `pipeline.py` — orchestration loop | Active, superseded architecture | **Retain with adaptation** — replace sequential stage execution with functional composition |
| `pipeline.py` — PipelineContext/StepRecord | Active, reusable data models | **Integrate into Kernel** — adapt into ExecutionContext for OS Kernel |
| `adapters.py` — all adapters | Active, each wraps a real runtime | **Retain unchanged** — adapter pattern is sound; only the invocation mechanism changes |
| `projection_adapter.py` | Active, wraps ProjectionEngine | **Retain unchanged** |
| `core/os.py` (ShunyaOS) | Active, pipeline orchestrator | **Retain with adaptation** — replace pipeline orchestration with Kernel functional composition |
| `core/kernel_runtime.py` | Active, kernel adapter | **Integrate into Kernel** — core kernel logic should not be an adapter |
| `core/identity_runtime.py` | Active, identity adapter | **Retain with adaptation** — runtime orchestration is sound |
| Test files (3 files, 75+ tests) | Active | **Retain** — adapt to new Kernel interface |
| Bootstrap scripts (4) | Development tools | **Retain** — useful for development verification |

## Recommendation

The adapter pattern and runtime wrappers are valuable. The sequential pipeline orchestration needs to be replaced with functional composition per ADM-001. This is a focused architectural adaptation, not a rewrite — the underlying runtime modules (Cognitive, MemoryKnowledge, Planning, etc.) are sound and should be preserved.