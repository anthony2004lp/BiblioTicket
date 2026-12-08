"""Importaciones confirmadas, una transacción por carpeta."""

import json
import re
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from biblioticket.domain.dates import canonical
from biblioticket.domain.ticket import (
    FIELDS,
    LEVELS,
    PERSON,
    PRIORITIES,
    STATES,
)
from biblioticket.domain.ticket import (
    needs_review as review_required,
)
from biblioticket.infrastructure.filesystem import checked
from biblioticket.infrastructure.historical import IMAGES, norm, preview, safe_source
from biblioticket.infrastructure.ticket_files import digest

from .tickets import now, serialized

# Declarar la resolución y aprobar una fuente de conocimiento son decisiones distintas.
RESOLUTIONS = (
    "Todas están resueltas",
    "Solo algunas están resueltas",
    "Ninguna está resuelta",
)


class Imports:
    def __init__(self, store):
        self.store = store
        self.s = store.tickets
        self.items = self.s.tables["items_importacion"]
        self.batches = self.s.tables["lotes_importacion"]
        self.originals = self.s.tables["originales_importacion"]

    def scan(self, folder, selected=None):
        row = preview(folder, self.store.root, selected)
        for level, field in zip(LEVELS, ("principal", "tipo", "subtipo"), strict=True):
            name = row.fields.get(field)
            if not name:
                continue
            choices = [
                cat
                for cat in self.s.rows("categorias_" + level)
                if cat["activo"] and norm(cat["nombre"]) == norm(name)
            ]
            parent = {"tipo": "principal", "subtipo": "tipo"}.get(field)
            if parent:
                choices = [
                    cat for cat in choices if cat["padre"] == row.fields.get(parent)
                ]
            row.fields[field] = choices[0]["id"] if len(choices) == 1 else None
            if not row.fields[field]:
                row.warnings.append("Categoría por revisar: " + name)
        raw = row.fields.get("estado", "")
        state = next((s for s in STATES if norm(s) == norm(raw)), None)
        if raw and not state:
            row.warnings.append("Estado desconocido: " + raw)
        row.fields["estado"] = state or "Por confirmar"
        raw = row.fields.get("prioridad", "")
        row.fields["prioridad"] = next(
            (p for p in PRIORITIES if norm(p) == norm(raw)), "Media"
        )
        existing = self.s.rows("tickets", codigo=row.fields.get("codigo", ""))
        if existing:
            with self.store.engine.connect() as c:
                row.expected_history = self.last_event(c, existing[0]["id"])
            row.warnings.append(
                "Código existente; se omitirá salvo combinación confirmada."
            )
        with self.store.engine.connect() as c:
            duplicates = c.scalars(
                select(self.items.c.codigo).where(
                    self.items.c.huella == row.fingerprint,
                    self.items.c.resultado.in_(("Alta", "Combinado", "Pendiente")),
                )
            ).all()
        if duplicates:
            row.warnings.append(
                "Contenido registrado: " + ", ".join(sorted(set(duplicates)))
            )
        for name in row.files:
            path = checked(row.folder / name)
            if path.suffix.lower() in IMAGES:
                try:
                    with path.open("rb") as stream:
                        self.s.image_mime(
                            path.name, stream.read(self.s.image_limit() + 1)
                        )
                except (OSError, ValueError) as exc:
                    row.errors.append(f"{name}: {exc}")
        if row.fields.get("email") and not re.fullmatch(
            r"[^\s@]+@[^\s@]+\.[^\s@]+", row.fields["email"]
        ):
            row.warnings.append("Correo por revisar")
        for key in ("fecha_registro", "fecha_resolucion"):
            raw = row.fields.get(key)
            if not raw:
                continue
            row.fields[key] = canonical(raw) or ""
            if not row.fields[key]:
                row.warnings.append(f"Revisar {key}: {raw}")
        return row

    def last_event(self, c, key):
        h = self.s.tables["historial_tickets"]
        return c.scalar(select(func.max(h.c.id)).filter_by(ticket_id=key))

    def run(self, rows, cancel=lambda: False, progress=lambda *_: None):
        with self.store.engine.begin() as c:
            batch = c.execute(
                self.batches.insert().values(fecha=now(), estado="En curso")
            ).lastrowid
        status = "Interrumpido"
        try:
            for i, row in enumerate(rows):
                if cancel():
                    status = "Cancelado"
                    break
                with self.store.engine.begin() as c:
                    item = c.execute(
                        self.items.insert().values(
                            lote_id=batch,
                            origen=str(row.folder),
                            codigo=row.fields.get("codigo"),
                            fuente=row.source,
                            manifiesto=json.dumps(
                                {"archivos": row.files, "avisos": row.warnings},
                                ensure_ascii=False,
                            ),
                            resultado="Preparando",
                            huella=row.fingerprint,
                        )
                    ).lastrowid
                try:
                    self.apply(row, item)
                except (ValueError, OSError, SQLAlchemyError) as exc:
                    with self.store.engine.begin() as c:
                        c.execute(
                            self.items.update()
                            .where(
                                self.items.c.id == item,
                                self.items.c.resultado == "Preparando",
                            )
                            .values(
                                resultado="Error",
                                detalle=str(exc)
                                if not isinstance(exc, SQLAlchemyError)
                                else "Error en la transacción SQLite",
                            )
                        )
                progress(i + 1, len(rows))
            else:
                status = "Finalizado"
        finally:
            with self.store.engine.begin() as c:
                c.execute(
                    self.batches.update()
                    .where(self.batches.c.id == batch)
                    .values(estado=status)
                )
        return batch

    @staticmethod
    def code(fields):
        value = str(fields.get("codigo", "")).strip().removeprefix("#")
        return "#" + value if value else ""

    @staticmethod
    def valid_code(code):
        return re.fullmatch(r"#[0-9]{1,120}", code) is not None

    def existing_codes(self, codes):
        column = self.s.t.c.codigo
        with self.store.engine.connect() as connection:
            return set(connection.scalars(select(column).where(column.in_(codes))))

    def resolvable(self, row):
        """Solo un caso con resolución y datos exigidos puede quedar Resuelto."""
        fields = row.fields
        return bool(
            (fields.get("resolucion") or "").strip()
            and (fields.get("nombre") or "").strip()
            and (fields.get("solicitud") or "").strip()
            and fields.get("subtipo")
        )

    @staticmethod
    def needs_review(fields):
        return review_required(fields)

    def apply_resolution(self, rows, mode, chosen=()):
        """Traduce la respuesta del lote: códigos resueltos y casos excluidos."""
        if mode not in RESOLUTIONS:
            raise ValueError("Indique cómo están los casos respecto a su resolución.")
        picked = set(chosen)
        codes = set()
        excluded = []
        for index, row in enumerate(rows):
            resolvable = self.resolvable(row)
            if mode == RESOLUTIONS[0]:
                resolved = resolvable
            elif mode == RESOLUTIONS[1]:
                resolved = index in picked and resolvable
            else:
                resolved = False
            code = self.code(row.fields)
            if resolved:
                row.fields["estado"] = "Resuelto"
                row.confirmed = True
                if code:
                    codes.add(code)
                continue
            row.confirmed = False
            if row.fields.get("estado") == "Resuelto":
                row.fields["estado"] = "Por confirmar"
            if mode == RESOLUTIONS[2] or (
                mode == RESOLUTIONS[1] and index not in picked
            ):
                continue
            if not (row.fields.get("resolucion") or "").strip():
                reason = "Sin texto de resolución"
            elif not resolvable:
                reason = "Clasificación incompleta"
            else:
                continue
            row.warnings.append(f"{reason}: queda para revisión, fuera de la base.")
            if code:
                excluded.append((code, reason))
        return codes, excluded

    def promote(self, batch, codes=None, *, approved_sources=None):
        """Añade a la biblioteca los casos resueltos y completos del lote importado."""
        added, skipped = [], []
        with self.store.engine.connect() as c:
            items = list(
                c.execute(select(self.items).filter_by(lote_id=batch)).mappings()
            )
        for item in items:
            code = item["codigo"] or ""
            if codes is not None and code not in codes:
                continue
            if approved_sources is not None and (
                (item["origen"], code) not in approved_sources
                or item["resultado"] == "Combinado"
            ):
                continue
            if item["resultado"] not in ("Alta", "Combinado", "Pendiente"):
                skipped.append((code, f"{item['resultado']} en este lote"))
                continue
            if not item["ticket_id"]:
                skipped.append((code, "Sin ticket asociado"))
                continue
            reason = self.blocked(item["ticket_id"])
            if reason:
                skipped.append((code, reason))
                continue
            try:
                self.store.knowledge.validate(item["ticket_id"])
            except ValueError as exc:
                skipped.append((code, str(exc)))
            else:
                added.append(code)
        return {"added": added, "skipped": skipped}

    def blocked(self, key):
        """Motivo legible por el que un ticket importado no entra a la base."""
        ticket = self.store.knowledge.ticket(key)
        if not ticket:
            return "Ticket inexistente"
        if ticket["eliminado_en"]:
            return "Ticket eliminado"
        if not (ticket["resolucion"] or "").strip():
            return "Sin texto de resolución"
        if ticket["estado"] != "Resuelto":
            return "Sin estado Resuelto"
        if ticket["revision_pendiente"]:
            return "Faltan datos por revisar"
        return ""

    @serialized
    def apply(self, row, item):
        if row.errors:
            raise ValueError("; ".join(row.errors))
        root = safe_source(row.folder, self.store.root)
        code = self.code(row.fields)
        if not self.valid_code(code):
            raise ValueError("Corrija el código antes de importar.")
        t = self.s.t
        with self.store.engine.begin() as c:
            old = c.execute(select(t).filter_by(codigo=code)).mappings().one_or_none()
            repeat = c.scalar(
                select(self.items.c.id)
                .where(
                    self.items.c.huella == row.fingerprint,
                    self.items.c.resultado.in_(("Alta", "Combinado", "Pendiente")),
                )
                .limit(1)
            )
            if (old and not row.update) or (
                repeat and not row.distinct and not (old and row.update)
            ):
                c.execute(
                    self.items.update()
                    .filter_by(id=item)
                    .values(
                        resultado="Omitido",
                        detalle="Código o contenido ya registrado",
                        ticket_id=old["id"] if old else None,
                    )
                )
                return
            if old:
                self.s.ready(c, old["id"])
                if (
                    old["eliminado_en"]
                    or self.last_event(c, old["id"]) != row.expected_history
                ):
                    raise ValueError(
                        "Ticket eliminado o modificado desde la previsualización."
                    )
            elif self.s.folder(code).exists():
                raise ValueError("Ya existe una carpeta de destino.")
            v = {f: row.fields.get(f, "") for f in FIELDS}
            if old:
                for f in FIELDS:
                    if not v[f] or (f == "estado" and v[f] == "Por confirmar"):
                        v[f] = old[f]
            if old and row.update and row.clear_resolution:
                v["resolucion"] = ""
            v["codigo"] = code
            for f in ("principal", "tipo", "subtipo"):
                v[f] = int(v[f]) if v[f] else None
            for level, f in zip(LEVELS, ("principal", "tipo", "subtipo"), strict=True):
                if v[f]:
                    cat = self.s.tables["categorias_" + level]
                    if not c.scalar(select(cat.c.activo).filter_by(id=v[f])):
                        raise ValueError("Categoría inexistente o desactivada.")
            v["estado"] = v["estado"] or "Por confirmar"
            v["prioridad"] = v["prioridad"] or "Media"
            if (
                v["estado"] not in (*STATES, "Por confirmar")
                or v["prioridad"] not in PRIORITIES
            ):
                raise ValueError("Estado o prioridad inválidos.")
            if v["estado"] == "Resuelto" and not row.confirmed:
                raise ValueError("Confirme la resolución antes de importar.")
            if (
                old
                and v["estado"] != old["estado"]
                and (
                    old["estado"] in ("Resuelto", "Cancelado")
                    or v["estado"] == "Cancelado"
                )
            ):
                raise ValueError(
                    "Realice este cambio de estado desde Editar ticket con su motivo."
                )
            registro = canonical(v["fecha_registro"])
            v["fecha_registro"] = registro or None
            resolution = canonical(row.fields.get("fecha_resolucion"))
            if not resolution and old:
                resolution = old["fecha_resolucion"]
            v["fecha_resolucion"] = resolution if v["estado"] == "Resuelto" else None
            v["revision_pendiente"] = int(self.needs_review(v))
            v.update(
                historico=old["historico"] if old else 1,
                conocimiento_validado=0,
                actualizado_en=now(),
            )
            person = old and old["solicitante_id"]
            if row.person:
                person = row.person
            elif v["nombre"] and (not person or any(v[f] != old[f] for f in PERSON)):
                values = {f: v[f] or "" for f in PERSON}
                matches = (
                    c.execute(select(self.s.people.c.id).filter_by(**values))
                    .scalars()
                    .all()
                    if values["user"] or values["email"]
                    else []
                )
                person = (
                    matches[0]
                    if len(matches) == 1
                    else c.execute(self.s.people.insert().values(**values)).lastrowid
                )
            v["solicitante_id"] = person
            if old:
                key = old["id"]
                c.execute(
                    t.update().filter_by(id=key).values(version=old["version"] + 1, **v)
                )
            else:
                key = c.execute(t.insert().values(creado_en=now(), **v)).lastrowid
            self.s.tags(c, key, v["palabras_clave"] or "")
            for name, sha in row.files.items():
                path = checked(root / name)
                if not path.is_relative_to(root):
                    raise ValueError("Ruta fuera del origen.")
                image = path.suffix.lower() in IMAGES
                limit = self.s.image_limit() if image else 8 * 1024**2
                with path.open("rb") as stream:
                    data = stream.read(limit + 1)
                if len(data) > limit or digest(data) != sha:
                    raise ValueError("El archivo cambió o excede el límite: " + name)
                eid = None
                if image:
                    mime = self.s.image_mime(path.name, data)
                    existing = c.scalar(
                        select(self.s.e.c.id).filter_by(
                            ticket_id=key, sha256=sha, eliminado_en=None
                        )
                    )
                    if not existing:
                        eid = c.execute(
                            self.s.e.insert().values(
                                ticket_id=key,
                                nombre_original=path.name,
                                nombre_visible=row.labels.get(name) or path.name,
                                archivo=uuid4().hex + path.suffix.lower(),
                                mime=mime,
                                bytes=len(data),
                                sha256=sha,
                                creado_en=now(),
                            )
                        ).lastrowid
                c.execute(
                    self.originals.insert().values(
                        item_id=item,
                        ticket_id=key,
                        nombre=name,
                        archivo=uuid4().hex + path.suffix.lower(),
                        sha256=sha,
                        evidencia_id=eid,
                        pendiente=data,
                    )
                )
            self.s.audit(c, key, "Importación", str(item))
            c.execute(
                self.items.update()
                .filter_by(id=item)
                .values(
                    ticket_id=key,
                    codigo=code,
                    resultado="Pendiente",
                    anterior=json.dumps(dict(old), ensure_ascii=False) if old else None,
                    historial_id=self.last_event(c, key),
                )
            )
            c.execute(self.s.q.insert().values(ticket_id=key))
        self.s.sync(key)

    def undo_preview(self, batch):
        with self.store.engine.connect() as c:
            result = []
            for item in c.execute(
                select(self.items)
                .filter_by(lote_id=batch)
                .order_by(self.items.c.id.desc())
            ).mappings():
                if item["resultado"] not in ("Alta", "Combinado"):
                    continue
                ok = item["historial_id"] == self.last_event(c, item["ticket_id"])
                result.append(
                    (item["id"], item["codigo"], "Revertir" if ok else "Conflicto")
                )
            return result

    @serialized
    def undo(self, batch):
        for item_id, _, action in self.undo_preview(batch):
            if action != "Revertir":
                continue
            with self.store.engine.begin() as c:
                it = (
                    c.execute(select(self.items).filter_by(id=item_id)).mappings().one()
                )
                key = it["ticket_id"]
                self.s.ready(c, key)
                if it["historial_id"] != self.last_event(c, key):
                    continue
                before = json.loads(it["anterior"]) if it["anterior"] else None
                if before:
                    for f in ("id", "md_hash", "version"):
                        before.pop(f)
                    before.update(actualizado_en=now(), version=self.s.t.c.version + 1)
                    c.execute(self.s.t.update().filter_by(id=key).values(**before))
                    self.s.tags(c, key, before["palabras_clave"] or "")
                    added = select(self.originals.c.evidencia_id).filter_by(
                        item_id=item_id
                    )
                    c.execute(
                        self.s.e.update()
                        .where(self.s.e.c.id.in_(added))
                        .values(eliminado_en=now())
                    )
                else:
                    c.execute(
                        self.s.t.update()
                        .filter_by(id=key)
                        .values(
                            eliminado_en=now(),
                            conocimiento_validado=0,
                            version=self.s.t.c.version + 1,
                            actualizado_en=now(),
                        )
                    )
                self.s.audit(c, key, "Reversión de lote", str(batch))
                c.execute(
                    self.items.update()
                    .filter_by(id=item_id)
                    .values(resultado="Reversión pendiente")
                )
                c.execute(self.s.q.insert().values(ticket_id=key))
            self.s.sync(key)
            if before and before["conocimiento_validado"]:
                self.store.knowledge.validate(key)
