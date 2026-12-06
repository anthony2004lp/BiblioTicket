"""Conserva los archivos de una edición hasta sincronizarlos en disco."""

from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade():
    op.execute("""CREATE TABLE evidencias_pendientes (
        evidencia_id INTEGER PRIMARY KEY REFERENCES evidencias(id),
        contenido BLOB NOT NULL
    )""")
    op.execute("""INSERT INTO evidencias_pendientes(evidencia_id,contenido)
        SELECT evidencia_id,contenido FROM operaciones_archivos WHERE evidencia_id IS NOT NULL""")
    op.execute("""UPDATE operaciones_archivos SET evidencia_id=NULL,contenido=NULL
        WHERE evidencia_id IS NOT NULL""")


def downgrade():
    connection = op.get_bind()
    if connection.exec_driver_sql(
        "SELECT 1 FROM evidencias_pendientes LIMIT 1"
    ).first():
        raise ValueError("Sincronice las evidencias antes de revertir la revisión.")
    if connection.exec_driver_sql(
        "SELECT 1 FROM evidencias WHERE archivo LIKE '%.docx' OR archivo LIKE '%.xlsx' LIMIT 1"
    ).first():
        raise ValueError("Este almacén contiene documentos que requieren la revisión 0006.")
    op.drop_table("evidencias_pendientes")
