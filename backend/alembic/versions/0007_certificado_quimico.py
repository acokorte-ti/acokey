"""certificado químico conferido no anexo da corrida e o "material item" do cadastro de desenhos (etiqueta do envio)

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-09 10:00:00.000000
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('materias_primas_anexos',
                  sa.Column('composicao', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'),
                            nullable=True))
    op.add_column('desenhos', sa.Column('material_item', sa.String(length=40), server_default='', nullable=False))


def downgrade() -> None:
    op.drop_column('desenhos', 'material_item')
    op.drop_column('materias_primas_anexos', 'composicao')
