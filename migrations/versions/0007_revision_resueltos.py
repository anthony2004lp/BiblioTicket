"""Un ticket resuelto deja de requerir revisión por no tener fecha de registro."""

from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade():
    from biblioticket.domain.ticket import needs_review

    connection = op.get_bind()
    rows = connection.exec_driver_sql(
        "SELECT id, estado, nombre, solicitud, subtipo, resolucion,"
        " fecha_registro, email FROM tickets"
    ).mappings()
    for row in rows:
        connection.exec_driver_sql(
            "UPDATE tickets SET revision_pendiente = ? WHERE id = ?",
            (int(needs_review(row)), row["id"]),
        )


def downgrade():
    """La marca es derivada; no se restaura el criterio anterior."""
