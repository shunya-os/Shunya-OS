"""
AI Command Lifecycle — bridges AI chat to durable execution state.

When a user submits a meaningful command through AI chat (not just a question),
this module creates canonical Outcome records so the work is discoverable
through /api/v1/execution/outputs and /api/v1/execution/work.

G1.37 H-03 remediation — TRUTHFUL acceptance:

A detected command keyword is NOT consent. A consequential command
(money movement, external send, approval, destructive/irreversible action)
must NOT be recorded as accepted or in-progress. For those, the Outcome is
recorded with stage ``awaiting_approval`` (the canonical vocabulary from
app/decision_runtime), NO task is created, and the caller is told plainly that
nothing has been executed and an approval decision is required.

Non-consequential commands (ordinary create/update requests) keep the existing
behaviour: an Outcome is recorded and a tracking task is created.

Architecture:

USER MESSAGE (via /api/v1/ai/chat)
    ↓
AI INTERPRETATION (via provider chain)
    ↓
COMMAND DETECTION (heuristic — keywords vs question patterns)
    ↓
RISK CLASSIFICATION (canonical action_classification + consequential keywords)
    ↓
IF COMMAND, CONSEQUENTIAL:  Outcome(stage="awaiting_approval"); no task
IF COMMAND, BENIGN:         Outcome(stage="accepted"); tracking task
ELSE (question):            normal AI response without execution linkage
"""

import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger(__name__)

# Keywords that suggest a command rather than a question
_COMMAND_KEYWORDS = {
    "create", "make", "build", "generate", "write", "send", "schedule",
    "assign", "update", "change", "set", "start", "stop", "cancel",
    "delete", "remove", "archive", "approve", "reject", "submit",
    "prepare", "draft", "compose", "order", "purchase", "book",
    "register", "invite", "add", "pay", "transfer", "download",
    "upload", "export", "import", "deploy", "publish", "launch",
}

_QUESTION_INDICATORS = {"?", "what", "who", "where", "when", "why", "how", "is", "are", "can", "do", "does", "did", "will", "would", "could", "should", "may", "might", "tell me", "explain", "show me", "list", "find", "search"}

# Consequential terms — money movement, external send, approval, destructive.
# A command whose text carries any of these must not be auto-accepted.
_CONSEQUENTIAL_TERMS = {
    "send", "pay", "payment", "transfer", "refund", "charge", "invoice",
    "approve", "reject", "authorise", "authorize", "sign", "submit", "publish",
    "delete", "remove", "archive", "purge", "cancel", "revoke",
    "invite", "order", "purchase", "book", "deploy", "launch", "withdraw",
}


def _is_command_message(user_message: str) -> tuple[bool, str]:
    """Determine if a user message is a command (requiring execution) vs a question.

    Returns:
        (is_command, action_type): whether this is a command and the action type.
    """
    if not user_message:
        return False, ""
    lower = user_message.lower().strip()
    first_word = lower.split()[0] if lower.split() else ""

    # Questions: starts with question word or ends with ?
    if lower.endswith("?"):
        return False, "question"
    if first_word in {"what", "who", "where", "when", "why", "how", "is", "are", "can", "could", "would", "do", "does", "did", "will"}:
        return False, "question"
    # "tell me", "explain", "show me" = questions
    for q in ["tell me", "explain", "show me", "list", "find", "search"]:
        if lower.startswith(q):
            return False, "question"

    # Commands: start with a command keyword
    if first_word in _COMMAND_KEYWORDS:
        return True, first_word

    # Greetings = not commands
    if first_word in {"hello", "hi", "hey", "greetings", "thanks", "thank"}:
        return False, "greeting"

    # Short general phrases treated as conversational
    if len(lower.split()) <= 2:
        return False, "conversational"

    return False, "unknown"


def classify_command_risk(user_message: str) -> tuple[bool, str]:
    """``(is_consequential, action_class)`` for a detected command.

    Reuses the canonical action classifier (``classify_action``) so the
    lifecycle shares one risk vocabulary with the AI execution path, and adds a
    money/approval/external-send term set the canonical classifier does not
    cover (e.g. "pay", "invoice", "transfer"). A message that merely discusses
    an action is never auto-accepted: it must reach an explicit approval
    decision first.
    """
    from core.intelligence_runtime.action_classification import (
        classify_action, ActionClass,
    )
    text = (user_message or "").lower()
    action_class = classify_action(user_message)
    word_set = set(re.findall(r"[a-z]+", text))
    consequential = (
        action_class in (ActionClass.EXECUTE, ActionClass.DELETE)
        or bool(word_set & _CONSEQUENTIAL_TERMS)
    )
    return consequential, action_class.value


def create_execution_for_command(
    user_message: str,
    ai_response: str,
    conversation_id: Optional[str] = None,
    message_id: Optional[str] = None,
    tenant_id: int = 0,
    identity_id: str = "",
) -> dict:
    """Record a durable Outcome for a meaningful AI command.

    Consequential commands are recorded as ``awaiting_approval`` with no task
    and no execution claim; a real ApprovalRequest is also created. Benign
    commands are recorded as ``accepted`` with a tracking task. Returns a dict
    describing what was (and was not) created.
    """
    from app import db
    from app.execution.models import Outcome
    from app.execution_log.models import log_execution

    consequential, action_class = classify_command_risk(user_message)
    stage = "awaiting_approval" if consequential else "accepted"

    outcome_id = f"out_{uuid.uuid4().hex[:12]}"

    now = datetime.now(timezone.utc)
    state = {
        "stage": stage,
        "action_class": action_class,
        "consequential": consequential,
        "approval_required": consequential,
        "context": {
            "conversation_id": conversation_id,
            "message_id": message_id,
            "tenant_id": tenant_id,
            "identity_id": identity_id,
        },
        "ai_response": user_message[:80],
        "source": "ai_chat",
    }

    outcome = Outcome(
        outcome_id=outcome_id,
        identity_id=str(identity_id or tenant_id or ""),
        intention=user_message[:500],
        state=state,
        created_at=now,
        updated_at=now,
    )
    db.session.add(outcome)
    db.session.flush()

    # Log execution
    log_execution(
        object_id=outcome.id,
        event_type="command_recorded",
        payload={
            "outcome_id": outcome_id,
            "intention": user_message[:200],
            "stage": stage,
            "consequential": consequential,
            "action_class": action_class,
            "conversation_id": conversation_id,
            "message_id": message_id,
            "tenant_id": tenant_id,
            "source": "ai_chat",
        },
    )

    # Create a real ApprovalRequest for consequential commands
    approval_id = None
    if consequential and tenant_id:
        try:
            from app.finance.controls import ApprovalRequest as FinApproval
            ar = FinApproval(
                organization_id=tenant_id,
                doc_type="ai_command",
                doc_id=outcome.id,
                policy_id="ai_consequential",
                amount=0,
                status="pending",
                requested_by=identity_id or "system",
                reason=outcome_id,  # reference to link back
            )
            db.session.add(ar)
            db.session.flush()
            approval_id = ar.id
            logger.info(
                "Approval request %d created for consequential outcome %s",
                ar.id, outcome_id,
            )
        except Exception as e:
            logger.warning("Could not create approval request: %s", e)

    # Create a tracking task ONLY for non-consequential commands
    task_id = None
    if not consequential:
        try:
            from app.models import Task
            intent_preview = user_message[:80]
            task = Task(
                title=intent_preview,
                description=user_message[:500],
                status="in_progress",
                assigned_to=str(identity_id) if identity_id else None,
                source="ai_chat",
                source_id=outcome_id,
            )
            db.session.add(task)
            db.session.flush()
            task_id = task.id

            # Log task creation
            log_execution(
                object_id=task.id,
                event_type="task_created",
                payload={
                    "outcome_id": outcome_id,
                    "task_id": task_id,
                    "conversation_id": conversation_id,
                },
            )
        except Exception as e:
            logger.warning(f"Could not create task for command: {e}")

    db.session.commit()

    # Store in runtime memory for later retrieval
    try:
        from core.intelligence_runtime.integration import store_memory
        from core.intelligence_runtime.types import MemoryType
        store_memory(
            key=f"command_{outcome_id}",
            content=f"AI command ({stage}): {user_message[:200]}",
            source="ai_chat",
        )
        # Also store in short-term so memory API (which reads short_term by default) can find it
        try:
            from core.intelligence_runtime import get_runtime
            runtime = get_runtime()
            runtime.memory.store(
                key=f"command_{outcome_id}",
                content=f"AI command ({stage}): {user_message[:200]}",
                memory_type=MemoryType.SHORT_TERM,
                source="ai_chat",
            )
            runtime.memory.store(
                key=f"outcome_{outcome_id}",
                content=f"Outcome: {user_message[:100]} → stage: {stage}",
                memory_type=MemoryType.SHORT_TERM,
                source="execution",
            )
            if task_id:
                runtime.memory.store(
                    key=f"task_{task_id}",
                    content=f"Task created: {user_message[:100]}",
                    memory_type=MemoryType.SHORT_TERM,
                    source="execution",
                )
        except Exception:
            pass
    except Exception as e:
        logger.warning(f"Could not store in runtime memory: {e}")

    return {
        "outcome_id": outcome_id,
        "execution_id": outcome_id,
        "task_id": task_id,
        "task_created": task_id is not None,
        "stage": stage,
        "consequential": consequential,
        "requires_approval": consequential,
        "approval_id": approval_id if consequential else None,
        "approval_url": f"/api/v1/ai/approvals/{approval_id}" if approval_id else None,
        "drilldown": f"/api/v1/outcomes/{outcome_id}",
    }
