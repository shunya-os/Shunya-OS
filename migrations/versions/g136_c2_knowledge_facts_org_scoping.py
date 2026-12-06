"""g136_c2_knowledge_facts_org_scoping

Add organization_id column to knowledge_facts for tenant-scoped access.

WHY
---
C-2 of the G1.36 plan: knowledge_facts must be scoped by organization so that
knowledge belonging to one tenant is never visible to another. Previously the
table had no tenant column — every query returned all facts irrespective of
the caller's organization.

This migration is additive only:
- Adds a nullable organization_id column (existing records keep NULL = unknown
  ownership and are excluded from tenant-scoped queries as a safe default).
- Adds an index on organization_id for query performance.
- No default, no NOT NULL, no backfill. Guessing ownership for historical
  records would either hide a tenant's real data or leak another tenant's facts.
  Records whose ownership is unknown are deliberately hidden from all
  tenant-scoped queries until an operator or an authorized process assigns
  their organization.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "g136_c2_knowledge_facts_org_scoping"
down_revision = "r6b38_object_provenance"
branch_labels = None
depends_on = None


def upgrade() -> None:
    from migrations.guarded import guarded_op

    gop = guarded_op()
    gop.add_column(
        "knowledge_facts",
        sa.Column("organization_id", sa.Integer(), nullable=True),
    )
    gop.create_index("ix_kf_organization_id", "knowledge_facts", ["organization_id"])


def downgrade() -> None:
    from migrations.guarded import guarded_op

    gop = guarded_op()
    gop.drop_index("ix_kf_organization_id", "knowledge_facts")
    gop.drop_column("knowledge_facts", "organization_id")