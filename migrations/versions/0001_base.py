import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None


def upgrade():
    op.create_table(
        "configuracion",
        sa.Column("clave", sa.Text, primary_key=True),
        sa.Column("valor", sa.Text, nullable=False),
    )
