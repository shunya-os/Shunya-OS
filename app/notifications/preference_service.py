"""
SHUNYA — Notification Preference Enforcement Service (Stage 6)

Provides a single ``should_notify`` function that all notification producers
MUST call before creating or delivering a notification. This enforces the
``notif_event_preferences`` matrix that every producer previously bypassed.

Behavior:
- If a preference row exists and ``enabled`` is False, the notification is
  suppressed for that channel.
- If no preference row exists, the notification is ALLOWED (default-on).
- Mandatory account-security notifications (password reset, verification)
  are NOT routed through this check — they must always deliver.
"""

import logging
from typing import Optional

from app import db

logger = logging.getLogger(__name__)

# Event types that are exempt from preference suppression
_MANDATORY_EVENTS = frozenset({
    "account.verification",
    "account.password_reset",
    "account.email_change",
    "security.alert",
})

# Map: generic notification tags to canonical event types for preference lookup
_TAG_TO_EVENT = {
    "attention.item": "attention.item",
    "execution.completed": "execution.completed",
    "execution.failed": "execution.failed",
    "document.processed": "document.processed",
    "invitation.received": "invitation.received",
    "proposal.status": "proposal.status",
    "payment.received": "payment.received",
    "system.alert": "system.alert",
    "general": None,
}


def _resolve_event_type(tag: str) -> Optional[str]:
    """Map a notification tag to a canonical event type.

    Returns None for unmapped tags (treated as always-allowed).
    """
    if tag in _TAG_TO_EVENT:
        return _TAG_TO_EVENT[tag]
    # Try matching by name directly
    if tag in _MANDATORY_EVENTS:
        return None  # mandatory — skip preference check
    return tag  # pass through as-is


def should_notify(
    identity_id: str,
    event_type_tag: str,
    channel: str,
    tenant_id: Optional[int] = None,
) -> bool:
    """Check whether a notification should be delivered based on user preferences.

    Args:
        identity_id: The target user's identity.
        event_type_tag: Notification tag/event type (e.g. 'attention.item',
                       'payment.received', 'general').
        channel: Delivery channel ('email', 'push', 'in-app', 'browser').
        tenant_id: Optional tenant/org for scoping.

    Returns:
        True if the notification should be delivered, False if suppressed.

    NOTE: Mandatory account-security events always return True regardless
    of preference settings.
    """
    if not identity_id or not channel:
        return True

    # Mandatory events are always delivered
    if event_type_tag in _MANDATORY_EVENTS:
        return True

    event_type = _resolve_event_type(event_type_tag)
    if event_type is None:
        # Unmapped/non-preference events — allow by default
        return True

    try:
        from app.notifications.models import NotificationPreference

        query = NotificationPreference.query.filter_by(
            identity_id=identity_id,
            event_type=event_type,
            channel=channel,
        )
        if tenant_id is not None:
            query = query.filter_by(tenant_id=str(tenant_id))

        pref = query.first()
        if pref is None:
            # No preference set = default enabled
            return True
        return pref.enabled
    except Exception:
        logger.warning("Preference check failed, allowing by default", exc_info=True)
        return True


def is_push_operational() -> bool:
    """Check whether Web Push notification delivery is operationally ready.

    Requires persistent VAPID keys: either in environment variables or
    stored in the database (shunya_vapid_keys table).

    Returns True when keys are available from any of:
      - VAPID_PRIVATE_KEY + VAPID_PUBLIC_KEY environment variables
      - shunya_vapid_keys table (persisted from a previous generation)
    """
    import os
    priv = os.environ.get("VAPID_PRIVATE_KEY", "")
    pub = os.environ.get("VAPID_PUBLIC_KEY", "")
    if priv and pub:
        return True

    # Check database storage
    try:
        from app.notifications.models import VapidKey
        if VapidKey.get_keys() is not None:
            return True
    except Exception:
        pass

    logger.warning(
        "Web Push not operational: VAPID_PRIVATE_KEY or VAPID_PUBLIC_KEY "
        "not set in environment and no persisted keys in database. "
        "Push subscriptions will not survive process restarts."
    )
    return False