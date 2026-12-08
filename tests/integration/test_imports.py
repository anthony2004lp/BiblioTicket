import sqlite3
import zipfile
from pathlib import Path
from unittest.mock import patch

import pytest
from PIL import Image

from biblioticket.application.imports import RESOLUTIONS, Imports
from biblioticket.application.store import DB, Store
from biblioticket.infrastructure.backups import backup
from biblioticket.infrastructure.historical import parse
from biblioticket.infrastructure.ticket_files import digest


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "almacen")
    yield s
    s.close()


def source(
    tmp_path,
    code="#0042",
    text="Persona - DEMO\nUSER:\nEMAIL:\nSOLICITANTE:\nPrimera línea\nsegunda línea\nRESOLUCION: Se realizará mañana",
):
    folder = tmp_path / "fuentes" / code
    folder.mkdir(parents=True)
    (folder / "solicitud.txt").write_text(text, encoding="utf8")
    return folder


def test_batch_30(store, tmp_path):
    imp = Imports(store)
    rows = []
    for i in range(30):
        path = source(
            tmp_path,
            f"#{i:05}",
            f"Nombre ficticio {i}\nUSER:\nEMAIL:\nSOLICITANTE: Línea uno\nLínea dos\nRESOLUCIÓN: Se evaluará.",
        )
        if i < 2:
            Image.new("RGB", (1, 1)).save(path / "captura.png")
        rows.append(imp.scan(path))
    batch = imp.run(rows)
    results = store.tickets.rows("items_importacion", lote_id=batch)
    assert [r["resultado"] for r in results] == ["Alta"] * 30
    for i, row in enumerate(rows):
        t = store.tickets.rows("tickets", codigo=f"#{i:05}")[0]
        assert t["solicitud"] == "Línea uno\nLínea dos"
        assert (
            t["estado"] == "Por confirmar"
            and t["fecha_registro"] is None
            and t["revision_pendiente"]
        )
        for o in store.tickets.rows("originales_importacion", ticket_id=t["id"]):
            original = row.folder / o["nombre"]
            dest = store.tickets.folder(t["codigo"]) / "original" / o["archivo"]
            assert (
                original.read_bytes() == dest.read_bytes()
                and digest(dest.read_bytes()) == o["sha256"]
            )
            assert o["pendiente"] is None
    repeat = imp.run(rows)
    assert all(
        it["resultado"] == "Omitido"
        for it in store.tickets.rows("items_importacion", lote_id=repeat)
    )
    with zipfile.ZipFile(backup(store, tmp_path)) as z:
        conn = sqlite3.connect(z.extract(DB.as_posix(), tmp_path / "restore"))
        try:
            assert conn.execute("pragma integrity_check").fetchone() == ("ok",)
            assert not conn.execute("pragma foreign_key_check").fetchall()
            for code, filename, sha in conn.execute(
                "SELECT t.codigo,o.archivo,o.sha256 FROM originales_importacion o JOIN tickets t ON t.id=o.ticket_id"
            ):
                assert digest(z.read(f"tickets/{code}/original/{filename}")) == sha
        finally:
            conn.close()


def test_atomic_failure_and_retry(store, tmp_path):
    imp = Imports(store)
    folder = source(tmp_path)
    (folder / "falsa.jpg").write_bytes(b"no es imagen")
    bad = imp.scan(folder)
    good = imp.scan(source(tmp_path, "#7", "Otra persona\nSolicitud: otra"))
    batch = imp.run([bad, good])
    items = store.tickets.rows("items_importacion", lote_id=batch)
    assert [i["resultado"] for i in items] == ["Error", "Alta"]
    assert len(store.tickets.rows("solicitantes")) == 1
    assert len(store.tickets.rows("originales_importacion")) == 1
    assert not store.tickets.folder("#0042").exists()
    (folder / "falsa.jpg").unlink()
    row = imp.scan(folder)
    (folder / "solicitud.txt").write_bytes(b"cambio")
    batch = imp.run([row])
    assert (
        store.tickets.rows("items_importacion", lote_id=batch)[0]["resultado"]
        == "Error"
    )
    assert not store.tickets.rows("tickets", codigo="#0042")
    row = imp.scan(folder)
    with patch(
        "biblioticket.application.tickets.atomic_write", side_effect=OSError("disk")
    ):
        batch = imp.run([row])
    assert (
        store.tickets.rows("items_importacion", lote_id=batch)[0]["resultado"]
        == "Pendiente"
    )
    with pytest.raises(ValueError):
        backup(store, tmp_path)
    store.close()
    reopened = Store(store.root)
    try:
        assert not reopened.tickets.pending()
        assert (
            reopened.tickets.rows("items_importacion", lote_id=batch)[0]["resultado"]
            == "Alta"
        )
        assert (reopened.tickets.folder("#0042") / "ticket.md").is_file()
    finally:
        reopened.close()


def test_review_merge_and_undo(store, tmp_path):
    imp = Imports(store)
    folder = source(tmp_path)
    batch = imp.run([imp.scan(folder)])
    old = store.tickets.rows("tickets")[0]
    (folder / "solicitud.txt").write_text(
        "Persona\nSOLICITUD: Otra\nRESOLUCION:", encoding="utf8"
    )
    row = imp.scan(folder)
    row.update = True
    merge = imp.run([row])
    assert (
        store.tickets.rows("items_importacion", lote_id=merge)[0]["resultado"]
        == "Combinado"
    )
    t = store.tickets.rows("tickets")[0]
    assert t["solicitud"] == "Otra" and t["resolucion"] == old["resolucion"]
    imp.undo(merge)
    t = store.tickets.rows("tickets")[0]
    assert t["solicitud"] == old["solicitud"]
    store.tickets.save(
        {
            **t,
            "nombre": "Persona revisada",
            "estado": "Pendiente",
            "principal": 1,
            "tipo": 1,
            "subtipo": 1,
        },
        t["id"],
    )
    t = store.tickets.rows("tickets")[0]
    assert t["fecha_registro"] is None and t["revision_pendiente"]
    assert imp.undo_preview(batch)[0][-1] == "Conflicto"
    imp.undo(batch)
    assert not store.tickets.rows("tickets")[0]["eliminado_en"]


def test_choices_encoding_cancel_and_undo(store, tmp_path):
    imp = Imports(store)
    folder = source(tmp_path)
    (folder / "segundo.md").write_bytes(
        "Nombre\n## SOLICITUD\nPrueba café".encode("utf-16")
    )
    assert imp.scan(folder).errors
    row = imp.scan(folder, "segundo.md")
    assert not row.errors and "UTF-16" in str(row.warnings)
    assert row.fields["solicitud"] == "Prueba café"
    calls = iter((False, True))
    batch = imp.run([row, row], lambda: next(calls))
    assert store.tickets.rows("lotes_importacion", id=batch)[0]["estado"] == "Cancelado"
    imp.undo(batch)
    assert store.tickets.rows("tickets")[0]["eliminado_en"]
    fields, warnings = parse(
        "Nombre - EMPRESA\ncorreo:\nrequerimiento: café".encode("cp1252")
    )
    assert fields["empresa"] == "EMPRESA" and fields["solicitud"] == "café" and warnings
    assert imp.scan(store.root).errors


def test_upgrade_populated_0003(tmp_path):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import URL, create_engine

    root = tmp_path / "fase2"
    (root / DB).parent.mkdir(parents=True)
    engine = create_engine(URL.create("sqlite", database=str(root / DB)))
    cfg = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    with engine.begin() as c:
        cfg.attributes["connection"] = c
        command.upgrade(cfg, "0003")
        c.exec_driver_sql("INSERT INTO solicitantes(id,nombre) VALUES (8,'Ejemplo')")
        c.exec_driver_sql("""INSERT INTO tickets(id,codigo,solicitante_id,nombre,principal,tipo,subtipo,solicitud,estado,prioridad,fecha_registro,creado_en,actualizado_en)
            VALUES (17,'#0007',8,'Ejemplo',1,1,1,'Sintético','Pendiente','Media','2025-03-02','2025-03-02','2025-03-02')""")
        c.exec_driver_sql(
            "INSERT INTO historial_tickets VALUES (18,17,'Alta','demo','2025-03-02')"
        )
        c.exec_driver_sql("INSERT INTO etiquetas VALUES (7,'demo','demo')")
        c.exec_driver_sql("INSERT INTO ticket_etiquetas VALUES (17,7)")
        c.exec_driver_sql(
            "INSERT INTO evidencias(id,ticket_id,nombre_original,nombre_visible,archivo,mime,bytes,sha256,creado_en) VALUES (5,17,'demo.png','demo','demo.png','image/png',2,'sintético','2025-03-02')"
        )
        c.exec_driver_sql("INSERT INTO operaciones_archivos(ticket_id) VALUES (17)")
    engine.dispose()
    store = Store(root)
    try:
        t = store.tickets.rows("tickets", id=17)[0]
        assert t["codigo"] == "#0007" and t["historico"] == 0
        assert store.tickets.rows("historial_tickets", id=18)[0]["ticket_id"] == 17
        assert store.tickets.rows("evidencias", id=5)[0]["ticket_id"] == 17
        assert (
            store.tickets.rows("ticket_etiquetas", ticket_id=17)[0]["etiqueta_id"] == 7
        )
        assert not store.tickets.pending()
        with store.engine.connect() as c:
            assert c.exec_driver_sql("pragma integrity_check").scalar() == "ok"
            assert not c.exec_driver_sql("pragma foreign_key_check").all()
            assert (
                c.exec_driver_sql("select version_num from alembic_version").scalar()
                == "0007"
            )
    finally:
        store.close()


def test_resolution_and_completion(store, tmp_path):
    imp = Imports(store)
    folder = source(
        tmp_path,
        text="NOMBRE: Ejemplo\nSOLICITUD: Caso sintético\nRESOLUCIÓN: Resuelto\nESTADO: Resuelto\nCATEGORIA PRINCIPAL: Mesa de Ayuda\nCATEGORIA TIPO: ERP EXACTUS\nCATEGORIA SUBTIPO: Acceso",
    )
    row = imp.scan(folder)
    assert row.fields["subtipo"] == 3
    batch = imp.run([row])
    assert (
        store.tickets.rows("items_importacion", lote_id=batch)[0]["resultado"]
        == "Error"
    )
    assert not store.tickets.rows("tickets")
    row.confirmed = True
    imp.run([row])
    t = store.tickets.rows("tickets")[0]
    assert (
        t["estado"] == "Resuelto"
        and not t["fecha_resolucion"]
        and not t["revision_pendiente"]
    )
    store.tickets.save({**t, "fecha_registro": "2024-01-25"}, t["id"])
    t = store.tickets.rows("tickets")[0]
    assert not t["revision_pendiente"] and t["fecha_resolucion"] is None
    o = store.tickets.rows("originales_importacion")[0]
    (store.tickets.folder(t["codigo"]) / "original" / o["archivo"]).write_bytes(
        b"alterado"
    )
    with pytest.raises(ValueError):
        backup(store, tmp_path)
    assert not list(tmp_path.glob("*.zip"))


def test_ambiguous_content_and_permission(store, tmp_path):
    imp = Imports(store)
    first = source(tmp_path, "#012")
    second = source(tmp_path, "#013")
    bad = source(tmp_path, "#014")
    (bad / "solicitud.txt").write_bytes(b"\x00\x01")
    assert imp.scan(bad).errors
    with patch("pathlib.Path.iterdir", side_effect=PermissionError("denegado")):
        assert imp.scan(first).errors
    imp.run([imp.scan(first)])
    row = imp.scan(second)
    assert "Contenido registrado" in str(row.warnings)
    batch = imp.run([row])
    assert (
        store.tickets.rows("items_importacion", lote_id=batch)[0]["resultado"]
        == "Omitido"
    )
    row.distinct = True
    imp.run([row])
    assert len(store.tickets.rows("tickets")) == 2


RESOLVED = (
    "NOMBRE: {nombre}\n"
    "SOLICITUD: Caso sintético\n"
    "RESOLUCION: Reinicio controlado del servicio\n"
    "ESTADO: Resuelto\n"
    "FECHA DE REGISTRO: 2024-01-05\n"
    "CATEGORIA PRINCIPAL: Mesa de Ayuda\n"
    "CATEGORIA TIPO: ERP EXACTUS\n"
    "CATEGORIA SUBTIPO: Acceso"
)


def test_resolution_all_feeds_assistant_base(store, tmp_path):
    imp = Imports(store)
    rows = [
        imp.scan(source(tmp_path, "#0200", RESOLVED.format(nombre="Persona uno"))),
        imp.scan(source(tmp_path, "#0201", RESOLVED.format(nombre="Persona dos"))),
    ]
    incomplete = source(
        tmp_path,
        "#0202",
        (
            "NOMBRE: Sin resolución\n"
            "SOLICITUD: Caso pendiente\n"
            "ESTADO: Resuelto\n"
            "CATEGORIA PRINCIPAL: Mesa de Ayuda\n"
            "CATEGORIA TIPO: ERP EXACTUS\n"
            "CATEGORIA SUBTIPO: Acceso"
        ),
    )
    rows.append(imp.scan(incomplete))
    codes, excluded = imp.apply_resolution(rows, RESOLUTIONS[0])
    assert codes == {"#0200", "#0201"}
    assert excluded == [("#0202", "Sin texto de resolución")]
    assert rows[2].fields["estado"] == "Por confirmar" and not rows[2].confirmed
    batch = imp.run(rows)
    summary = imp.promote(batch, codes)
    assert summary["added"] == ["#0200", "#0201"]
    assert summary["skipped"] == []
    resolved = store.tickets.rows("tickets", codigo="#0200")[0]
    assert resolved["estado"] == "Resuelto" and resolved["conocimiento_validado"] == 1
    assert [s["codigo"] for s in store.knowledge.sources("Reinicio controlado")] == [
        "#0200",
        "#0201",
    ]
    assert not store.tickets.rows("tickets", codigo="#0202")[0]["conocimiento_validado"]


def test_resolution_some_uses_the_checklist(store, tmp_path):
    imp = Imports(store)
    rows = [
        imp.scan(source(tmp_path, f"#03{i:02}", RESOLVED.format(nombre=f"Caso {i}")))
        for i in range(3)
    ]
    codes, excluded = imp.apply_resolution(rows, RESOLUTIONS[1], {1})
    assert codes == {"#0301"} and excluded == []
    batch = imp.run(rows)
    summary = imp.promote(batch, codes)
    assert summary["added"] == ["#0301"] and summary["skipped"] == []
    states = {t["codigo"]: t["estado"] for t in store.tickets.rows("tickets")}
    assert states == {
        "#0300": "Por confirmar",
        "#0301": "Resuelto",
        "#0302": "Por confirmar",
    }
    assert [s["codigo"] for s in store.knowledge.sources("Reinicio controlado")] == [
        "#0301"
    ]


def test_resolution_none_keeps_cases_out_of_the_base(store, tmp_path):
    imp = Imports(store)
    row = imp.scan(source(tmp_path, "#0400", RESOLVED.format(nombre="Caso")))
    assert row.fields["estado"] == "Resuelto"
    codes, excluded = imp.apply_resolution([row], RESOLUTIONS[2])
    assert codes == set() and excluded == []
    assert row.fields["estado"] == "Por confirmar"
    batch = imp.run([row])
    summary = imp.promote(batch, codes)
    assert summary == {"added": [], "skipped": []}
    ticket = store.tickets.rows("tickets")[0]
    assert ticket["estado"] == "Por confirmar" and not ticket["conocimiento_validado"]
    assert store.knowledge.sources("Reinicio controlado") == []
    with pytest.raises(ValueError):
        imp.apply_resolution([row], "Todas")

