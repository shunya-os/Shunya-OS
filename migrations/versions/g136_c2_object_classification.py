"""g136_c2_object_classification

Add classification column to sh_objects for personal/business taxonomy.

WHY
---
C-2 of the G1.36 Stage 2 plan: objects need a classification label
(personal|business|shared|unclassified|sensitive) so the system can
enforce data-plane integrity between personal and business contexts.

This migration is additive only:
- Adds a nullable varchar column with a safe default 'unclassified'.
- No backfill — existing objects default to unclassified, which is
  the safe starting state (no incorrect assignment).
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "g136_c2_object_classification"
down_revision = "g136_c2_knowledge_facts_org_scoping"
branch_labels = None
depends_on = None


def upgrade() -> None:
    from migrations.guarded import guarded_op

    gop = guarded_op()
    gop.add_column(
        "sh_objects",
        sa.Column("classification", sa.String(20), nullable=True, server_default="unclassified"),
    )


def downgrade() -> None:
    from migrations.guarded import guarded_op

    gop = guarded_op()
    gop.drop_column("sh_objects", "classification")