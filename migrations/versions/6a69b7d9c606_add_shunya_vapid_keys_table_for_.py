"""Add shunya_vapid_keys table for persistent VAPID keys

Revision ID: 6a69b7d9c606
Revises: g136_c2_object_classification
Create Date: 2026-12-07 07:06:17.389188

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '6a69b7d9c606'
down_revision: Union[str, Sequence[str], None] = 'g136_c2_object_classification'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create shunya_vapid_keys table."""
    op.create_table(
        'shunya_vapid_keys',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('private_key', sa.Text(), nullable=False),
        sa.Column('public_key', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False,
                  server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), nullable=False,
                  server_default=sa.func.now()),
        sa.PrimaryKeyConstraint('id'),
    )


def downgrade() -> None:
    """Drop shunya_vapid_keys table."""
    op.drop_table('shunya_vapid_keys')