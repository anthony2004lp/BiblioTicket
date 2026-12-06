import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import uuid
import zipfile
from datetime import date, datetime
from pathlib import Path, PurePosixPath, PureWindowsPath

from biblioticket.application.store import DB

from .filesystem import checked


def content_signature(connection):
    """Identifica cambios de datos, incluso bajas, entre copias de días distintos."""
    result = hashlib.sha256()
    tables = connection.execute(
        "SELECT name FROM sqlite_schema WHERE type='table' ORDER BY name"
    ).fetchall()
    for (name,) in tables:
        if name == "respaldos" or name.startswith(
            ("sqlite_", "tickets_fts", "conocimiento_fts")
        ):
            continue
        result.update(name.encode())
        quoted = name.replace('"', '""')
        for row in connection.execute(f'SELECT * FROM "{quoted}" ORDER BY rowid'):
            result.update(repr(row).encode())
    return result.hexdigest()


def backup(store, destination, cancelled=lambda: False):
    with store.mutation_lock:
        if store.tickets.pending():
            raise ValueError("Sincronice los tickets pendientes antes del respaldo.")
        return _snapshot(store, destination, cancelled)


def _snapshot(store, destination, cancelled):
    destination = checked(Path(destination))
    if destination.is_relative_to(store.root):
        raise ValueError("Seleccione un destino fuera del almacén.")
    final = (
        destination
        / f"BiblioTicket-{date.today().isoformat()}-{uuid.uuid4().hex[:8]}.zip"
    )

    def checkpoint(*_):
        if cancelled():
            raise InterruptedError("Respaldo cancelado.")

    with tempfile.TemporaryDirectory(dir=destination) as tmp:
        stage = Path(tmp)
        snapshot = stage / "snapshot.db"
        source = sqlite3.connect((store.root / DB).as_uri() + "?mode=ro", uri=True)
        target = sqlite3.connect(snapshot)
        try:
            source.backup(target, pages=128, progress=checkpoint)
            if target.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise ValueError("Falló la verificación de integridad.")
            expected = {
                f"tickets/{code}/evidencias/{name}": sha
                for code, name, sha in target.execute(
                    "SELECT t.codigo,e.archivo,e.sha256 FROM evidencias e JOIN tickets t ON t.id=e.ticket_id WHERE e.eliminado_en IS NULL"
                )
            }
            expected.update(
                {
                    f"tickets/{code}/original/{name}": sha
                    for code, name, sha in target.execute(
                        "SELECT t.codigo,o.archivo,o.sha256 FROM originales_importacion o JOIN tickets t ON t.id=o.ticket_id"
                    )
                }
            )
            signature = content_signature(target)
            version = target.execute(
                "SELECT version_num FROM alembic_version"
            ).fetchone()[0]
        finally:
            target.close()
            source.close()
        archive = stage / "backup.zip"
        hashes = {}

        def add(z, path, name):
            digest = hashlib.sha256()
            with (
                checked(path).open("rb") as src,
                z.open(name, "w", force_zip64=True) as dst,
            ):
                while chunk := src.read(1024 * 1024):
                    checkpoint()
                    digest.update(chunk)
                    dst.write(chunk)
            hashes[name] = digest.hexdigest()

        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
            add(z, snapshot, DB.as_posix())

            def fail(error):
                raise error

            for folder in ("tickets", "conocimiento", "importaciones", "reportes"):
                for parent, dirs, files in os.walk(
                    checked(store.root / folder), onerror=fail
                ):
                    for name in dirs:
                        checked(Path(parent) / name)
                    for name in files:
                        path = Path(parent) / name
                        add(z, path, path.relative_to(store.root).as_posix())
            if any(hashes.get(name) != sha for name, sha in expected.items()):
                raise ValueError("Falta una evidencia o su contenido ha cambiado.")
            z.writestr(
                "manifest.json",
                json.dumps(
                    {"schema": version, "sha256": hashes, "contenido": signature}
                ),
            )
        with zipfile.ZipFile(archive) as z:
            for name, expected in hashes.items():
                checkpoint()
                with z.open(name) as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                        raise ValueError("El respaldo no pasó la verificación.")
        archive.rename(final)
    return final


def register(store, path, schema=""):
    """Registra un respaldo publicado para auditoría y retención."""
    path = checked(Path(path))
    with path.open("rb") as stream:
        digest_value = hashlib.file_digest(stream, "sha256").hexdigest()
    with store.engine.begin() as c:
        c.exec_driver_sql(
            "INSERT INTO respaldos(ruta,fecha,tamano,sha256,esquema,estado) "
            "VALUES (?,?,?,?,?,?)",
            (
                str(path),
                datetime.now().isoformat(timespec="seconds"),
                path.stat().st_size,
                digest_value,
                schema,
                "Verificado",
            ),
        )
    return path


def registered_paths(store):
    with store.engine.connect() as c:
        return {
            Path(path)
            for path in c.exec_driver_sql("SELECT ruta FROM respaldos").scalars()
        }


def automatic(store, destination, cancelled=lambda: False):
    """Respaldo diario: solo si no existe ya uno del mismo día."""
    destination = checked(Path(destination))
    today = date.today().isoformat()
    if any(
        path.name.startswith(f"BiblioTicket-{today}")
        for path in registered_paths(store)
        if path.parent == destination and path.is_file()
    ):
        return None
    previous = sorted(
        (p for p in registered_paths(store) if p.parent == destination and p.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if previous:
        try:
            with zipfile.ZipFile(previous[0]) as z:
                signature = json.loads(z.read("manifest.json")).get("contenido")
            with store.mutation_lock, store.engine.connect() as c:
                if signature and signature == content_signature(
                    c.connection.driver_connection
                ):
                    return None
        except (OSError, KeyError, ValueError, zipfile.BadZipFile):
            pass  # Un respaldo previo ilegible nunca impide crear el siguiente.
    result = backup(store, destination, cancelled)
    with store.engine.connect() as c:
        schema = c.exec_driver_sql("SELECT version_num FROM alembic_version").scalar()
    register(store, result, schema)
    return result


def prune(destination, keep_daily=7, keep_weekly=4, *, registered=None):
    """Retención conservadora: nunca borra el respaldo más reciente."""
    destination = checked(Path(destination))
    archives = sorted(
        (
            p
            for p in destination.glob("BiblioTicket-*.zip")
            if registered is None or p in registered
        ),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    if len(archives) <= 1:
        return []
    keep = {archives[0]}
    days, weeks = set(), set()
    for path in archives:
        stamp = datetime.fromtimestamp(path.stat().st_mtime)
        day = stamp.date().isoformat()
        week = f"{stamp.isocalendar().year}-{stamp.isocalendar().week}"
        if day not in days and len(days) < keep_daily:
            days.add(day)
            keep.add(path)
        elif week not in weeks and len(weeks) < keep_weekly:
            weeks.add(week)
            keep.add(path)
    removed = []
    for path in archives[1:]:
        if path not in keep:
            path.unlink()
            removed.append(path)
    return removed


def _safe_member(name):
    path = PurePosixPath(name)
    windows = PureWindowsPath(name)
    if (
        windows.anchor
        or "\\" in name
        or ":" in name
        or any(
            getattr(
                os.path,
                "isreserved",
                lambda value: PureWindowsPath(value).is_reserved(),
            )(part)
            or part.endswith((".", " "))
            for part in windows.parts
        )
    ):
        raise ValueError("Ruta de respaldo no admitida.")
    if path.is_absolute() or any(part in ("..", "") for part in path.parts):
        raise ValueError("El respaldo contiene una ruta no segura.")
    if path.parts and path.parts[0] == "__MACOSX":
        raise ValueError("El respaldo contiene metadatos no admitidos.")
    return path


def restore(archive, destination):
    """Extrae y verifica un respaldo en una carpeta nueva, nunca en la activa."""
    archive = checked(Path(archive))
    destination = checked(Path(destination))
    if destination.exists() and any(destination.iterdir()):
        raise ValueError("Elija una carpeta nueva o vacía para restaurar.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    stage = destination.parent / (".restauracion-" + uuid.uuid4().hex)
    stage.mkdir()
    try:
        with zipfile.ZipFile(archive) as z:
            try:
                manifest = json.loads(z.read("manifest.json"))
                expected = manifest["sha256"]
                schema = manifest.get("schema", "")
            except (KeyError, json.JSONDecodeError) as exc:
                raise ValueError(
                    "El respaldo no contiene un manifiesto válido."
                ) from exc
            if (
                not isinstance(expected, dict)
                or z.namelist().count("manifest.json") != 1
            ):
                raise ValueError("Manifiesto de respaldo inválido.")
            names = set()
            for info in z.infolist():
                relative = _safe_member(info.filename)
                if info.is_dir():
                    continue
                if info.filename == "manifest.json":
                    continue
                if (info.external_attr >> 16) & 0o170000 == 0o120000:
                    raise ValueError("El respaldo contiene enlaces no admitidos.")
                if info.file_size > 4 * 1024**3:
                    raise ValueError("El respaldo excede el tamaño admitido.")
                target = checked(stage / relative)
                if not target.is_relative_to(stage) or target.exists():
                    raise ValueError("Ruta duplicada o externa en el respaldo.")
                target.parent.mkdir(parents=True, exist_ok=True)
                digest_value = hashlib.sha256()
                with z.open(info) as source, target.open("wb") as output:
                    while chunk := source.read(1024 * 1024):
                        digest_value.update(chunk)
                        output.write(chunk)
                if digest_value.hexdigest() != expected.get(info.filename):
                    raise ValueError("Un archivo del respaldo no coincide con su hash.")
                names.add(info.filename)
            if not set(expected).issubset(names):
                raise ValueError("Faltan archivos declarados en el manifiesto.")
        database = checked(stage / DB)
        if not database.is_file():
            raise ValueError("El respaldo no contiene la base de datos.")
        connection = sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)
        try:
            if connection.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise ValueError("La base del respaldo está dañada.")
            if connection.execute("PRAGMA foreign_key_check").fetchall():
                raise ValueError("La base del respaldo tiene referencias inválidas.")
            version = connection.execute(
                "SELECT version_num FROM alembic_version"
            ).fetchone()
            from alembic.config import Config
            from alembic.script import ScriptDirectory

            from .filesystem import resource_root

            revisions = ScriptDirectory.from_config(
                Config(str(resource_root() / "alembic.ini"))
            )
            if (
                not version
                or version[0] != schema
                or schema not in {r.revision for r in revisions.walk_revisions()}
            ):
                raise ValueError(
                    "La revisión del respaldo no coincide con su manifiesto."
                )
        finally:
            connection.close()
        if destination.exists():
            destination.rmdir()
        stage.rename(destination)
        return destination
    except (zipfile.BadZipFile, sqlite3.DatabaseError, TypeError) as exc:
        raise ValueError("El respaldo está dañado o es incompatible.") from exc
    finally:
        if stage.exists():
            shutil.rmtree(stage, ignore_errors=True)
