from uuid import uuid4

from alembic import op
from sqlalchemy import text

revision = "0002"
down_revision = "0001"


def upgrade():
    op.get_bind().execute(
        text("INSERT INTO configuracion (clave, valor) VALUES ('almacen_uuid', :uuid)"),
        {"uuid": str(uuid4())},
    )
