"""Biblioteca de conocimiento: validación humana, procedimientos y plantillas."""

import hashlib
import re
import unicodedata

from sqlalchemy import select

from biblioticket.infrastructure.filesystem import checked
from biblioticket.infrastructure.ticket_files import digest

from .tickets import now, serialized

SECTIONS = ("solicitud", "diagnostico", "resolucion")


def normalized(value):
    value = unicodedata.normalize("NFKC", value or "").casefold()
    return " ".join(value.split())


def sanitize(value):
    """Minimiza datos personales antes de indexar semánticamente."""
    value = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "[correo]", value or "")
    value = re.sub(r"(?<!\d)(?:\+?\d[\d\s-]{7,}\d)(?!\d)", "[teléfono]", value)
    value = re.sub(
        r"(?i)\b(password|contrase[ñn]a|token|api[_ -]?key|secret)\s*[:=]\s*\S+",
        r"\1: [oculto]",
        value,
    )
    return re.sub(r"(?i)\bBearer\s+\S+", "Bearer [oculto]", value).strip()


class Knowledge:
    def __init__(self, store):
        self.store = store
        self.s = store.tickets
        self.docs = self.s.tables["documentos_conocimiento"]
        self.procedure_table = self.s.tables["procedimientos"]
        self.template_table = self.s.tables["plantillas"]
        self.favorite_table = self.s.tables["favoritos"]

    def ticket(self, key):
        with self.store.engine.connect() as c:
            return (
                c.execute(select(self.s.t).filter_by(id=key)).mappings().one_or_none()
            )

    def category_names(self, ticket):
        names = []
        with self.store.engine.connect() as c:
            for level, field in (
                ("principales", "principal"),
                ("tipo", "tipo"),
                ("subtipo", "subtipo"),
            ):
                table = self.s.tables["categorias_" + level]
                names.append(
                    c.scalar(select(table.c.nombre).filter_by(id=ticket[field]))
                )
        return " / ".join(name for name in names if name)

    def document_text(self, ticket, category):
        lines = [
            f"CÓDIGO: {ticket['codigo']}",
            f"CATEGORÍA: {category}",
            f"ASUNTO: {ticket['asunto'] or ''}",
        ]
        for section in SECTIONS:
            lines.extend(("", f"## {section.upper()}", ticket[section] or ""))
        return "\n".join(lines).strip()

    def eligible(self, ticket):
        return bool(
            ticket
            and ticket["estado"] == "Resuelto"
            and (ticket["resolucion"] or "").strip()
            and not ticket["eliminado_en"]
            and not ticket["revision_pendiente"]
        )

    def build(self, key, *, validate=False):
        ticket = self.ticket(key)
        if not ticket:
            raise ValueError("Ticket inexistente.")
        if validate and not self.eligible(ticket):
            raise ValueError(
                "Solo un ticket resuelto, completo y no eliminado puede validarse."
            )
        category = self.category_names(ticket)
        path = checked(self.s.folder(ticket["codigo"]) / "ticket.md")
        data = path.read_bytes() if path.is_file() else b""
        if not data or digest(data) != ticket["md_hash"]:
            raise ValueError("Sincronice el Markdown antes de validar la fuente.")
        canonical = data.decode("utf-8")
        # Solo las secciones revisadas. La ficha personal y los adjuntos quedan fuera del contexto.
        for field in SECTIONS:
            section = f"## {field.upper()}\n{ticket[field] or ''}\n"
            if section not in canonical:
                raise ValueError(
                    "El Markdown y el ticket no coinciden. Sincronice el ticket."
                )
        body = sanitize(self.document_text(ticket, category))
        stamp = now()
        with self.store.engine.begin() as c:
            self.drop_document(c, "ticket", key)
            if validate:
                c.execute(
                    self.s.t.update()
                    .filter_by(id=key)
                    .values(conocimiento_validado=1, actualizado_en=stamp)
                )
            c.exec_driver_sql(
                """INSERT INTO documentos_conocimiento(fuente_tipo,fuente_id,version_fuente,
                    codigo,titulo,categoria,texto,hash,estado_indexacion,creado_en,actualizado_en)
                VALUES ('ticket',?,?,?,?,?,?,?, 'Pendiente',?,?)
                ON CONFLICT(fuente_tipo,fuente_id) DO UPDATE SET
                    version_fuente=excluded.version_fuente, codigo=excluded.codigo,
                    titulo=excluded.titulo, categoria=excluded.categoria,
                    texto=excluded.texto, hash=excluded.hash,
                    estado_indexacion=excluded.estado_indexacion,
                    actualizado_en=excluded.actualizado_en""",
                (
                    key,
                    ticket["version"],
                    ticket["codigo"],
                    ticket["asunto"] or ticket["codigo"],
                    category,
                    body,
                    digest(body.encode()),
                    stamp,
                    stamp,
                ),
            )
            if validate:
                self.s.audit(c, key, "Validar para biblioteca", category)
        return key

    @serialized
    def validate(self, key):
        if key in self.store.tickets.pending():
            raise ValueError("Sincronice el ticket antes de validarlo.")
        return self.build(key, validate=True)

    @serialized
    def revoke(self, key):
        with self.store.engine.begin() as c:
            c.execute(
                self.s.t.update()
                .filter_by(id=key)
                .values(conocimiento_validado=0, actualizado_en=now())
            )
            self.drop_document(c, "ticket", key)
            self.s.audit(c, key, "Retirar de biblioteca", "")

    def drop_document(self, c, kind, key):
        params = (kind, key)
        c.exec_driver_sql(
            "DELETE FROM embeddings WHERE documento_id IN (SELECT id FROM documentos_conocimiento "
            "WHERE fuente_tipo=? AND fuente_id=?)",
            params,
        )
        c.exec_driver_sql(
            "DELETE FROM documentos_conocimiento WHERE fuente_tipo=? AND fuente_id=?",
            params,
        )

    def sync_procedure(self, c, key):
        self.drop_document(c, "procedimiento", key)
        p = c.execute(select(self.procedure_table).filter_by(id=key)).mappings().one()
        if p["eliminado_en"] or p["estado_validacion"] != "Validado":
            return
        body = sanitize(p["titulo"] + "\n" + p["contenido"])
        c.execute(
            self.docs.insert().values(
                fuente_tipo="procedimiento",
                fuente_id=key,
                version_fuente=p["version"],
                codigo=f"PROC-{key}",
                titulo=p["titulo"],
                categoria=p["categoria"] or "",
                texto=body,
                hash=digest(body.encode()),
                creado_en=now(),
                actualizado_en=now(),
            )
        )

    def ensure_current(self):
        with self.store.mutation_lock, self.store.engine.begin() as c:
            keys = (
                c.exec_driver_sql(
                    "SELECT p.id FROM procedimientos p LEFT JOIN documentos_conocimiento d "
                    "ON d.fuente_tipo='procedimiento' AND d.fuente_id=p.id "
                    "WHERE p.eliminado_en IS NULL AND p.estado_validacion='Validado' "
                    "AND (d.id IS NULL OR d.version_fuente<>p.version)"
                )
                .scalars()
                .all()
            )
            for key in keys:
                self.sync_procedure(c, key)

    def sources(self, text_value="", limit=5, *, kind=None, document_id=None):
        """Consulta FTS y vigencia de las dos clases de fuentes aprobadas."""
        from .search import query_tokens

        params = {"limit": limit}
        sql = """
            SELECT d.* FROM documentos_conocimiento d
            WHERE ((d.fuente_tipo='ticket' AND EXISTS (
                SELECT 1 FROM tickets t WHERE t.id=d.fuente_id AND t.estado='Resuelto'
                AND t.eliminado_en IS NULL AND t.conocimiento_validado=1
                AND NOT t.revision_pendiente AND d.version_fuente=t.version
                AND NOT EXISTS(SELECT 1 FROM operaciones_archivos o WHERE o.ticket_id=t.id)))
            OR (d.fuente_tipo='procedimiento' AND EXISTS (
                SELECT 1 FROM procedimientos p WHERE p.id=d.fuente_id AND p.eliminado_en IS NULL
                AND p.estado_validacion='Validado' AND d.version_fuente=p.version)))
        """
        if kind:
            sql += " AND d.fuente_tipo=:kind"
            params["kind"] = kind
        if document_id is not None:
            sql += " AND d.id=:document_id"
            params["document_id"] = document_id
        match = query_tokens(text_value)
        if text_value and not match:
            return []
        if match:
            sql += (
                " AND d.id IN (SELECT rowid FROM conocimiento_fts WHERE conocimiento_fts MATCH :match)"
                " ORDER BY (SELECT rank FROM conocimiento_fts WHERE rowid=d.id AND conocimiento_fts MATCH :match)"
            )
            params["match"] = match
        else:
            sql += " ORDER BY d.actualizado_en DESC"
        return self.store.search.rows(sql + " LIMIT :limit", params)

    def library(self, text_value="", *, limit=-1):
        tickets = self.sources(text_value, limit, kind="ticket")
        with self.store.engine.connect() as c:
            procedures = [
                dict(r)
                for r in c.execute(
                    select(self.procedure_table)
                    .where(self.procedure_table.c.eliminado_en.is_(None))
                    .where(self.procedure_table.c.estado_validacion == "Validado")
                    .order_by(self.procedure_table.c.actualizado_en.desc())
                ).mappings()
            ]
        needle = normalized(text_value)
        if needle:
            procedures = [
                p
                for p in procedures
                if needle in normalized(p["titulo"] + " " + p["contenido"])
            ]
        return {"tickets": tickets, "procedimientos": procedures}

    @serialized
    def save_procedure(self, values, key=None):
        title = (values.get("titulo") or "").strip()
        content = (values.get("contenido") or "").strip()
        if not title or not content:
            raise ValueError("Complete el título y el contenido del procedimiento.")
        stamp = now()
        with self.store.engine.begin() as c:
            if key:
                result = c.execute(
                    self.procedure_table.update()
                    .where(self.procedure_table.c.id == key)
                    .where(self.procedure_table.c.eliminado_en.is_(None))
                    .values(
                        titulo=title,
                        contenido=content,
                        categoria=(values.get("categoria") or "").strip() or None,
                        estado_validacion=values.get("estado_validacion", "Borrador"),
                        version=self.procedure_table.c.version + 1,
                        actualizado_en=stamp,
                    )
                )
                if result.rowcount != 1:
                    raise ValueError("Procedimiento no disponible.")
            else:
                key = c.execute(
                    self.procedure_table.insert().values(
                        titulo=title,
                        contenido=content,
                        categoria=(values.get("categoria") or "").strip() or None,
                        estado_validacion=values.get("estado_validacion", "Borrador"),
                        creado_en=stamp,
                        actualizado_en=stamp,
                    )
                ).lastrowid
            self.sync_procedure(c, key)
        return key

    @serialized
    def delete_procedure(self, key):
        with self.store.engine.begin() as c:
            result = c.execute(
                self.procedure_table.update()
                .where(self.procedure_table.c.id == key)
                .values(eliminado_en=now(), actualizado_en=now())
            )
            if result.rowcount != 1:
                raise ValueError("Procedimiento no disponible.")

            self.drop_document(c, "procedimiento", key)

    def procedures(self, validated_only=False):
        query = select(self.procedure_table).where(
            self.procedure_table.c.eliminado_en.is_(None)
        )
        if validated_only:
            query = query.where(self.procedure_table.c.estado_validacion == "Validado")
        with self.store.engine.connect() as c:
            return [dict(r) for r in c.execute(query).mappings()]

    @serialized
    def save_template(self, values, key=None):
        title = (values.get("titulo") or "").strip()
        content = (values.get("contenido") or "").strip()
        if not title or not content:
            raise ValueError("Complete el título y el contenido de la plantilla.")
        stamp = now()
        with self.store.engine.begin() as c:
            if key:
                result = c.execute(
                    self.template_table.update()
                    .where(self.template_table.c.id == key)
                    .values(
                        titulo=title,
                        contenido=content,
                        categoria=(values.get("categoria") or "").strip() or None,
                        activo=int(values.get("activo", 1)),
                        actualizado_en=stamp,
                    )
                )
                if result.rowcount != 1:
                    raise ValueError("Plantilla no disponible.")
            else:
                key = c.execute(
                    self.template_table.insert().values(
                        titulo=title,
                        contenido=content,
                        categoria=(values.get("categoria") or "").strip() or None,
                        activo=int(values.get("activo", 1)),
                        creado_en=stamp,
                        actualizado_en=stamp,
                    )
                ).lastrowid
        return key

    @serialized
    def delete_template(self, key):
        with self.store.engine.begin() as c:
            result = c.execute(
                self.template_table.delete().where(self.template_table.c.id == key)
            )
            if result.rowcount != 1:
                raise ValueError("Plantilla no disponible.")

    def templates(self, active_only=True):
        query = select(self.template_table)
        if active_only:
            query = query.where(self.template_table.c.activo == 1)
        with self.store.engine.connect() as c:
            return [dict(r) for r in c.execute(query).mappings()]

    @serialized
    def toggle_favorite(self, key):
        with self.store.engine.begin() as c:
            if c.scalar(
                select(self.favorite_table.c.ticket_id).filter_by(ticket_id=key)
            ):
                c.execute(self.favorite_table.delete().filter_by(ticket_id=key))
                return False
            if not c.scalar(select(self.s.t.c.id).filter_by(id=key)):
                raise ValueError("Ticket inexistente.")
            c.execute(
                self.favorite_table.insert().values(ticket_id=key, creado_en=now())
            )
            return True

    def favorites(self):
        with self.store.engine.connect() as c:
            return [
                row[0] for row in c.execute(select(self.favorite_table.c.ticket_id))
            ]

    def fingerprint(self, value):
        return hashlib.sha256((value or "").encode()).hexdigest()
