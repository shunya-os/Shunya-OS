# SHUNYA Data Architecture — Authoritative Store Reference

Established: 2026-12-07, Stage 7 consolidation (commit 2e9db29)
Status: IMPLEMENTATION IN PROGRESS

## Principles

Every business concept has exactly one authoritative source of truth.
Duplicate stores are reconciled or have an explicit justified coexistence decision.

## Authoritative Store Map

### OBJECTS
| Concept | Authoritative Table | Model | File | Status |
|---------|-------------------|-------|------|--------|
| Universal objects | sh_objects | ShunyaObject | app/objects/legacy_models.py | CANONICAL (production) |
| Kernel UOP objects | sh_uop_objects | UOPObject | app/kernel/models.py | CANONICAL (UOP protocol) |
| PROD-05 objects | objects | Object | app/objects/models.py | CANONICAL (new protocol) |
| Founder objects | founder_objects | FounderObject | app/founder/models.py | SUPERSEDED — migrated to sh_objects |
| Generic entities | entities | Entity | app/core/entity.py | LEGACY — deprecate, route to sh_objects |

**Decision:** sh_objects is the production canonical store. PROD-05 `objects` is the forward-looking protocol. `founder_objects` writes migrated to sh_objects. `entities` unused.

### WORKSPACES
| Concept | Authoritative Table | Model | File | Status |
|---------|-------------------|-------|------|--------|
| Canonical workspace | user_workspaces | Workspace | app/workspace/models.py | CANONICAL |
| Legacy workspace | sh_workspaces | Workspace | app/objects/legacy_models.py | LEGACY — auth bridge |
| Milestone X workspace | workspaces | Workspace | app/production/identity/workspace_model.py | PRODUCTION (isolated) |

**Decision:** `user_workspaces` is canonical. `sh_workspaces` retained as auth bridge (FK from sh_objects). Milestone X `workspaces` kept isolated.

### NOTIFICATIONS
| Concept | Authoritative Table | Model | File | Status |
|---------|-------------------|-------|------|--------|
| Canonical in-app + push | m6_notifications | Notification | app/integration/models.py | CANONICAL |
| Legacy notifications | notifications | Notification | app/models.py | LEGACY — deprecating |
| Alert events | sh_alert_events | AlertEvent | app/alerting/models.py | CANONICAL (alerts) |

**Decision:** All new notification writes go through `app/integration/service.py:create_notification()` which writes to `m6_notifications`. Legacy `app/models.py:Notification` write paths frozen.

### DOCUMENTS
| Concept | Authoritative Table | Model | File | Status |
|---------|-------------------|-------|------|--------|
| Canonical documents | document_records | DocumentRecord | app/document/models.py | CANONICAL |
| Legacy documents | documents | Document | app/models.py | LEGACY — migrating |
| Relationship documents | rel_documents | — | app/relationship/models.py | DOMAIN-SCOPED |

**Decision:** `document_records` is canonical. Legacy `documents` table reads/writes must migrate.

### EXECUTION
| Concept | Authoritative Table | Model | File | Status |
|---------|-------------------|-------|------|--------|
| Execution outcomes | sh_outcomes | Outcome | app/execution/models.py | CANONICAL |
| Core execution runs | execution_runs | ExecutionRun | app/execution/core_models.py | CANONICAL |
| Legacy engine | executions | Execution | app/execution_engine/models.py | LEGACY |
| ACT execution logs | act_execution_logs | ExecutionLog | app/execution_log/models.py | DUPLICATE |

**Decision:** `sh_outcomes` + `execution_runs` are canonical. Legacy `executions` table pending migration. ACT `execution_logs` to be routed to canonical.

### IDENTITY
| Concept | Authoritative Table | Model | File | Status |
|---------|-------------------|-------|------|--------|
| Auth (login) | team_members | TeamMember | app/auth.py | CANONICAL (auth) |
| Org membership | auth_member_roles | OrgMemberRole | app/authz/models.py | CANONICAL (RBAC) |
| Persons | persons | Person | app/models.py | CANONICAL (contacts) |
| Person identities | person_identities | PersonIdentity | app/models.py | LEGACY |
| Identity bridge | shunya_identities | SHUNYAIdentityModel | app/production/identity_repository.py | ADAPTER |

**Decision:** `team_members` = auth authority. `persons` = contact authority. `OrgMember` + `OrgMemberRole` = RBAC authority. `person_identities` legacy.

### AUDIT
| Concept | Authoritative Table | Model | File | Status |
|---------|-------------------|-------|------|--------|
| Security audit | sh_audit_logs | AuditLog | app/security/audit.py | CANONICAL |
| Genesis audit | genesis_audit_log | AuditLog | app/genesis_protection.py | CANONICAL (genesis) |
| Activity log | activity_logs | ActivityLog | app/models.py | CANONICAL (activity) |

**Decision:** Three audit stores serve different purposes (security, genesis, activity). No consolidation needed — scoped differently.

### NOTIFICATION PREFERENCES
| Concept | Authoritative Table | Model | File | Status |
|---------|-------------------|-------|------|--------|
| Event preferences | notif_event_preferences | NotificationPreference | app/notifications/models.py | CANONICAL |
| M6 preferences | m6_notif_prefs | NotificationPreference | app/integration/models.py | DUPLICATE |

**Decision:** `notif_event_preferences` is canonical preference store. M6 `m6_notif_prefs` table must converge.

## Migration Priority

1. **Document routes → DocumentRecord** — HIGH (active code uses legacy model)
2. **Legacy notification → deprecation** — MEDIUM (no new writes)
3. **M6 preferences → converge** — LOW (backward compat needed)
4. **Execution logs → canonical** — MEDIUM (ACT logs overlap)
5. **Founder objects → sh_objects complete** — DONE (already migrated)

## Active Consolidation Tasks (this session)

- [x] Comprehensive store inventory (delegated subagent)
- [ ] Document consolidation: route app/document/ to DocumentRecord
- [ ] Legacy notification deprecation marker
- [ ] M6 notification preference convergence