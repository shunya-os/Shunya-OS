"""Add structured_data column to document_records

Revision ID: 6f9d44e8c1e6
Revises: 6a69b7d9c606
Create Date: 2026-12-07 08:34:49.116919

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '6f9d44e8c1e6'
down_revision: Union[str, Sequence[str], None] = '6a69b7d9c606'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add structured_data column for legacy intelligence data preservation."""
    op.add_column(
        'document_records',
        sa.Column('structured_data', sa.Text(), nullable=True, server_default=''),
    )


def downgrade() -> None:
    """Remove structured_data column."""
    op.drop_column('document_records', 'structured_data')