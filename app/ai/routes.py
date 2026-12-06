"""
SHUNYA AI — Chat API Route.

POST /api/v1/ai/chat — Unified AI chat endpoint using the provider registry
with automatic fallback chain: Groq → Gemini → OpenRouter → Cloudflare → HuggingFace → Local.
Supports optional web_search flag that fetches search results from /api/v1/search
and prepends them as system context.
"""
from flask import Blueprint, request, jsonify, g
import logging
import requests
from urllib.parse import quote
from app.authz.decorators import require_permission



logger = logging.getLogger(__name__)

ai_bp = Blueprint('ai', __name__, url_prefix='/api/v1/ai')


def _owned_conversation(conv_id):
    """Private conversations require identity ownership before any read/write."""
    from app.founder.models import FounderConversation
    from app.objects.legacy_models import ShunyaObject, Workspace
    conv = FounderConversation.query.filter_by(
        conv_id=conv_id, identity_id=str(g.identity_id)).first()
    if conv is None:
        return None
    obj = ShunyaObject.query.filter_by(object_id=conv.object_id).first()
    # Legacy orphan histories remain readable only by their recorded owner.
    # Writes require a valid canonical object separately in chat().
    if obj is not None:
        workspace = Workspace.query.filter_by(id=obj.workspace_id,
                    organization_id=g.current_org_id, status='active').first()
        if obj.is_deleted or obj.organization_id != g.current_org_id or workspace is None:
            return None
    return conv


def _safety_gate_error(text: str):
    """Evaluate the SHUNYA safety gate for an AI request.

    Identity/tenant come from the authenticated request context (g, then
    session). Returns None when the request may proceed, otherwise
    (payload_dict, status_code) — 403 blocked by policy, 503 fail-closed.
    """
    from flask import session
    from app.shunya.safety_governance import check_request_safety

    identity_id = str(
        getattr(g, "identity_id", "") or session.get("identity_id", "") or ""
    )
    tenant_id = (
        getattr(g, "current_org_id", None)
        or session.get("current_org_id")
        or session.get("tenant_id", 0)
        or 0
    )
    return check_request_safety(text, identity_id=identity_id, tenant_id=tenant_id)


@ai_bp.route('/research', methods=['POST'])
@require_permission('ai.use')
def research():
    """Universal research endpoint — uses the canonical research orchestrator.
    
    POST /api/v1/ai/research
    {
        "question": "...",
        "freshness_seconds": 3600,
        "capability": "research"
    }
    """
    data = request.get_json(silent=True) or {}
    question = data.get('question', '')
    if not question:
        return jsonify({'error': 'question is required'}), 400

    # SHUNYA Safety Governance gate
    safety_error = _safety_gate_error(str(question))
    if safety_error:
        return jsonify(safety_error[0]), safety_error[1]
    
    from flask import session
    tenant_id = session.get('tenant_id', 0)
    actor_id = session.get('identity_id', '')
    
    from core.intelligence.research import get_research_orchestrator
    orch = get_research_orchestrator()
    response = orch.research(
        question=question,
        tenant_id=tenant_id,
        actor_id=actor_id,
        freshness_seconds=data.get('freshness_seconds'),
        capability=data.get('capability'),
    )
    
    return jsonify({
        'request_id': response.request_id,
        'answer': response.answer,
        'summary': response.summary,
        'claims': [
            {
                'statement': c.statement,
                'status': c.status.value,
                'confidence': c.confidence,
                'detail': c.detail,
            }
            for c in response.claims
        ],
        'context_used': [
            {'source': s.source, 'type': s.type, 'detail': s.detail}
            for s in response.context_used
        ],
        'external_sources': [
            {'source': s.source, 'url': s.url, 'detail': s.detail}
            for s in response.external_sources_used
        ],
        'deterministic': response.deterministic_result is not None,
        'model_used': response.model_used,
        'provider_used': response.provider_used,
        'freshness_verified': response.freshness_verified,
        'freshness_ok': response.freshness_ok,
        'freshness_note': response.freshness_note,
        'degraded': response.degraded,
        'error': response.error,
        'duration_ms': response.duration_ms,
    })


@ai_bp.route('/explain', methods=['POST'])
@require_permission('ai.use')
def explain():
    """Explain a previous intelligence result.
    
    POST /api/v1/ai/explain
    {
        "request_id": "..."
    }
    """
    data = request.get_json(silent=True) or {}
    request_id = data.get('request_id', '')
    if not request_id:
        return jsonify({'error': 'request_id is required'}), 400

    # SHUNYA Safety Governance gate (explains the previous result)
    safety_error = _safety_gate_error(
        f"{data.get('question', '')} {data.get('target_claim', '')}"
    )
    if safety_error:
        return jsonify(safety_error[0]), safety_error[1]
    
    from flask import session
    tenant_id = session.get('tenant_id', 0)
    
    from core.intelligence.explain import ExplanationService
    from core.intelligence import get_intelligence_service
    service = ExplanationService()
    
    # For now, explain a fresh research result
    # (In production, this would look up a stored response by request_id)
    from core.intelligence import IntelligenceRequest, IntelligenceCapability
    question = data.get('question', 'Explain the previous result')
    req = IntelligenceRequest(question=question, request_id=request_id, tenant_id=tenant_id)
    iq = get_intelligence_service()
    response = iq.process(req)
    
    explanations = service.explain_response(response)
    return jsonify({
        'explanations': [
            {
                'claim': e.claim,
                'status': e.status,
                'conclusion': e.conclusion[:300],
                'evidence_count': e.evidence_count,
                'governed_evidence_count': e.governed_evidence_count,
                'external_evidence_count': e.external_evidence_count,
                'confidence': e.confidence,
                'confidence_known': e.confidence_known,
                'freshness_verified': e.freshness_verified,
                'freshness_ok': e.freshness_ok,
                'freshness_note': e.freshness_note,
                'assumptions': e.assumptions,
                'conflicts': e.conflicts,
                'missing_information': e.missing_information,
                'model_used': e.model_used,
                'provider_used': e.provider_used,
            }
            for e in explanations
        ],
    })


@ai_bp.route('/correct', methods=['POST'])
@require_permission('ai.use')
def correct():
    """Correct a previous intelligence conclusion.
    
    POST /api/v1/ai/correct
    {
        "request_id": "...",
        "target_claim": "...",
        "corrected_value": "...",
        "reason": "..."
    }
    """
    data = request.get_json(silent=True) or {}
    target_claim = data.get('target_claim', '')
    corrected_value = data.get('corrected_value', '')
    
    if not target_claim or not corrected_value:
        return jsonify({'error': 'target_claim and corrected_value are required'}), 400

    # SHUNYA Safety Governance gate
    safety_error = _safety_gate_error(f"{target_claim} {corrected_value}")
    if safety_error:
        return jsonify(safety_error[0]), safety_error[1]
    
    from flask import session
    tenant_id = session.get('tenant_id', 0)
    actor_id = session.get('identity_id', '')
    
    from core.intelligence.correction import (
        CorrectionService, CorrectionRecord, CorrectionType,
    )
    service = CorrectionService()
    
    correction = CorrectionRecord(
        correction_type=CorrectionType.FACTUAL,
        target_claim=target_claim,
        original_value=data.get('original_value', ''),
        corrected_value=corrected_value,
        reason=data.get('reason', ''),
        tenant_id=tenant_id,
        actor_id=actor_id,
    )
    
    valid, reason = service.validate_correction(correction, tenant_id)
    if not valid:
        return jsonify({'error': reason}), 403
    
    cid = service.record_correction(correction)
    return jsonify({
        'correction_id': cid,
        'target_claim': target_claim,
        'corrected_value': corrected_value,
        'original_value': correction.original_value,
        'tenant_id': tenant_id,
    })


@ai_bp.route('/preference', methods=['POST'])
@require_permission('ai.use')
def preference():
    """Record a user preference.
    
    POST /api/v1/ai/preference
    {
        "key": "risk_threshold",
        "value": "high",
        "scope": "user"
    }
    """
    data = request.get_json(silent=True) or {}
    key = data.get('key', '')
    value = data.get('value', '')
    
    if not key or not value:
        return jsonify({'error': 'key and value are required'}), 400

    # SHUNYA Safety Governance gate
    safety_error = _safety_gate_error(f"{key} {value}")
    if safety_error:
        return jsonify(safety_error[0]), safety_error[1]
    
    from flask import session
    tenant_id = session.get('tenant_id', 0)
    actor_id = session.get('identity_id', '')
    
    from core.intelligence.correction import CorrectionService, PreferenceRecord
    service = CorrectionService()
    
    pref = PreferenceRecord(
        key=key,
        value=value,
        tenant_id=tenant_id,
        actor_id=actor_id,
        scope=data.get('scope', 'tenant'),
    )
    
    pid = service.record_preference(pref)
    return jsonify({
        'preference_id': pid,
        'key': key,
        'value': value,
        'scope': pref.scope,
        'tenant_id': tenant_id,
    })


@ai_bp.route('/outcome', methods=['POST'])
@require_permission('ai.use')
def outcome():
    """Record an observed outcome for a recommendation.
    
    POST /api/v1/ai/outcome
    {
        "recommendation_id": "...",
        "action_taken": "accepted",
        "result": "success",
        "outcome_description": "..."
    }
    """
    data = request.get_json(silent=True) or {}
    recommendation_id = data.get('recommendation_id', '')
    if not recommendation_id:
        return jsonify({'error': 'recommendation_id is required'}), 400
    
    from flask import session
    tenant_id = session.get('tenant_id', 0)
    actor_id = session.get('identity_id', '')
    
    from core.intelligence.correction import CorrectionService, OutcomeRecord
    service = CorrectionService()
    
    outcome = OutcomeRecord(
        recommendation_id=recommendation_id,
        recommendation_summary=data.get('recommendation_summary', ''),
        action_taken=data.get('action_taken', 'unknown'),
        result=data.get('result', 'unknown'),
        outcome_description=data.get('outcome_description', ''),
        tenant_id=tenant_id,
        actor_id=actor_id,
    )
    
    oid = service.record_outcome(outcome)
    return jsonify({
        'outcome_id': oid,
        'recommendation_id': recommendation_id,
        'action_taken': outcome.action_taken,
        'result': outcome.result,
    })


@ai_bp.route('/chat', methods=['POST'])
@require_permission('ai.use')
def chat():
    """Send a chat completion request. Auto-fallsback through provider chain on failure."""
    data = request.get_json(silent=True) or {}
    messages = data.get('messages', [])
    temperature = data.get('temperature', 0.7)
    max_tokens = data.get('max_tokens', 1024)
    web_search = data.get('web_search', False)
    # User AI preference (persisted via PUT /api/v1/profile/ai-preference).
    # Advisory only: the kernel/orchestrator still selects the final provider
    # chain, and this is threaded through as request metadata for policy/audit.
    preferred_provider = (data.get('preferred_provider') or '').strip()
    preferred_model = (data.get('preferred_model') or '').strip()

    if not messages:
        return jsonify({'error': 'messages is required'}), 400

    # Resolve the authenticated context once; never use shared synthetic objects.
    from flask import session as flask_session
    from app import db as _db
    from app.founder.models import FounderConversation, FounderMessage
    from app.objects.legacy_models import ShunyaObject, Workspace
    from core.object_service import get_object_service
    import uuid as _uuid
    identity_id = str(g.identity_id)
    tenant_id = g.current_org_id
    conversation_id = data.get('conversation_id')
    conv_object_id = data.get('object_id', '')
    if not isinstance(messages, list) or any(
            not isinstance(m, dict) or not isinstance(m.get('content'), str)
            or m.get('role') not in ('user', 'human', 'assistant', 'system') for m in messages):
        return jsonify({'error': 'messages must contain valid role and text content'}), 400
    user_messages = [m for m in messages if m['role'] in ('user', 'human')]
    if not user_messages:
        return jsonify({'error': 'A user message is required'}), 400

    # ── SHUNYA Safety Governance gate ─────────────────────────────────
    # Runs BEFORE any persistence or inference side effect. Blocked or
    # fail-closed (503) requests never touch the conversation store.
    from app.shunya.safety_governance import check_request_safety
    user_text_for_safety = "\n".join(
        m.get('content', '') for m in user_messages[-3:]
    ).strip()
    safety_error = check_request_safety(
        user_text_for_safety,
        identity_id=str(getattr(g, 'identity_id', '') or ''),
        tenant_id=getattr(g, 'current_org_id', None) or 0,
    )
    if safety_error:
        safety_error[0]['conversation_id'] = data.get('conversation_id') or ''
        return jsonify(safety_error[0]), safety_error[1]
    conv = None
    persisted = False
    try:
        if conversation_id:
            conv = _owned_conversation(conversation_id)
            if conv is None:
                return jsonify({'error': 'Conversation not found'}), 404
            conv_object_id = conv.object_id
        obj = None
        if conv_object_id:
            obj = ShunyaObject.query.filter_by(object_id=conv_object_id,
                    organization_id=tenant_id, is_deleted=False).first()
            if obj is None:
                return jsonify({'error': 'Conversation object not available in this organization'}), 404
        workspace_id = obj.workspace_id if obj else (
            data.get('workspace_id') or flask_session.get('workspace_id'))
        # A malformed identifier must be rejected before it reaches any query
        # (SQLAlchemy would otherwise bind a non-string type and fail later as
        # a misleading 503 "persistence failed" instead of a 400 client error).
        if workspace_id is not None and not isinstance(workspace_id, str):
            return jsonify({'error': 'workspace_id must be a string'}), 400
        workspaces = Workspace.query.filter_by(organization_id=tenant_id, status='active')
        workspace = None
        if workspace_id:
            workspace = workspaces.filter_by(id=workspace_id).first()
        else:
            candidates = workspaces.limit(2).all()
            workspace = candidates[0] if len(candidates) == 1 else None
        # Personal-scope resolution: a verified user with only a personal
        # workspace (no organization) must still be able to use AI chat. The
        # canonical personal workspace (created at email verification) is owned
        # by the TeamMember and keyed by identity — not by organization_id.
        if workspace is None:
            from app.workspace.models import Workspace as CanonicalWorkspace
            from app.workspace.models import WorkspaceType, WorkspaceMembership
            ident_str = str(identity_id)

            # An EXPLICIT workspace request that does not resolve must fail
            # closed. Silently substituting an unrelated personal workspace
            # let an AI request run outside the workspace the caller named and
            # then surfaced an authorization contradiction as HTTP 503.
            requested_ws = data.get('workspace_id') or flask_session.get('workspace_id')
            if requested_ws is not None and not isinstance(requested_ws, str):
                return jsonify({'error': 'workspace_id must be a string'}), 400
            if requested_ws:
                owned = CanonicalWorkspace.query.filter_by(id=requested_ws, status='active').first()
                allowed = False
                if owned is not None:
                    if str(owned.owner_identity_id) == ident_str:
                        allowed = True
                    else:
                        allowed = WorkspaceMembership.query.filter_by(
                            workspace_id=owned.id, identity_id=ident_str, is_active=True
                        ).first() is not None
                if not allowed:
                    return jsonify({'error': 'Workspace not found or not accessible'}), 400
            # Identity reconciliation: session may carry the email (no-org
            # users) while the workspace owner_identity_id is the numeric
            # TeamMember id (see auth_routes._ensure_personal_workspace).
            from app.auth import TeamMember
            identity_ids = {ident_str}
            tm = None
            if "@" in ident_str:
                tm = TeamMember.query.filter_by(email=ident_str.lower()).first()
            else:
                try:
                    tm = _db.session.get(TeamMember, int(ident_str))
                except (TypeError, ValueError):
                    tm = None
            if tm is not None:
                identity_ids.add(str(tm.id))
                identity_ids.add(tm.email or "")
            identity_ids.discard("")
            ws = CanonicalWorkspace.query.filter(
                CanonicalWorkspace.owner_identity_id.in_(identity_ids),
                CanonicalWorkspace.workspace_type == WorkspaceType.PERSONAL.value,
                CanonicalWorkspace.status == "active",
            ).first()
            if ws is None:
                membership = WorkspaceMembership.query.filter(
                    WorkspaceMembership.identity_id.in_(identity_ids) |
                    WorkspaceMembership.email.in_(identity_ids),
                    WorkspaceMembership.is_active.is_(True),
                ).first()
                ws = CanonicalWorkspace.query.filter_by(
                    id=membership.workspace_id, status="active"
                ).first() if membership else None
            if ws is not None:
                # Bridge the canonical workspace to the legacy sh_workspaces row
                # the rest of this handler writes conversation objects against.
                # Create it (persistently) when it does not yet exist.
                workspace = Workspace.query.filter_by(
                    id=ws.workspace_id
                ).first()
                if workspace is None:
                    workspace = Workspace(
                        id=ws.workspace_id[:20], name=ws.name,
                        workspace_type="personal",
                        organization_id=tenant_id if tenant_id else None,
                        created_by=identity_id, status='active',
                    )
                    _db.session.add(workspace)
                    _db.session.flush()
        if workspace is None:
            return jsonify({'error': 'Select an active workspace for this organization'}), 400
        if conv is None:
            conversation_id = f"conv_{_uuid.uuid4().hex[:16]}"
            if tenant_id:
                # Organization scope: canonical object + conversation rows.
                if obj is None:
                    created = get_object_service().create(
                        object_type='conversation', name=user_messages[-1]['content'][:100],
                        organization_id=tenant_id, workspace_id=workspace.id,
                        created_by=identity_id, data={}, identity_id=identity_id,
                        # G1.24: the AI created this container on the user's
                        # behalf — recorded as such rather than as a user write.
                        provenance="ai")
                    conv_object_id = created['object_id']
                # FK: founder_conversations.object_id references sh_objects.object_id (canonical).
                # The ShunyaObject was created via ObjectService.create() above (or existed
                # from a prior canonical path), so the FK target row is present. No separate
                # FounderObject row is needed — the legacy founder_objects store is retired
                # per R6B-2 (GATE 7: zero production writes).
                conv = FounderConversation(conv_id=conversation_id, object_id=conv_object_id,
                        title=user_messages[-1]['content'][:100], identity_id=identity_id, status='active')
                _db.session.add(conv)
                _db.session.flush()
                persisted = True
            else:
                # Personal scope (no org): identity-keyed persistence only.
                # founder_conversations.object_id is NOT NULL with an FK to
                # sh_objects.object_id and ObjectService fail-closes on
                # organization_id=None, so no canonical object/conversation row
                # exists for a personal-only identity. This mirrors
                # core/intelligence_runtime/conversation_bridge, which skips
                # persistence (in-memory conversation continues) when no
                # org/workspace context can be resolved.
                conv_object_id = None
                persisted = False
        elif conv is not None:
            persisted = True
            conv_object_id = conv.object_id
        # Request history is context, not permission to replay all prior writes.
        if persisted:
            _db.session.add(FounderMessage(conv_id=conversation_id, role='human',
                                          content=user_messages[-1]['content']))
            _db.session.commit()
    except Exception:
        _db.session.rollback()
        logger.exception('Conversation persistence failed before inference')
        return jsonify({'error': 'Could not save your message. Please retry.',
                        'conversation_id': conversation_id}), 503

    # ── Web Search Integration ──
    # When web_search is true, extract the last user message, call the search
    # function directly (in-process, no HTTP loop) and prepend results as
    # system context before sending to the AI provider.
    if web_search:
        try:
            # Find the last user message to use as search query
            last_user_msg = ''
            for m in reversed(messages):
                if m.get('role') == 'user':
                    last_user_msg = m.get('content', '')[:200]
                    break

            if last_user_msg:
                # Use in-process search (avoids auth/Session issues of HTTP loopback)
                from app.search.routes import _web_search
                results = _web_search(last_user_msg, max_results=5)

                if results:
                    context_parts = [f"Web search results for '{last_user_msg}':"]
                    for r in results[:5]:
                        title = r.get('title', '')
                        snippet = r.get('snippet', '')
                        url = r.get('url', r.get('id', ''))
                        context_parts.append(f"- {title}: {snippet} ({url})")

                    context = '\n'.join(context_parts)

                    # Prepend as a system message
                    sys_idx = -1
                    for i, m in enumerate(messages):
                        if m.get('role') == 'system':
                            sys_idx = i
                            break

                    if sys_idx >= 0:
                        messages.insert(sys_idx + 1, {
                            'role': 'system',
                            'content': context
                        })
                    else:
                        messages.insert(0, {
                            'role': 'system',
                            'content': context
                        })
        except Exception as e:
            logger.warning(f'AI web search integration failed: {e}')
            # Non-critical — continue with the original messages

    # ── Canonical SHUNYAAI Kernel Inference ──
    # PRIMARY: IntelligenceRuntime kernel (intent→context→memory→retrieval→reasoning→planning)
    # FALLBACK: InferenceOrchestrator (classify→policy→select→execute→observe)
    # No tertiary fallback — the orchestrator handles its own provider chain internally
    # (Phase 1.3 consolidation: single provider chain via InferenceOrchestrator).
    last_error = ''
    result = None
    provider_name = ''

    # Extract the last user message for the kernel
    input_text = ''
    for m in reversed(messages):
        if m.get('role') == 'user':
            input_text = m.get('content', '')
            break

    # 1) Try the canonical IntelligenceRuntime kernel first (single orchestration layer)
    if input_text:
        try:
            from core.intelligence_runtime.integration import ask as kernel_ask
            kernel_resp = kernel_ask(
                query=input_text,
                session_id=conversation_id or 'ai_chat',
                module_key='',
                workspace=workspace.id,
                object_type=data.get('object_type', ''),
                object_id=conv_object_id,
                identity_id=identity_id,
                tenant_id=str(tenant_id),
                user_role=str(flask_session.get('user_role', '')),
                workspace_type='organization' if flask_session.get('current_org_id') else 'personal',
            )
            if kernel_resp and kernel_resp.get('content'):
                result = {
                    'content': kernel_resp['content'],
                    'model': kernel_resp.get('model', 'shunyaai-kernel'),
                    'provider': kernel_resp.get('provider', 'shunyaai'),
                    'usage': {},
                    'finish_reason': 'stop',
                    '_kernel_trace': kernel_resp.get('trace'),
                }
                provider_name = 'shunyaai'
        except Exception as e:
            last_error = str(e)
            logger.warning(f'SHUNYAAI kernel failed, falling back to orchestrator: {last_error}')

    # 2) Fallback: InferenceOrchestrator (canonical routing with internal provider chain)
    if result is None and input_text:
        try:
            from core.inference_orchestrator import (
                get_orchestrator, OrchestratorRequest,
            )
            orch = get_orchestrator()
            orch_request = OrchestratorRequest(
                input_text=input_text,
                session_id=conversation_id or 'ai_chat',
                temperature=temperature,
                max_tokens=max_tokens,
                request_type='chat',
                conversation_history=messages[:-1],
                metadata={
                    'workspace_id': str(workspace.id) if workspace else '',
                    'object_type': data.get('object_type', ''),
                    'object_id': str(conv_object_id) if conv_object_id else '',
                    'identity_id': identity_id,
                    'tenant_id': str(tenant_id),
                    'user_role': str(flask_session.get('user_role', '')),
                    'workspace_type': 'organization' if flask_session.get('current_org_id') else 'personal',
                    'preferred_provider': preferred_provider,
                    'preferred_model': preferred_model,
                },
            )
            orch_response = orch.process(orch_request)
            if orch_response.success:
                result = {
                    'content': orch_response.content or '',
                    'model': orch_response.model or 'unknown',
                    'provider': orch_response.provider or 'orchestrator',
                    'usage': orch_response.usage or {},
                    'finish_reason': orch_response.finish_reason or 'stop',
                    '_orchestrator_pipeline': (
                        [s.to_dict() for s in orch_response.pipeline]
                        if orch_response.pipeline else []
                    ),
                }
                provider_name = orch_response.provider or 'orchestrator'
            else:
                last_error = orch_response.error or 'Orchestrator returned no success'
                logger.warning(f'Orchestrator fell through: {last_error}')
        except Exception as e:
            last_error = str(e)
            logger.warning(f'Orchestrator failed: {last_error}')

    if result is None:
        return jsonify({
            'error': f'All providers unavailable. Last error: {last_error}',
            'model': 'none',
            'fallback': True,
        }), 503

    # ── Output-side safety gate ───────────────────────────────────────
    # Model output must never carry prohibited content or policy-override
    # language. A blocked response is discarded before any side effect
    # (evidence, outcome, conversation) is written.
    from app.shunya.safety_governance import check_output_safety
    output_verdict = check_output_safety(result.get('content', '') or '')
    if not output_verdict.allowed:
        logger.warning(
            'AI output blocked by SHUNYA safety policy: pattern=%s',
            output_verdict.blocked_pattern,
        )
        return jsonify({
            'error': 'Response blocked by SHUNYA safety policy',
            'content': '',
            'safety': output_verdict.to_dict(),
            'conversation_id': conversation_id,
        }), 403

    # ── Side Effects (preserved after canonical inference) ──
    # PHASE 2A: Evidence log for AI response
    try:
        from app.evidence.service import log_evidence
        log_evidence(
            action="ai_response",
            source=result.get('provider', provider_name or 'unknown'),
            confidence=0.92,
            evidence_type="ai",
            inputs={"model": result.get('model', 'unknown'), "messages_count": len(messages)},
            outputs={
                "finish_reason": result.get('finish_reason', 'stop'),
                "fallback_used": False,
            },
        )
        from app import db
        db.session.commit()
    except Exception:
        pass
    # PHASE 2C: Cortex observation for AI response
    try:
        from app.intelligence.cortex_bridge import observe_ai_response
        observe_ai_response(
            provider=result.get('provider', 'unknown'),
            model=result.get('model', 'unknown'),
            confidence=0.92,
            fallback_used=False,
        )
    except Exception:
        pass
    # PHASE 3: Command lifecycle — create execution for meaningful commands
    execution_info = None
    _chat_conv_id = conversation_id or data.get('conversation_id')
    try:
        from app.ai.command_lifecycle import _is_command_message, create_execution_for_command
        from flask import session as flask_session
        last_user_msg = ''
        for m in reversed(messages):
            if m.get('role') == 'user':
                last_user_msg = m.get('content', '')
                break
        is_cmd, action_type = _is_command_message(last_user_msg)
        if is_cmd:
            execution_info = create_execution_for_command(
                user_message=last_user_msg,
                ai_response=result.get('content', ''),
                conversation_id=conversation_id,
                tenant_id=tenant_id,
                identity_id=identity_id,
            )
    except Exception as e:
        logger.warning(f'AI command lifecycle error: {e}')

    # PHASE 4: Create Outcome record for this chat turn
    chat_outcome_id = None
    try:
        from app.execution.models import Outcome as _Outcome
        from app import db as _db3
        import uuid as _uuid3
        from datetime import datetime, timezone

        chat_outcome_id = f"o{_uuid3.uuid4().hex[:11]}"
        chat_outcome = _Outcome(
            outcome_id=chat_outcome_id,
            identity_id=flask_session.get('identity_id', flask_session.get('user_id', 'anonymous')),
            intention=last_user_msg[:500] if last_user_msg else 'AI chat',
            state={
                'type': 'chat_response',
                'source': 'ai_chat',
                'source_id': conversation_id,
                'conversation_id': conversation_id,
                'description': (result.get('content', '') or '')[:2000],
            },
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        _db3.session.add(chat_outcome)
        _db3.session.commit()
    except Exception as e_out:
        logger.warning(f'Chat outcome persistence error: {e_out}')
        chat_outcome_id = None

    response_data = {
        'content': result.get('content', ''),
        'model': result.get('model', 'unknown'),
        'provider': result.get('provider', 'unknown'),
        'usage': result.get('usage', {}),
        'finish_reason': result.get('finish_reason', 'stop'),
        'fallback': False,
        'outcome_id': chat_outcome_id,
    }
    if result.get('_orchestrator_pipeline'):
        response_data['orchestrator_pipeline'] = result['_orchestrator_pipeline']
    if result.get('_kernel_trace'):
        response_data['kernel_trace'] = result['_kernel_trace']
    if execution_info:
        response_data['command'] = {
            'outcome_id': execution_info.get('outcome_id'),
            'task_id': execution_info.get('task_id'),
            'drilldown': execution_info.get('drilldown'),
            'stage': execution_info.get('stage'),
            'requires_approval': execution_info.get('requires_approval', False),
        }
        # G1.37 H-03: a consequential command is NOT accepted/executed — say so
        # plainly rather than letting the user believe the action was taken.
        if execution_info.get('requires_approval'):
            response_data['approval_required'] = True
            response_data['message'] = (
                "Nothing has been executed. This is a consequential action and "
                "requires your explicit approval before it can run."
            )
    # Persist AI response to conversation
    response_data['conversation_id'] = conversation_id
    try:
        from app.founder.models import FounderMessage
        from app import db as _db2
        ai_content = result.get('content', '')
        if ai_content and persisted:
            fm = FounderMessage(
                conv_id=conversation_id,
                role='assistant',
                content=ai_content,
            )
            _db2.session.add(fm)
            _db2.session.commit()
    except Exception as e_ai:
        _db.session.rollback()
        logger.exception('Conversation response persistence failed')
        return jsonify({'error': 'The response could not be saved. Please retry.',
                        'conversation_id': conversation_id}), 503
    return jsonify(response_data)


@ai_bp.route('/conversations', methods=['GET'])
@require_permission('ai.use')
def list_conversations():
    """List recent conversations for the current identity."""
    from flask import session as flask_session
    identity_id = str(flask_session.get('identity_id', flask_session.get('user_id', '')))
    if not identity_id:
        return jsonify({'success': False, 'error': 'Not authenticated'}), 401
    try:
        from app.founder.models import FounderConversation
        convs = FounderConversation.query.filter_by(identity_id=identity_id)\
            .order_by(FounderConversation.updated_at.desc()).limit(50).all()
        return jsonify({
            'success': True,
            'data': [c.to_dict() for c in convs if _owned_conversation(c.conv_id) is not None],
        })
    except Exception as e:
        logger.warning(f'List conversations error: {e}')
        return jsonify({'success': False, 'error': 'Conversation history is unavailable'}), 503


@ai_bp.route('/conversations/<conv_id>', methods=['GET'])
@require_permission('ai.use')
def get_conversation(conv_id):
    """Get a conversation with its messages."""
    try:
        from app.founder.models import FounderConversation, FounderMessage
        conv = _owned_conversation(conv_id)
        if not conv:
            return jsonify({'error': 'Conversation not found'}), 404
        msgs = FounderMessage.query.filter_by(conv_id=conv_id)\
            .order_by(FounderMessage.created_at.asc()).all()
        return jsonify({
            'success': True,
            'data': {
                'conversation': conv.to_dict(),
                'messages': [m.to_dict() for m in msgs],
            }
        })
    except Exception as e:
        logger.warning(f'Get conversation error: {e}')
        return jsonify({'error': str(e)}), 500


@ai_bp.route('/conversations/<conv_id>/outputs', methods=['GET'])
@require_permission('ai.use')
def get_conversation_outputs(conv_id):
    """Get outcomes (outputs) linked to an AI conversation.

    Queries Outcome records where state['source'] == 'ai_chat'
    and state['source_id'] == conv_id. Returns the outcomes
    alongside the conversation metadata.

    GET /api/v1/ai/conversations/<conv_id>/outputs
    """
    try:
        from app.execution.models import Outcome
        from app.founder.models import FounderConversation
        from sqlalchemy import text

        conv = _owned_conversation(conv_id)
        if not conv:
            return jsonify({'error': 'Conversation not found'}), 404

        # Query outcomes where state->>'source' = 'ai_chat' and state->>'source_id' = conv_id
        outcomes = Outcome.query.filter(
            Outcome.state['source'].as_string() == 'ai_chat',
            Outcome.state['source_id'].as_string() == conv_id,
            Outcome.identity_id == str(g.identity_id),
        ).order_by(Outcome.created_at.desc()).all()

        return jsonify({
            'success': True,
            'data': {
                'conversation': conv.to_dict(),
                'outcomes': [o.to_dict() for o in outcomes],
                'count': len(outcomes),
            }
        })
    except Exception as e:
        logger.warning(f'Get conversation outputs error: {e}')
        return jsonify({'success': False, 'error': 'Conversation outputs are unavailable'}), 503


@ai_bp.route('/save-output', methods=['POST'])
@require_permission('ai.use')
def save_output():
    """Save an AI response as an actionable organisational object.

    POST /api/v1/ai/save-output
    {
        "conversation_id": "conv_xxx",
        "content": "AI response text to save",
        "output_type": "task|note|proposal|document",
        "title": "Optional title"
    }

    Creates an Outcome + ExecutionLog entry so the output is
    discoverable through execution visibility APIs.
    """
    data = request.get_json(silent=True) or {}
    conversation_id = data.get('conversation_id', '')
    # Standalone outputs are valid; a supplied conversation must be owned.
    if conversation_id and _owned_conversation(conversation_id) is None:
        return jsonify({'error': 'Conversation not found'}), 404
    content = data.get('content', '').strip()
    output_type = data.get('output_type', 'task')
    title = data.get('title', '') or content[:80]

    if not content:
        return jsonify({'error': 'content is required'}), 400

    from flask import session as flask_session
    tenant_id = flask_session.get('tenant_id', flask_session.get('current_org_id', 0))
    identity_id = str(flask_session.get('identity_id', flask_session.get('user_id', '')))

    try:
        from app.execution.models import Outcome
        from app import db as _db
        import uuid as _uuid
        from datetime import datetime, timezone

        outcome_id = f"o{_uuid.uuid4().hex[:11]}"
        now = datetime.now(timezone.utc)

        outcome = Outcome(
            outcome_id=outcome_id,
            identity_id=identity_id or 'anonymous',
            intention=title[:500],
            state={
                'type': output_type or 'task',
                'conversation_id': conversation_id,
                'source_id': conversation_id,
                'description': content[:2000],
                'source': 'ai_chat',
            },
            created_at=now,
            updated_at=now,
        )
        _db.session.add(outcome)
        _db.session.commit()

        return jsonify({
            'success': True,
            'data': {
                'outcome_id': outcome_id,
                'type': output_type or 'task',
                'title': title,
                'conversation_id': conversation_id,
            }
        })
    except Exception as e:
        logger.error(f'Save output error: {e}')
        return jsonify({'error': str(e)}), 500