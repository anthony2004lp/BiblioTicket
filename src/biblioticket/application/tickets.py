import json
import re
import unicodedata
from datetime import UTC, date, datetime
from functools import wraps
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from PIL import Image, UnidentifiedImageError
from sqlalchemy import MetaData, func, select
from sqlalchemy.exc import IntegrityError

from biblioticket.domain.ticket import (
    FIELDS,
    LEVELS,
    PERSON,
    manual_fields,
    needs_review,
)
from biblioticket.infrastructure.filesystem import checked
from biblioticket.infrastructure.ticket_files import atomic_write, digest, markdown
from biblioticket.infrastructure.word_documents import DOCX_MIME, document_text
from biblioticket.infrastructure.workbooks import XLSX_MIME, open_evidence_workbook


def now():
    return datetime.now(UTC).isoformat()


def serialized(method):
    @wraps(method)
    def guarded(self, *args, **kwargs):
        if not self.store.mutation_lock.acquire(blocking=False):
            raise ValueError("Respaldo en curso. Reintente al terminar.")
        try:
            return method(self, *args, **kwargs)
        finally:
            self.store.mutation_lock.release()

    return guarded


class PendingFilesError(ValueError):
    """The database transaction committed; file reconciliation can be retried."""


class Tickets:
    def __init__(self, store):
        self.store = store
        meta = MetaData()
        meta.reflect(store.engine)
        self.tables = meta.tables
        self.t = self.tables["tickets"]
        self.q = self.tables["operaciones_archivos"]
        self.e = self.tables["evidencias"]
        self.people = self.tables["solicitantes"]

    def pending(self):
        with self.store.engine.connect() as c:
            return list(c.scalars(select(self.q.c.ticket_id)))

    def rows(self, table, **filters):
        with self.store.engine.connect() as c:
            return (
                c.execute(select(self.tables[table]).filter_by(**filters))
                .mappings()
                .all()
            )

    @serialized
    def category(self, level, name, parent=None, key=None, active=True):
        if level not in LEVELS:
            raise ValueError("Nivel de categoría desconocido.")
        table = self.tables["categorias_" + level]
        name = name.strip()
        if not name:
            raise ValueError("Escriba un nombre.")
        values = {
            "nombre": name,
            "normalizado": unicodedata.normalize("NFKC", name).casefold(),
            "activo": int(active),
        }
        with self.store.engine.begin() as c:
            if key is None:
                if level != "principales":
                    values["padre"] = parent
                return c.execute(table.insert().values(**values)).lastrowid
            c.execute(
                table.update()
                .where(table.c.id == key)
                .values(actualizado_en=now(), **values)
            )
            for ticket_id in c.scalars(
                select(self.t.c.id).where(
                    self.t.c[{"principales": "principal"}.get(level, level)] == key
                )
            ):
                c.exec_driver_sql(
                    "INSERT OR IGNORE INTO operaciones_archivos(ticket_id) VALUES (?)",
                    (ticket_id,),
                )
        self.recover()

    @serialized
    def delete_category(self, level, key):
        """Elimina una categoría solo cuando nada la referencia.

        Los tickets conservan su clasificación histórica: si la categoría está
        en uso, la salida correcta es deshabilitarla.
        """
        if level not in LEVELS:
            raise ValueError("Nivel de categoría desconocido.")
        table = self.tables["categorias_" + level]
        field = {"principales": "principal"}.get(level, level)
        with self.store.engine.begin() as c:
            if not c.scalar(select(table.c.id).filter_by(id=key)):
                raise ValueError("La categoría ya no existe.")
            index = LEVELS.index(level)
            if index < len(LEVELS) - 1:
                child = self.tables["categorias_" + LEVELS[index + 1]]
                children = c.scalar(
                    select(func.count()).select_from(child).where(child.c.padre == key)
                )
                if children:
                    raise ValueError(
                        f"La categoría tiene {children} subcategoría(s). "
                        "Elimínelas o deshabilítela."
                    )
            used = c.scalar(
                select(func.count())
                .select_from(self.t)
                .where(self.t.c[field] == key)
            )
            if used:
                raise ValueError(
                    f"{used} ticket(s) usan esta categoría. "
                    "Deshabilítela para conservar el historial."
                )
            c.execute(table.delete().where(table.c.id == key))

    @serialized
    def set_person_active(self, key, active):
        with self.store.engine.begin() as c:
            result = c.execute(
                self.people.update()
                .where(self.people.c.id == key)
                .values(activo=int(bool(active)), actualizado_en=now())
            )
            if result.rowcount != 1:
                raise ValueError("Solicitante no disponible.")

    @serialized
    def delete_person(self, key):
        with self.store.engine.begin() as c:
            if not c.scalar(select(self.people.c.id).filter_by(id=key)):
                raise ValueError("El solicitante ya no existe.")
            used = c.scalar(
                select(func.count())
                .select_from(self.t)
                .where(self.t.c.solicitante_id == key)
            )
            if used:
                raise ValueError(
                    f"{used} ticket(s) usan este solicitante. "
                    "Deshabilítelo para conservar el historial."
                )
            c.execute(self.people.delete().where(self.people.c.id == key))

    @serialized
    def rename_tag(self, key, name):
        table = self.tables["etiquetas"]
        name = name.strip()
        if not name:
            raise ValueError("Escriba un nombre.")
        values = {
            "nombre": name,
            "normalizado": unicodedata.normalize("NFKC", name).casefold(),
        }
        with self.store.engine.begin() as c:
            try:
                result = c.execute(
                    table.update().where(table.c.id == key).values(**values)
                )
            except IntegrityError as exc:
                raise ValueError("Ya existe una etiqueta con ese nombre.") from exc
            if result.rowcount != 1:
                raise ValueError("La etiqueta ya no existe.")

    @serialized
    def delete_tag(self, key):
        table = self.tables["etiquetas"]
        links = self.tables["ticket_etiquetas"]
        with self.store.engine.begin() as c:
            if not c.scalar(select(table.c.id).filter_by(id=key)):
                raise ValueError("La etiqueta ya no existe.")
            used = c.scalar(
                select(func.count())
                .select_from(links)
                .where(links.c.etiqueta_id == key)
            )
            if used:
                raise ValueError(
                    f"{used} ticket(s) usan esta etiqueta. "
                    "Quítela de esos tickets antes de eliminarla."
                )
            c.execute(table.delete().where(table.c.id == key))

    def audit(self, c, key, action, detail):
        c.execute(
            self.tables["historial_tickets"]
            .insert()
            .values(ticket_id=key, accion=action, detalle=detail, fecha=now())
        )

    @serialized
    def save(
        self, data, key=None, *, person=None, reason="", confirmed=False, version=None,
        attachments=(),
    ):
        with self.store.engine.begin() as c:
            old = (
                c.execute(select(self.t).filter_by(id=key)).mappings().one()
                if key
                else {}
            )
            historic = bool(old and old["historico"])
            v = manual_fields(data, historic=historic)
            if historic:
                v["revision_pendiente"] = int(needs_review(v))
            if key:
                self.ready(c, key)
                if version is not None and version != old["version"]:
                    raise ValueError(
                        "El ticket cambió. Vuelva a abrirlo antes de guardar."
                    )
                if old["eliminado_en"]:
                    raise ValueError("Restaure primero el ticket.")
            if old.get("estado") != v["estado"]:
                if v["estado"] == "Resuelto" and not confirmed:
                    raise ValueError("Confirme la resolución.")
                if (
                    v["estado"] == "Cancelado"
                    or old.get("estado") in ("Resuelto", "Cancelado")
                ) and not reason.strip():
                    raise ValueError("Indique el motivo del cambio de estado.")
            if (
                v["estado"] == "Resuelto"
                and old.get("estado") != "Resuelto"
                and not all(
                    v.get(k)
                    for k in ("nombre", "solicitud", "principal", "tipo", "subtipo")
                )
            ):
                raise ValueError("Complete los campos esenciales antes de resolver.")
            if v["estado"] == "Resuelto" and not v["resolucion"].strip():
                raise ValueError("Complete la resolución.")
            stamp = now()
            v["fecha_resolucion"] = (
                (
                    old.get("fecha_resolucion")
                    if historic and old["estado"] == "Resuelto"
                    else old.get("fecha_resolucion") or stamp
                )
                if v["estado"] == "Resuelto"
                else None
            )
            if historic and v["estado"] == "Resuelto" and "fecha_resolucion" in data:
                raw_date = data["fecha_resolucion"]
                if raw_date == old.get("fecha_resolucion"):
                    v["fecha_resolucion"] = raw_date
                else:
                    try:
                        v["fecha_resolucion"] = (
                            date.fromisoformat(raw_date).isoformat()
                            if raw_date
                            else None
                        )
                    except ValueError as exc:
                        raise ValueError(
                            "Ingrese la fecha histórica de resolución como AAAA-MM-DD."
                        ) from exc
            v["actualizado_en"] = stamp
            for level, field in zip(
                LEVELS, ("principal", "tipo", "subtipo"), strict=True
            ):
                if historic and not v[field]:
                    v[field] = None
                    continue
                cat = self.tables["categorias_" + level]
                row = (
                    c.execute(select(cat).filter_by(id=v[field]))
                    .mappings()
                    .one_or_none()
                )
                if not row or (
                    not row["activo"]
                    and any(
                        old.get(f) != v[f] for f in ("principal", "tipo", "subtipo")
                    )
                ):
                    raise ValueError("Seleccione una clasificación activa.")
            if (
                old.get("codigo") != v["codigo"]
                and checked(self.store.root / "tickets" / v["codigo"]).exists()
            ):
                raise ValueError(
                    "Código reservado. Revise los tickets activos y la papelera."
                )
            person_values = {f: v[f] for f in PERSON}
            if person is None and old:
                person = old["solicitante_id"]
            if not person and v["nombre"]:
                person = c.execute(
                    self.people.insert().values(**person_values)
                ).lastrowid
            v["solicitante_id"] = person or None
            if key:
                v["version"] = old["version"] + 1
                v["conocimiento_validado"] = 0
                c.execute(self.t.update().where(self.t.c.id == key).values(**v))
            else:
                key = c.execute(self.t.insert().values(creado_en=stamp, **v)).lastrowid
            detail = {
                f: [old.get(f), v[f]]
                for f in (
                    "codigo",
                    "estado",
                    "prioridad",
                    "principal",
                    "tipo",
                    "subtipo",
                )
                if old.get(f) != v[f]
            }
            detail["campos"] = [f for f in FIELDS if old.get(f) != v[f]]
            if reason:
                detail["motivo"] = reason
            self.tags(c, key, v["palabras_clave"])
            for replaced_id, source in attachments:
                path = checked(Path(source))
                with path.open("rb") as stream:
                    content = stream.read(self.image_limit() + 1)
                self._queue_evidence(c, key, path.name, content, replaced_id)
            self.audit(
                c,
                key,
                "Edición" if old else "Alta",
                json.dumps(detail, ensure_ascii=False),
            )
            c.execute(
                self.q.insert().values(ticket_id=key, codigo_anterior=old.get("codigo"))
            )
        try:
            self.sync(key)
        except (OSError, ValueError) as exc:
            raise PendingFilesError(
                "Datos guardados en SQLite. Los archivos están pendientes de sincronización."
            ) from exc
        return key

    def tags(self, c, key, labels):
        c.exec_driver_sql("DELETE FROM ticket_etiquetas WHERE ticket_id=?", (key,))
        for label in labels.split(","):
            label = label.strip()
            if label:
                normalized = unicodedata.normalize("NFKC", label).casefold()
                c.exec_driver_sql(
                    "INSERT OR IGNORE INTO etiquetas(nombre,normalizado) VALUES (?,?)",
                    (label, normalized),
                )
                c.exec_driver_sql(
                    "INSERT OR IGNORE INTO ticket_etiquetas SELECT ?,id FROM etiquetas WHERE normalizado=?",
                    (key, normalized),
                )

    def ready(self, c, key):
        if c.scalar(select(self.q.c.ticket_id).filter_by(ticket_id=key)):
            raise ValueError(
                "Hay una operación pendiente. Reintente la sincronización."
            )

    @serialized
    def trash(self, key, deleted):
        with self.store.engine.begin() as c:
            self.ready(c, key)
            t = c.execute(select(self.t).filter_by(id=key)).mappings().one()
            if not deleted:
                for e in c.execute(
                    select(self.e).filter_by(ticket_id=key, eliminado_en=None)
                ).mappings():
                    path = self.evidence_path(t["codigo"], e["archivo"])
                    if digest(path.read_bytes()) != e["sha256"]:
                        raise ValueError("Evidencia dañada. Revise el respaldo.")
            c.execute(
                self.t.update()
                .where(self.t.c.id == key)
                .values(
                    eliminado_en=now() if deleted else None,
                    conocimiento_validado=0,
                    actualizado_en=now(),
                    version=self.t.c.version + 1,
                )
            )
            self.audit(c, key, "Papelera" if deleted else "Restauración", "")
            c.execute(self.q.insert().values(ticket_id=key))
        self.sync(key)

    def folder(self, code):
        if not re.fullmatch(r"#[0-9]+", code):
            raise ValueError("Ruta de ticket inválida.")
        return checked(self.store.root / "tickets" / code)

    def image_limit(self):
        with self.store.engine.connect() as c:
            value = c.exec_driver_sql(
                "SELECT valor FROM configuracion WHERE clave='limite_imagen_mb'"
            ).scalar()
        return int(value or 25) * 1024**2

    @serialized
    def set_image_limit(self, mb):
        if not 1 <= mb <= 100:
            raise ValueError("Seleccione un límite entre 1 y 100 MB.")
        with self.store.engine.begin() as c:
            c.exec_driver_sql(
                "UPDATE configuracion SET valor=? WHERE clave='limite_imagen_mb'",
                (str(mb),),
            )

    def evidence_path(self, code, filename):
        if not re.fullmatch(r"[0-9a-f]{32}\.(png|jpe?g|webp|xlsx|docx)", filename):
            raise ValueError("Ruta de evidencia inválida.")
        return checked(self.folder(code) / "evidencias" / filename)

    def image_mime(self, name, data):
        suffix = Path(name).suffix.lower()
        formats = {".jpg": "jpeg", ".jpeg": "jpeg", ".png": "png", ".webp": "webp"}
        if (
            Path(name).name != name
            or suffix not in formats
            or not 0 < len(data) <= self.image_limit()
        ):
            raise ValueError("Revise la extensión y el límite de tamaño de la imagen.")
        try:
            with Image.open(BytesIO(data)) as image:
                if (
                    image.format.lower() != formats[suffix]
                    or image.width * image.height > 32_000_000
                ):
                    raise ValueError("Contenido o dimensiones de imagen no válidos.")
                image.verify()
            with Image.open(BytesIO(data)) as image:
                image.load()
        except (
            OSError,
            UnidentifiedImageError,
            Image.DecompressionBombError,
            SyntaxError,
        ) as exc:
            raise ValueError("La imagen está dañada o excede los límites.") from exc
        return "image/" + formats[suffix]

    def _queue_evidence(self, c, key, name, data, replaced_id=None):
        suffix = Path(name).suffix.lower()
        if Path(name).name != name or not 0 < len(data) <= self.image_limit():
            raise ValueError("Revise el nombre y el tamaño de la evidencia.")
        if suffix == ".docx":
            document_text(data)
            mime = DOCX_MIME
        elif suffix == ".xlsx":
            open_evidence_workbook(data).close()
            mime = XLSX_MIME
        else:
            mime = self.image_mime(name, data)
        if replaced_id is not None:
            result = c.execute(self.e.update().filter_by(
                ticket_id=key, id=replaced_id, eliminado_en=None
            ).values(eliminado_en=now()))
            if result.rowcount != 1:
                raise ValueError("La evidencia elegida ya no está disponible.")
        eid = c.execute(self.e.insert().values(
            ticket_id=key, nombre_original=name, nombre_visible=name,
            archivo=uuid4().hex + suffix, mime=mime, bytes=len(data),
            sha256=digest(data), creado_en=now(),
        )).lastrowid
        c.execute(self.tables["evidencias_pendientes"].insert().values(
            evidencia_id=eid, contenido=data
        ))
        if replaced_id is None:
            self.audit(c, key, "Adjuntar evidencia", str(eid))
        else:
            self.audit(c, key, "Reemplazar evidencia", f"{replaced_id} → {eid}")

    @serialized
    def attach(self, key, name, data):
        with self.store.engine.begin() as c:
            self.ready(c, key)
            if c.scalar(select(self.t.c.eliminado_en).filter_by(id=key)):
                raise ValueError("Ticket en papelera.")
            self._queue_evidence(c, key, name, data)
            c.execute(self.q.insert().values(ticket_id=key))
        self.sync(key)

    @serialized
    def sync(self, key, preserve=False):
        try:
            self._write_files(key, preserve)
        except (OSError, ValueError) as exc:
            with self.store.engine.begin() as c:
                c.execute(
                    self.q.update()
                    .where(self.q.c.ticket_id == key)
                    .values(
                        estado="error",
                        intentos=self.q.c.intentos + 1,
                        error=type(exc).__name__,
                    )
                )
            raise

    def _write_files(self, key, preserve):
        with self.store.engine.begin() as c:
            op = (
                c.execute(select(self.q).filter_by(ticket_id=key))
                .mappings()
                .one_or_none()
            )
            t = c.execute(select(self.t).filter_by(id=key)).mappings().one()
            folder = self.folder(t["codigo"])
            if op and op["codigo_anterior"] and op["codigo_anterior"] != t["codigo"]:
                before = self.folder(op["codigo_anterior"])
                if before.exists():
                    before.rename(folder)
            folder.mkdir(exist_ok=True)
            evidence = (
                c.execute(
                    select(self.e)
                    .filter_by(ticket_id=key, eliminado_en=None)
                    .order_by(self.e.c.id)
                )
                .mappings()
                .all()
            )
            pending = self.tables["evidencias_pendientes"]
            queued = c.execute(select(pending, self.e.c.archivo, self.e.c.sha256)
                               .join(self.e, self.e.c.id == pending.c.evidencia_id)
                               .where(self.e.c.ticket_id == key)).mappings().all()
            for entry in queued:
                if digest(entry["contenido"]) != entry["sha256"]:
                    raise ValueError("La evidencia pendiente no coincide con su hash.")
                target = self.evidence_path(t["codigo"], entry["archivo"])
                target.parent.mkdir(exist_ok=True)
                atomic_write(target, entry["contenido"])
            c.execute(pending.delete().where(pending.c.evidencia_id.in_(
                select(self.e.c.id).filter_by(ticket_id=key)
            )))
            originals = self.tables["originales_importacion"]
            items = self.tables["items_importacion"]
            for original in c.execute(
                select(originals)
                .filter_by(ticket_id=key)
                .where(originals.c.pendiente.is_not(None))
            ).mappings():
                if not re.fullmatch(
                    r"[a-f0-9]{32}\.(txt|md|png|jpe?g|webp)", original["archivo"]
                ):
                    raise ValueError("Ruta de original inválida.")
                data = original["pendiente"]
                if digest(data) != original["sha256"]:
                    raise ValueError("Original pendiente dañado.")
                directory = checked(folder / "original")
                directory.mkdir(exist_ok=True)
                atomic_write(directory / original["archivo"], data)
                if original["evidencia_id"]:
                    filename = c.scalar(
                        select(self.e.c.archivo).filter_by(id=original["evidencia_id"])
                    )
                    destination = self.evidence_path(t["codigo"], filename)
                    destination.parent.mkdir(exist_ok=True)
                    atomic_write(destination, data)
                c.execute(
                    originals.update()
                    .filter_by(id=original["id"])
                    .values(pendiente=None)
                )
            for item in c.execute(
                select(items).filter_by(ticket_id=key, resultado="Pendiente")
            ).mappings():
                c.execute(
                    items.update()
                    .filter_by(id=item["id"])
                    .values(resultado="Combinado" if item["anterior"] else "Alta")
                )
            c.execute(
                items.update()
                .filter_by(ticket_id=key, resultado="Reversión pendiente")
                .values(resultado="Revertido")
            )
            names = [
                c.scalar(
                    select(self.tables["categorias_" + level].c.nombre).filter_by(
                        id=t[field]
                    )
                )
                for level, field in zip(
                    LEVELS, ("principal", "tipo", "subtipo"), strict=True
                )
            ]
            data = markdown(t, names, evidence)
            path = checked(folder / "ticket.md")
            if path.exists():
                current = path.read_bytes()
                if digest(current) not in (t["md_hash"], digest(data)):
                    if not preserve:
                        raise ValueError(
                            "Markdown modificado fuera de BiblioTicket. Conserve una copia y regenere."
                        )
                    atomic_write(
                        folder / ("ticket-externo-" + uuid4().hex + ".md"), current
                    )
            atomic_write(path, data)
            c.execute(
                self.t.update().where(self.t.c.id == key).values(md_hash=digest(data))
            )
            c.execute(self.q.delete().where(self.q.c.ticket_id == key))

    def recover(self):
        for key in self.pending():
            try:
                self.sync(key)
            except (OSError, ValueError):
                continue

    @serialized
    def edit_person(self, key, values):
        if not values["nombre"].strip() or (
            values["email"]
            and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", values["email"])
        ):
            raise ValueError("Revise el nombre y correo.")
        with self.store.engine.begin() as c:
            c.execute(
                self.people.update()
                .where(self.people.c.id == key)
                .values(actualizado_en=now(), **{f: values[f] for f in PERSON})
            )

    @serialized
    def change_evidence(self, key, eid, name):
        with self.store.engine.begin() as c:
            self.ready(c, key)
            if c.scalar(select(self.t.c.eliminado_en).filter_by(id=key)):
                raise ValueError("Restaure primero el ticket.")
            if name is not None and not name.strip():
                raise ValueError("Escriba un nombre visible.")
            values = (
                {"nombre_visible": name}
                if name is not None
                else {"eliminado_en": now()}
            )
            result = c.execute(
                self.e.update()
                .filter_by(ticket_id=key, id=eid, eliminado_en=None)
                .values(**values)
            )
            if result.rowcount != 1:
                raise ValueError("Evidencia no disponible.")
            self.audit(
                c, key, "Editar evidencia" if name else "Retirar evidencia", str(eid)
            )
            c.execute(self.q.insert().values(ticket_id=key))
        self.sync(key)
