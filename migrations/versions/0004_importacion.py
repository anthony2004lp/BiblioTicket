"""Importación histórica y trazabilidad por archivo."""

from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade():
    conn = op.get_bind()
    # SQLite cannot relax NOT NULL in place. Preserve child rows and keep FK enforcement on.
    children = (
        "operaciones_archivos",
        "ticket_etiquetas",
        "historial_tickets",
        "evidencias",
    )
    for table in children:
        op.execute(f"CREATE TEMP TABLE copia_{table} AS SELECT * FROM {table}")
        op.execute(f"DELETE FROM {table}")
    indexes = list(
        conn.exec_driver_sql(
            "SELECT sql FROM sqlite_master WHERE type='index' AND tbl_name='tickets' AND sql IS NOT NULL"
        ).scalars()
    )
    op.execute("""CREATE TABLE tickets_nueva (
        id INTEGER PRIMARY KEY, codigo TEXT NOT NULL UNIQUE CHECK(length(codigo)>1 AND substr(codigo,1,1)='#' AND substr(codigo,2) NOT GLOB '*[^0-9]*'),
        solicitante_id INTEGER REFERENCES solicitantes, nombre TEXT NOT NULL, empresa TEXT, user TEXT, email TEXT, asunto TEXT,
        principal INTEGER REFERENCES categorias_principales, tipo INTEGER REFERENCES categorias_tipo, subtipo INTEGER REFERENCES categorias_subtipo,
        solicitud TEXT NOT NULL, diagnostico TEXT, resolucion TEXT, observaciones TEXT, palabras_clave TEXT,
        estado TEXT NOT NULL CHECK(estado IN ('Por confirmar','Pendiente','En proceso','En espera','Por corregir','Por consultar','Resuelto','Cancelado')),
        prioridad TEXT NOT NULL CHECK(prioridad IN ('Baja','Media','Alta','Urgente')), fecha_registro TEXT, fecha_resolucion TEXT,
        creado_en TEXT NOT NULL, actualizado_en TEXT NOT NULL, eliminado_en TEXT, version INTEGER NOT NULL DEFAULT 1,
        conocimiento_validado INTEGER NOT NULL DEFAULT 0, md_hash TEXT, historico INTEGER NOT NULL DEFAULT 0,
        revision_pendiente INTEGER NOT NULL DEFAULT 0, FOREIGN KEY(tipo,principal) REFERENCES categorias_tipo(id,padre),
        FOREIGN KEY(subtipo,tipo) REFERENCES categorias_subtipo(id,padre),
        CHECK(tipo IS NULL OR principal IS NOT NULL), CHECK(subtipo IS NULL OR tipo IS NOT NULL),
        CHECK(historico OR (principal IS NOT NULL AND tipo IS NOT NULL AND subtipo IS NOT NULL AND solicitante_id IS NOT NULL AND fecha_registro IS NOT NULL AND trim(solicitud)<>'' AND estado<>'Por confirmar')),
        CHECK(estado<>'Resuelto' OR (length(trim(coalesce(resolucion,'')))>0 AND trim(nombre)<>'' AND trim(solicitud)<>'' AND subtipo IS NOT NULL AND (historico OR fecha_resolucion IS NOT NULL))),
        CHECK(NOT revision_pendiente OR NOT conocimiento_validado))""")
    columns = ",".join(
        row[1] for row in conn.exec_driver_sql("PRAGMA table_info(tickets)")
    )
    op.execute(f"INSERT INTO tickets_nueva({columns}) SELECT {columns} FROM tickets")
    op.execute("DROP TABLE tickets")
    op.execute("ALTER TABLE tickets_nueva RENAME TO tickets")
    for ddl in indexes:
        conn.exec_driver_sql(ddl)
    for table in reversed(children):
        op.execute(f"INSERT INTO {table} SELECT * FROM copia_{table}")
        op.execute(f"DROP TABLE copia_{table}")
    op.execute(
        "CREATE TABLE lotes_importacion(id INTEGER PRIMARY KEY, fecha TEXT NOT NULL, estado TEXT NOT NULL)"
    )
    op.execute("""CREATE TABLE items_importacion(id INTEGER PRIMARY KEY, lote_id INTEGER NOT NULL REFERENCES lotes_importacion,
        origen TEXT NOT NULL, codigo TEXT, ticket_id INTEGER REFERENCES tickets, huella TEXT, resultado TEXT NOT NULL,
        detalle TEXT, manifiesto TEXT NOT NULL, anterior TEXT, historial_id INTEGER, fuente TEXT)""")
    op.execute("CREATE INDEX ix_items_lote ON items_importacion(lote_id)")
    op.execute("CREATE INDEX ix_items_hash ON items_importacion(huella)")
    op.execute("""CREATE TABLE originales_importacion(id INTEGER PRIMARY KEY, item_id INTEGER NOT NULL REFERENCES items_importacion,
        ticket_id INTEGER NOT NULL REFERENCES tickets, nombre TEXT NOT NULL, archivo TEXT NOT NULL UNIQUE,
        sha256 TEXT NOT NULL, evidencia_id INTEGER REFERENCES evidencias, pendiente BLOB)""")
    op.execute("CREATE INDEX ix_originales_ticket ON originales_importacion(ticket_id)")
