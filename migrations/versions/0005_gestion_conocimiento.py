"""Gestión, biblioteca, IA, recordatorios y respaldos.

Añade búsqueda FTS5 de tickets y conocimiento, biblioteca validada,
plantillas, favoritos, recordatorios, documentos/embeddings y registro de
respaldos. Los índices FTS se mantienen con disparadores para no depender de
que la aplicación recuerde reindexar tras cada mutación.
"""

from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade():
    op.execute(
        """CREATE VIRTUAL TABLE tickets_fts USING fts5(
            codigo, nombre, user, email, asunto, solicitud, diagnostico,
            resolucion, observaciones, palabras_clave,
            tokenize='unicode61 remove_diacritics 2')"""
    )
    columns = (
        "codigo, nombre, user, email, asunto, solicitud, diagnostico, "
        "resolucion, observaciones, palabras_clave"
    )
    values = (
        "new.codigo, new.nombre, new.user, new.email, new.asunto, "
        "new.solicitud, new.diagnostico, new.resolucion, new.observaciones, "
        "new.palabras_clave"
    )
    op.execute(
        f"CREATE TRIGGER tickets_fts_alta AFTER INSERT ON tickets BEGIN "
        f"INSERT INTO tickets_fts(rowid,{columns}) VALUES (new.id,{values}); END"
    )
    op.execute(
        f"CREATE TRIGGER tickets_fts_edicion AFTER UPDATE ON tickets BEGIN "
        f"DELETE FROM tickets_fts WHERE rowid=old.id; "
        f"INSERT INTO tickets_fts(rowid,{columns}) VALUES (new.id,{values}); END"
    )
    op.execute(
        "CREATE TRIGGER tickets_fts_baja AFTER DELETE ON tickets BEGIN "
        "DELETE FROM tickets_fts WHERE rowid=old.id; END"
    )
    op.execute(f"INSERT INTO tickets_fts(rowid,{columns}) SELECT id,{columns} FROM tickets")

    op.execute(
        """CREATE TABLE documentos_conocimiento(
            id INTEGER PRIMARY KEY, fuente_tipo TEXT NOT NULL,
            fuente_id INTEGER NOT NULL, version_fuente INTEGER NOT NULL,
            codigo TEXT, titulo TEXT, categoria TEXT, texto TEXT NOT NULL,
            hash TEXT NOT NULL, estado_indexacion TEXT NOT NULL DEFAULT 'Pendiente',
            creado_en TEXT NOT NULL, actualizado_en TEXT NOT NULL,
            UNIQUE(fuente_tipo,fuente_id))"""
    )
    op.execute(
        """CREATE VIRTUAL TABLE conocimiento_fts USING fts5(
            codigo, titulo, categoria, texto,
            tokenize='unicode61 remove_diacritics 2')"""
    )
    op.execute(
        "CREATE TRIGGER conocimiento_fts_alta AFTER INSERT ON documentos_conocimiento "
        "BEGIN INSERT INTO conocimiento_fts(rowid,codigo,titulo,categoria,texto) "
        "VALUES (new.id,new.codigo,new.titulo,new.categoria,new.texto); END"
    )
    op.execute(
        "CREATE TRIGGER conocimiento_fts_edicion AFTER UPDATE ON documentos_conocimiento "
        "BEGIN DELETE FROM conocimiento_fts WHERE rowid=old.id; "
        "INSERT INTO conocimiento_fts(rowid,codigo,titulo,categoria,texto) "
        "VALUES (new.id,new.codigo,new.titulo,new.categoria,new.texto); END"
    )
    op.execute(
        "CREATE TRIGGER conocimiento_fts_baja AFTER DELETE ON documentos_conocimiento "
        "BEGIN DELETE FROM conocimiento_fts WHERE rowid=old.id; END"
    )

    op.execute(
        """CREATE TABLE procedimientos(id INTEGER PRIMARY KEY,
            titulo TEXT NOT NULL, contenido TEXT NOT NULL, categoria TEXT,
            estado_validacion TEXT NOT NULL DEFAULT 'Borrador'
                CHECK(estado_validacion IN ('Borrador','Validado')),
            version INTEGER NOT NULL DEFAULT 1,
            fuente_ticket_id INTEGER REFERENCES tickets,
            creado_en TEXT NOT NULL, actualizado_en TEXT NOT NULL,
            eliminado_en TEXT)"""
    )
    op.execute(
        """CREATE TABLE plantillas(id INTEGER PRIMARY KEY, titulo TEXT NOT NULL,
            contenido TEXT NOT NULL, categoria TEXT, activo INTEGER NOT NULL DEFAULT 1
                CHECK(activo IN (0,1)),
            creado_en TEXT NOT NULL, actualizado_en TEXT NOT NULL)"""
    )
    op.execute(
        """CREATE TABLE favoritos(ticket_id INTEGER PRIMARY KEY REFERENCES tickets,
            creado_en TEXT NOT NULL)"""
    )
    op.execute(
        """CREATE TABLE recordatorios(id INTEGER PRIMARY KEY,
            ticket_id INTEGER NOT NULL REFERENCES tickets,
            fecha_objetivo TEXT NOT NULL, nota TEXT NOT NULL DEFAULT '',
            estado TEXT NOT NULL DEFAULT 'Pendiente'
                CHECK(estado IN ('Pendiente','Atendido')),
            fecha_atendido TEXT, creado_en TEXT NOT NULL)"""
    )
    op.execute("CREATE INDEX ix_recordatorios_fecha ON recordatorios(estado,fecha_objetivo)")
    op.execute("CREATE INDEX ix_recordatorios_ticket ON recordatorios(ticket_id)")
    op.execute(
        """CREATE TABLE embeddings(id INTEGER PRIMARY KEY,
            documento_id INTEGER NOT NULL REFERENCES documentos_conocimiento,
            fragmento INTEGER NOT NULL, modelo TEXT NOT NULL, dimension INTEGER NOT NULL,
            vector BLOB NOT NULL, hash TEXT NOT NULL, creado_en TEXT NOT NULL,
            UNIQUE(documento_id,fragmento,modelo))"""
    )
    op.execute(
        """CREATE TABLE respaldos(id INTEGER PRIMARY KEY, ruta TEXT NOT NULL,
            fecha TEXT NOT NULL, tamano INTEGER NOT NULL, sha256 TEXT NOT NULL,
            esquema TEXT, estado TEXT NOT NULL)"""
    )
    op.execute(
        "INSERT OR IGNORE INTO configuracion(clave,valor) VALUES "
        "('ia_endpoint','http://127.0.0.1:11434'),('ia_modelo','qwen3:4b'),"
        "('ia_embeddings',''),('ia_contexto','4096'),('ia_timeout','120'),"
        "('respaldo_diario','1'),('respaldo_dias','7'),('respaldo_semanas','4')"
    )


def downgrade():
    for table in (
        "respaldos",
        "embeddings",
        "recordatorios",
        "favoritos",
        "plantillas",
        "procedimientos",
    ):
        op.execute(f"DROP TABLE {table}")
    op.execute("DROP TRIGGER conocimiento_fts_baja")
    op.execute("DROP TRIGGER conocimiento_fts_edicion")
    op.execute("DROP TRIGGER conocimiento_fts_alta")
    op.execute("DROP TABLE conocimiento_fts")
    op.execute("DROP TABLE documentos_conocimiento")
    op.execute("DROP TRIGGER tickets_fts_baja")
    op.execute("DROP TRIGGER tickets_fts_edicion")
    op.execute("DROP TRIGGER tickets_fts_alta")
    op.execute("DROP TABLE tickets_fts")
