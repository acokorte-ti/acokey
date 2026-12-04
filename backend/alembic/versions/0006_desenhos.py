"""desenhos: cadastro dos desenhos por item (descrição do Mega, código com revisão, PDF, peso e valor por peça) e o
valor por peça gravado em cada lote do envio a prestador

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-03 10:00:00.000000
"""
from alembic import op
import sqlalchemy as sa

import app.tipos  # noqa: F401  (tipos próprios: DataHoraFuso)

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Vazia: os PDFs da pasta recursos/desenhos entram pelo botão da tela Especificações (com a descrição do Mega)
    op.create_table(
        'desenhos',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('coditem', sa.String(length=40), nullable=False),
        sa.Column('descricao', sa.String(length=300), server_default='', nullable=False),
        sa.Column('origem_descricao', sa.String(length=10), server_default='manual', nullable=False),
        sa.Column('descricao_lida_em', app.tipos.DataHoraFuso(timezone=True), nullable=True),
        sa.Column('codigo_desenho', sa.String(length=120), server_default='', nullable=False),
        sa.Column('arquivo', sa.String(length=400), server_default='', nullable=False),
        sa.Column('nome_arquivo', sa.String(length=255), server_default='', nullable=False),
        sa.Column('peso', sa.Numeric(precision=10, scale=3), nullable=True),
        sa.Column('valor', sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column('criado_em', sa.DateTime(), nullable=True),
        sa.Column('criado_por', sa.String(length=120), server_default='', nullable=False),
        sa.Column('alterado_em', sa.DateTime(), nullable=True),
        sa.Column('alterado_por', sa.String(length=120), server_default='', nullable=False),
        sa.CheckConstraint("origem_descricao IN ('mega', 'manual', 'pasta')", name='ck_desenhos_origem_descricao'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('coditem'),
    )
    op.add_column('envios_prestador_lotes', sa.Column('valor', sa.Numeric(precision=12, scale=2), server_default='0', nullable=False))


def downgrade() -> None:
    op.drop_column('envios_prestador_lotes', 'valor')
    op.drop_table('desenhos')
