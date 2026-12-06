"""Núcleo de tickets. El esquema histórico se define en esta revisión."""

from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade():
    for level, parent in (
        ("principales", None),
        ("tipo", "principales"),
        ("subtipo", "tipo"),
    ):
        relation = (
            f"padre INTEGER NOT NULL REFERENCES categorias_{parent}(id),"
            if parent
            else ""
        )
        unique = "padre, normalizado" if parent else "normalizado"
        op.execute(f"""CREATE TABLE categorias_{level} (
            id INTEGER PRIMARY KEY, {relation} nombre TEXT NOT NULL, normalizado TEXT NOT NULL,
            creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, actualizado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            activo INTEGER NOT NULL DEFAULT 1 CHECK(activo IN (0,1)), UNIQUE({unique})
            {", UNIQUE(id,padre)" if parent else ""})""")
    op.execute("""CREATE TABLE solicitantes(id INTEGER PRIMARY KEY, nombre TEXT NOT NULL,
        empresa TEXT, user TEXT, email TEXT, activo INTEGER NOT NULL DEFAULT 1 CHECK(activo IN (0,1)),
        creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, actualizado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
    op.execute("""CREATE TABLE tickets(id INTEGER PRIMARY KEY, codigo TEXT NOT NULL UNIQUE
        CHECK(length(codigo)>1 AND substr(codigo,1,1)='#' AND substr(codigo,2) NOT GLOB '*[^0-9]*'),
        solicitante_id INTEGER NOT NULL REFERENCES solicitantes, nombre TEXT NOT NULL, empresa TEXT,
        user TEXT, email TEXT, asunto TEXT, principal INTEGER NOT NULL REFERENCES categorias_principales,
        tipo INTEGER NOT NULL, subtipo INTEGER NOT NULL, solicitud TEXT NOT NULL CHECK(trim(solicitud)<>''),
        diagnostico TEXT, resolucion TEXT, observaciones TEXT, palabras_clave TEXT,
        estado TEXT NOT NULL CHECK(estado IN ('Pendiente','En proceso','En espera','Por corregir','Por consultar','Resuelto','Cancelado')),
        prioridad TEXT NOT NULL CHECK(prioridad IN ('Baja','Media','Alta','Urgente')),
        fecha_registro TEXT NOT NULL, fecha_resolucion TEXT, creado_en TEXT NOT NULL, actualizado_en TEXT NOT NULL,
        eliminado_en TEXT, version INTEGER NOT NULL DEFAULT 1, conocimiento_validado INTEGER NOT NULL DEFAULT 0,
        md_hash TEXT, FOREIGN KEY(tipo,principal) REFERENCES categorias_tipo(id,padre),
        FOREIGN KEY(subtipo,tipo) REFERENCES categorias_subtipo(id,padre),
        CHECK(estado<>'Resuelto' OR (length(trim(coalesce(resolucion,'')))>0 AND fecha_resolucion IS NOT NULL)))""")
    op.execute("""CREATE TABLE evidencias(id INTEGER PRIMARY KEY, ticket_id INTEGER NOT NULL REFERENCES tickets,
        nombre_original TEXT NOT NULL, nombre_visible TEXT NOT NULL, archivo TEXT NOT NULL UNIQUE,
        mime TEXT NOT NULL, bytes INTEGER NOT NULL, sha256 TEXT NOT NULL, creado_en TEXT NOT NULL, eliminado_en TEXT)""")
    op.execute("""CREATE TABLE historial_tickets(id INTEGER PRIMARY KEY, ticket_id INTEGER NOT NULL REFERENCES tickets,
        accion TEXT NOT NULL, detalle TEXT NOT NULL, fecha TEXT NOT NULL)""")
    op.execute("""CREATE TABLE operaciones_archivos(ticket_id INTEGER PRIMARY KEY REFERENCES tickets,
        codigo_anterior TEXT, evidencia_id INTEGER REFERENCES evidencias, contenido BLOB,
        estado TEXT NOT NULL DEFAULT 'pendiente', intentos INTEGER NOT NULL DEFAULT 0, error TEXT,
        creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
    for column in (
        "fecha_registro",
        "estado",
        "prioridad",
        "solicitante_id",
        "principal",
        "tipo",
        "subtipo",
        "eliminado_en",
    ):
        op.execute(f"CREATE INDEX ix_tickets_{column} ON tickets({column})")
    for table in ("historial_tickets", "evidencias"):
        op.execute(f"CREATE INDEX ix_{table}_ticket ON {table}(ticket_id)")
    op.execute(
        "INSERT INTO categorias_principales(nombre,normalizado) VALUES ('Mesa de Ayuda','mesa de ayuda'),('Proyectos','proyectos'),('Gestión','gestión')"
    )
    op.execute(
        "INSERT INTO categorias_tipo(padre,nombre,normalizado) VALUES (1,'ERP EXACTUS','erp exactus'),(1,'MENÚ DE APLICACIONES','menú de aplicaciones')"
    )
    for parent in (1, 2):
        op.execute(
            f"INSERT INTO categorias_subtipo(padre,nombre,normalizado) VALUES ({parent},'Solicitud','solicitud'),({parent},'Incidencia','incidencia'),({parent},'Acceso','acceso')"
        )

    op.execute(
        "CREATE TABLE etiquetas(id INTEGER PRIMARY KEY, nombre TEXT NOT NULL, normalizado TEXT NOT NULL UNIQUE)"
    )
    op.execute(
        "CREATE TABLE ticket_etiquetas(ticket_id INTEGER NOT NULL REFERENCES tickets, etiqueta_id INTEGER NOT NULL REFERENCES etiquetas, PRIMARY KEY(ticket_id,etiqueta_id))"
    )
    op.execute(
        "INSERT INTO configuracion(clave,valor) VALUES ('limite_imagen_mb','25') ON CONFLICT(clave) DO NOTHING"
    )
