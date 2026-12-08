import hashlib
import sqlite3
import zipfile
from datetime import date
from unittest.mock import patch

import pytest
from PySide6.QtGui import QImage
from sqlalchemy.exc import IntegrityError

from biblioticket.application.store import DB, Store
from biblioticket.infrastructure.backups import backup


@pytest.fixture
def store(tmp_path):
    obj = Store(tmp_path / "datos")
    yield obj
    obj.close()


def sample(**fields):
    return {
        "codigo": "0043",
        "nombre": "Persona ficticia",
        "solicitud": "Texto\noriginal",
        "principal": 1,
        "tipo": 1,
        "subtipo": 1,
        **fields,
    }


def test_lifecycle(store):
    s = store.tickets
    key = s.save(sample())
    t = s.rows("tickets", id=key)[0]
    assert (
        t["codigo"] == "#0043"
        and t["estado"] == "Pendiente"
        and t["prioridad"] == "Media"
    )
    path = s.folder("#0043") / "ticket.md"
    assert "## SOLICITUD\nTexto\noriginal" in path.read_text(encoding="utf8")
    s.edit_person(
        t["solicitante_id"], {"nombre": "Otro", "empresa": "", "user": "", "email": ""}
    )
    assert s.rows("tickets")[0]["nombre"] == "Persona ficticia"
    with pytest.raises(ValueError):
        s.save(sample(estado="Resuelto"), key, confirmed=True)
    s.save(sample(estado="Resuelto", resolucion="Listo"), key, confirmed=True)
    with store.engine.begin() as c:
        c.exec_driver_sql("UPDATE tickets SET conocimiento_validado=1")
    with pytest.raises(ValueError):
        s.save(sample(), key)
    s.save(sample(codigo="0044"), key, reason="Verificar otra vez")
    t = s.rows("tickets")[0]
    assert t["fecha_resolucion"] is None and not t["conocimiento_validado"]
    assert not path.exists() and (s.folder("#0044") / "ticket.md").exists()
    s.trash(key, True)
    with pytest.raises(ValueError):
        s.save(sample(codigo="#0044"))
    s.trash(key, False)
    assert [h["accion"] for h in s.rows("historial_tickets")] == [
        "Alta",
        "Edición",
        "Edición",
        "Papelera",
        "Restauración",
    ]


def test_categories(store):
    s = store.tickets
    with pytest.raises(IntegrityError):
        s.save(sample(tipo=2, subtipo=1))
    assert not s.rows("solicitantes")
    key = s.save(sample())
    s.category("principales", "Mesa de Ayuda", key=1, active=False)
    with pytest.raises(ValueError):
        s.save(sample(codigo="1"))
    assert s.rows("tickets", id=key)[0]["principal"] == 1
    with pytest.raises(IntegrityError):
        s.category("tipo", " ERP exactus ", 1)


def test_recovery_and_external_edit(store, tmp_path):
    s = store.tickets
    with (
        patch(
            "biblioticket.application.tickets.atomic_write", side_effect=OSError("disk")
        ),
        pytest.raises(ValueError, match="pendientes"),
    ):
        s.save(sample())
    assert s.rows("operaciones_archivos")
    with pytest.raises(ValueError):
        backup(store, tmp_path)
    store.close()
    reopened = Store(store.root)
    try:
        service = reopened.tickets
        assert not service.rows("operaciones_archivos")
        path = service.folder("#0043") / "ticket.md"
        path.write_text("Material externo", encoding="utf8")
        with pytest.raises(ValueError, match="pendientes"):
            service.save(sample(asunto="Nuevo asunto"), 1)
        assert path.read_text(encoding="utf8") == "Material externo"
        service.sync(1, preserve=True)
        assert (
            next(path.parent.glob("ticket-externo*")).read_text(encoding="utf8")
            == "Material externo"
        )
        assert "Nuevo asunto" in path.read_text(encoding="utf8")
    finally:
        reopened.close()


def test_evidence_and_snapshot(store, tmp_path, qapp):
    s = store.tickets
    key = s.save(sample())
    image = QImage(2, 2, QImage.Format_RGB32)
    image.fill(0)
    file = tmp_path / "demo.png"
    assert image.save(str(file))
    data = file.read_bytes()
    for name, content in (
        ("../demo.png", data),
        ("demo.jpg", data),
        ("demo.png", b"invalid"),
    ):
        with pytest.raises(ValueError):
            s.attach(key, name, content)
    s.attach(key, file.name, data)
    e = s.rows("evidencias")[0]
    s.change_evidence(key, e["id"], "Prueba")
    s.trash(key, True)
    s.trash(key, False)
    with zipfile.ZipFile(backup(store, tmp_path)) as z:
        assert z.read(f"tickets/#0043/evidencias/{e['archivo']}") == data
        db = sqlite3.connect(z.extract(DB.as_posix(), tmp_path / "snapshot"))
        try:
            assert db.execute("pragma foreign_key_check").fetchall() == []
            assert db.execute("pragma integrity_check").fetchone() == ("ok",)
            assert db.execute("select nombre_visible from evidencias").fetchone() == (
                "Prueba",
            )
        finally:
            db.close()
    s.change_evidence(key, e["id"], None)
    assert not s.rows("evidencias", eliminado_en=None)


def test_upgrade_from_0002(tmp_path):
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import URL, create_engine

    root = tmp_path / "fase1"
    (root / DB).parent.mkdir(parents=True)
    engine = create_engine(URL.create("sqlite", database=str(root / DB)))
    cfg = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    with engine.begin() as c:
        cfg.attributes["connection"] = c
        command.upgrade(cfg, "0002")
        identity = c.exec_driver_sql(
            "select valor from configuracion where clave='almacen_uuid'"
        ).scalar()
    engine.dispose()
    store = Store(root)
    try:
        with store.engine.connect() as c:
            assert (
                c.exec_driver_sql(
                    "select valor from configuracion where clave='almacen_uuid'"
                ).scalar()
                == identity
            )
            assert (
                c.exec_driver_sql("select version_num from alembic_version").scalar()
                == "0007"
            )
            assert c.exec_driver_sql("pragma foreign_key_check").all() == []
            assert c.exec_driver_sql("pragma integrity_check").scalar() == "ok"
    finally:
        store.close()


def test_upgrade_from_0005_preserves_pending_evidence(tmp_path):
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import URL, create_engine

    content = b"Evidencia pendiente"
    filename = "a" * 32 + ".png"
    root = tmp_path / "fase5"
    (root / DB).parent.mkdir(parents=True)
    engine = create_engine(URL.create("sqlite", database=str(root / DB)))
    cfg = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    with engine.begin() as c:
        cfg.attributes["connection"] = c
        command.upgrade(cfg, "0005")
        c.exec_driver_sql(
            """INSERT INTO tickets(id,codigo,nombre,solicitud,estado,prioridad,
                creado_en,actualizado_en,historico,revision_pendiente)
            VALUES (9,'#900','Demo','Texto','Pendiente','Media',
                '2026-01-01','2026-01-01',1,1)"""
        )
        c.exec_driver_sql(
            """INSERT INTO evidencias(id,ticket_id,nombre_original,nombre_visible,
                archivo,mime,bytes,sha256,creado_en)
            VALUES (1,9,'foto.png','foto.png',?,'image/png',? ,?,'2026-01-01')""",
            (filename, len(content), hashlib.sha256(content).hexdigest()),
        )
        c.exec_driver_sql(
            "INSERT INTO operaciones_archivos(ticket_id,evidencia_id,contenido) "
            "VALUES (9,1,?)",
            (content,),
        )
    engine.dispose()
    store = Store(root)
    try:
        assert not store.tickets.pending()
        assert store.tickets.evidence_path("#900", filename).read_bytes() == content
        with store.engine.connect() as c:
            assert (
                c.exec_driver_sql("select version_num from alembic_version").scalar()
                == "0007"
            )
            assert (
                c.exec_driver_sql("select count(*) from evidencias_pendientes").scalar()
                == 0
            )
    finally:
        store.close()


def test_backup_excludes_concurrent_write(store, tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    started, release = Event(), Event()

    def wait_for_write_attempt():
        started.set()
        assert release.wait(5)
        return False

    with ThreadPoolExecutor(1) as pool:
        job = pool.submit(backup, store, tmp_path, wait_for_write_attempt)
        try:
            assert started.wait(5)
            with pytest.raises(ValueError, match="Respaldo"):
                store.tickets.save(sample())
        finally:
            release.set()
        assert job.result().is_file()
    assert not store.tickets.rows("tickets")


def test_tags_and_closed_state(store):
    s = store.tickets
    key = s.save(sample(palabras_clave="Red, red, Acceso"))
    assert len(s.rows("ticket_etiquetas")) == 2
    with pytest.raises(ValueError, match="motivo"):
        s.save(sample(estado="Cancelado"), key)
    s.save(sample(estado="Cancelado"), key, reason="Solicitud duplicada")
    assert not s.rows("ticket_etiquetas")


def test_pending_attachment_survives_reopen(store, tmp_path, qapp):
    s = store.tickets
    key = s.save(sample())
    img = QImage(1, 1, QImage.Format_RGB32)
    img.fill(0)
    png = tmp_path / "e.png"
    assert img.save(str(png))
    data = png.read_bytes()
    with (
        patch(
            "biblioticket.application.tickets.atomic_write", side_effect=OSError("disk")
        ),
        pytest.raises(OSError),
    ):
        s.attach(key, "e.png", data)
    store.close()
    reopened = Store(store.root)
    try:
        service = reopened.tickets
        assert not service.pending()
        entry = service.rows("evidencias")[0]
        file = service.evidence_path("#0043", entry["archivo"])
        assert file.read_bytes() == data
        service.trash(key, True)
        file.write_bytes(b"modified")
        with pytest.raises(ValueError, match="Evidencia"):
            service.trash(key, False)
        assert service.rows("tickets")[0]["eliminado_en"]
        with pytest.raises(ValueError, match="evidencia"):
            backup(reopened, tmp_path)
        assert not list(tmp_path.glob("*.zip"))
    finally:
        reopened.close()



def test_nueva_fecha_de_registro_toma_el_momento_de_guardar(store):
    key = store.tickets.save(sample(fecha_registro=""))
    fecha = store.tickets.rows("tickets", id=key)[0]["fecha_registro"]
    assert "T" in fecha and fecha[:10] == date.today().isoformat()


def test_fecha_de_registro_manual_conserva_su_precision(store):
    key = store.tickets.save(sample(fecha_registro="2026-12-07"))
    assert store.tickets.rows("tickets", id=key)[0]["fecha_registro"] == "2026-12-07"


def test_filtro_por_fecha_incluye_el_mismo_dia_con_hora(store):
    key = store.tickets.save(sample(fecha_registro="2026-12-07T14:31:00+00:00"))
    rows = store.search.tickets(date_to="2026-12-07")
    assert [row["id"] for row in rows] == [key]


def test_upgrade_from_0006_limpia_la_revision_de_un_resuelto(tmp_path):
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import URL, create_engine

    root = tmp_path / "fase7"
    (root / DB).parent.mkdir(parents=True)
    engine = create_engine(URL.create("sqlite", database=str(root / DB)))
    cfg = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    with engine.begin() as c:
        cfg.attributes["connection"] = c
        command.upgrade(cfg, "0006")
        c.exec_driver_sql(
            """INSERT INTO tickets(id,codigo,nombre,solicitud,estado,prioridad,
                principal,tipo,subtipo,resolucion,creado_en,actualizado_en,
                historico,revision_pendiente)
            VALUES (9,'#900','Demo','Texto','Resuelto','Media',1,1,1,'Listo',
                '2026-01-01','2026-01-01',1,1)"""
        )
    engine.dispose()
    store = Store(root)
    try:
        with store.engine.connect() as c:
            assert (
                c.exec_driver_sql("select version_num from alembic_version").scalar()
                == "0007"
            )
            assert (
                c.exec_driver_sql(
                    "select revision_pendiente from tickets where id=9"
                ).scalar()
                == 0
            )
    finally:
        store.close()
