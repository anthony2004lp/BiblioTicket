"""Gestión, biblioteca, IA, reportes, recordatorios y restauración."""

import sqlite3
import zipfile
from pathlib import Path

import pytest

from biblioticket.application.reports import export, safe
from biblioticket.application.store import DB, Store
from biblioticket.infrastructure.ai.ollama import AIUnavailable
from biblioticket.infrastructure.backups import backup, prune, restore


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "almacen")
    yield s
    s.close()


def make(store, code="#100", **changes):
    data = {
        "codigo": code,
        "nombre": "Persona Sintética",
        "empresa": "DEMO",
        "user": "psintetica",
        "email": "persona@example.test",
        "asunto": "Acceso al ERP",
        "principal": 1,
        "tipo": 1,
        "subtipo": 1,
        "solicitud": "No puedo entrar al ERP con mi usuario",
        "diagnostico": "Bloqueo de cuenta",
        "resolucion": "",
        "observaciones": "",
        "palabras_clave": "erp, acceso",
        "estado": "Pendiente",
        "prioridad": "Media",
        "fecha_registro": "2026-01-10",
    }
    data.update(changes)
    return store.tickets.save(
        data,
        confirmed=data["estado"] == "Resuelto",
        reason="Motivo sintético" if data["estado"] == "Cancelado" else "",
    )


def resolved(store, code="#200", **changes):
    values = {
        "estado": "Resuelto",
        "resolucion": "Se desbloqueó la cuenta y se restableció la contraseña.",
    }
    values.update(changes)
    return make(store, code, **values)


def test_search_fts_filters_and_stats(store):
    pending = make(store, "#300", asunto="Impresora sin tóner")
    resolved(store, "#301")
    make(
        store,
        "#302",
        asunto="Solicitud de vacaciones",
        estado="Cancelado",
        prioridad="Urgente",
    )
    make(
        store,
        "#303",
        asunto="Proyecto de migración",
        estado="En proceso",
        prioridad="Urgente",
        fecha_registro=None,
    )
    assert [r["codigo"] for r in store.search.tickets("toner")] == ["#300"]
    assert [r["codigo"] for r in store.search.tickets("tóner")] == ["#300"]
    assert [r["codigo"] for r in store.search.tickets("#301")] == ["#301"]
    assert {r["codigo"] for r in store.search.tickets("erp")} == {
        "#300",
        "#301",
        "#302",
        "#303",
    }
    assert [r["codigo"] for r in store.search.tickets(states=("Resuelto",))] == ["#301"]
    assert {r["codigo"] for r in store.search.tickets(priorities=("Urgente",))} == {
        "#302",
        "#303",
    }
    assert {
        r["codigo"]
        for r in store.search.tickets(date_from="2026-01-01", date_to="2026-01-31")
    } == {"#300", "#301", "#302"}
    assert store.search.tickets(tag="erp") and not store.search.tickets(tag="otro")
    store.tickets.trash(pending, True)
    assert "#300" not in {r["codigo"] for r in store.search.tickets("toner")}
    assert "#300" in {
        r["codigo"] for r in store.search.tickets("toner", include_trash=True)
    }
    stats = store.search.stats()
    assert stats["total"] == 3
    assert stats["counts"]["Resuelto"] == 1
    assert stats["counts"]["Cancelado"] == 1
    assert stats["urgent"] == 1
    assert stats["undated"] == 0
    assert 0 <= stats["resolution_rate"] <= 1
    assert stats["principals"]["Mesa de Ayuda"] == 3
    for filters in (
        {},
        {"text_value": "ERP", "priorities": ["Urgente"], "tag": "erp"},
        {"date_from": "2026-01-01", "date_to": "2026-01-31", "pending_review": False},
        {"include_trash": True},
        {"trash_only": True},
        {"principal": -1},
    ):
        rows = store.search.tickets(limit=-1, **filters)
        assert store.search.stats(**filters) == store.search.summarize(rows)
    assert store.search.similar(store.search.tickets("erp")[0]) is not None
    assert store.search.diagnostics()["fts"] == 4


def test_knowledge_validation_invalidation_and_sources(store):
    key = resolved(store, "#400")
    store.knowledge.validate(key)
    sources = store.knowledge.sources("desbloqueó")
    assert [s["codigo"] for s in sources] == ["#400"]
    assert store.knowledge.library()["tickets"][0]["codigo"] == "#400"
    ticket = store.tickets.rows("tickets", id=key)[0]
    assert ticket["conocimiento_validado"] == 1
    store.tickets.save(
        {**ticket, "resolucion": "Otra resolución distinta."},
        key,
        confirmed=True,
    )
    assert store.tickets.rows("tickets", id=key)[0]["conocimiento_validado"] == 0
    assert store.knowledge.sources("desbloqueó") == []
    assert store.knowledge.sources("Otra resolución") == []
    store.knowledge.validate(key)
    assert [s["codigo"] for s in store.knowledge.sources("Otra resolución")] == ["#400"]
    store.knowledge.revoke(key)
    assert store.knowledge.sources() == []


def test_knowledge_rejects_pending_and_incomplete(store):
    key = make(store, "#401")
    with pytest.raises(ValueError):
        store.knowledge.validate(key)
    with store.engine.begin() as c:
        key = c.exec_driver_sql(
            "INSERT INTO tickets(codigo,nombre,solicitud,estado,prioridad,"
            "creado_en,actualizado_en,historico,revision_pendiente) VALUES "
            "('#402','Demo','Solicitud incompleta','Por confirmar','Media',"
            "'2026-01-01','2026-01-01',1,1)"
        ).lastrowid
    with pytest.raises(ValueError):
        store.knowledge.validate(key)
    key = resolved(store, "#403")
    store.tickets.trash(key, True)
    with pytest.raises(ValueError):
        store.knowledge.validate(key)


class FakeClient:
    def __init__(self, fail=False):
        self.fail = fail
        self.embed_model = "fake-embed"

    def models(self):
        if self.fail:
            raise AIUnavailable("sin servicio")
        return ["fake:1"]

    def generate(self, prompt, system="", temperature=0.2, context=4096):
        if self.fail:
            raise AIUnavailable("sin servicio")
        if prompt.startswith("CONTEXTO:"):
            assert "FUENTE" in prompt
            return "Pasos sugeridos [#500]."
        return "Respuesta general."

    def embed(self, value):
        if self.fail:
            raise AIUnavailable("sin servicio")
        return [float(len(value) % 7), 1.0, 0.5]


def test_assistant_retrieval_grounding_and_fallback(store, monkeypatch):
    key = resolved(store, "#500")
    store.knowledge.validate(key)
    assistant = store.assistant
    monkeypatch.setattr(assistant, "client", lambda: FakeClient())
    result = assistant.ask("No puedo entrar al ERP")
    assert result["sources"][0]["codigo"] == "#500"
    assert "[#500]" in result["answer"]
    general = assistant.ask("¿Qué es BiblioTicket?", general_only=True)
    assert general["sources"] == [] and general["answer"]
    assert assistant.ask("tema sin antecedentes")["insufficient"] is False
    assistant.index()
    assert assistant.retrieve("desbloqueó")[0]["codigo"] == "#500"
    monkeypatch.setattr(assistant, "client", lambda: FakeClient(fail=True))
    assert assistant.status()[0] is False
    with pytest.raises(AIUnavailable, match="sin servicio"):
        assistant.semantic("consulta")
    with pytest.raises(AIUnavailable):
        assistant.ask("No puedo entrar al ERP")


def test_assistant_excludes_unvalidated_sources(store, monkeypatch):
    resolved(store, "#501")
    assistant = store.assistant
    monkeypatch.setattr(assistant, "client", lambda: FakeClient())
    assert assistant.ask("No puedo entrar al ERP")["insufficient"] is True


def test_reports_reminders_and_safe_cells(store, tmp_path):
    key = make(store, "#600", asunto='=HYPERLINK("http://x")')
    store.reminders.add(key, "2026-01-01", "Revisar")
    assert store.reminders.overdue("2026-01-02")[0]["codigo"] == "#600"
    store.reminders.done(store.reminders.rows()[0]["id"])
    assert store.reminders.rows() == []
    assert safe("=1+1") == "'=1+1" and safe("texto") == "texto"
    path = export(store, tmp_path / "reporte.xlsx")
    from openpyxl import load_workbook

    workbook = load_workbook(path)
    sheet = workbook["Tickets"]
    assert sheet["C2"].value == '\'=HYPERLINK("http://x")'
    assert workbook["Resumen"]["B1"].value == "Valor"
    assert workbook["Criterios"]["A1"].value == "Criterio"
    with pytest.raises(ValueError):
        store.reminders.add(key, "fecha", "")


def test_failed_report_export_keeps_existing_file(store, tmp_path, monkeypatch):
    from openpyxl import Workbook

    destination = export(store, tmp_path / "reporte.xlsx")
    previous = destination.read_bytes()

    def fail_after_write(self, output):
        output.write_bytes(b"archivo incompleto")
        raise OSError("Error simulado al guardar")

    monkeypatch.setattr(Workbook, "save", fail_after_write)
    with pytest.raises(OSError, match="Error simulado"):
        export(store, destination)
    assert destination.read_bytes() == previous
    assert list(tmp_path.glob(".biblioticket-*.tmp")) == []


def test_backup_restore_and_prune(store, tmp_path):
    key = resolved(store, "#700")
    store.knowledge.validate(key)
    (tmp_path / "copias").mkdir()
    archive = backup(store, tmp_path / "copias")
    target = restore(archive, tmp_path / "restaurado")
    restored = Store(target)
    try:
        assert restored.tickets.rows("tickets")[0]["codigo"] == "#700"
        assert restored.knowledge.sources("desbloqueó")
        assert restored.search.diagnostics()["integrity"] == "ok"
    finally:
        restored.close()
    with pytest.raises(ValueError):
        restore(archive, target)
    broken = tmp_path / "roto.zip"
    with zipfile.ZipFile(archive) as source, zipfile.ZipFile(broken, "w") as target_zip:
        for name in source.namelist():
            data = source.read(name)
            if name == "manifest.json":
                data = data.replace(b'"schema": "0007"', b'"schema": "9999"')
            target_zip.writestr(name, data)
    with pytest.raises(ValueError):
        restore(broken, tmp_path / "otro")
    assert not (tmp_path / "otro").exists()


def test_upgrade_from_0004_preserves_and_indexes(tmp_path):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import URL, create_engine

    root = tmp_path / "fase4"
    (root / DB).parent.mkdir(parents=True)
    engine = create_engine(URL.create("sqlite", database=str(root / DB)))
    cfg = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    with engine.begin() as c:
        cfg.attributes["connection"] = c
        command.upgrade(cfg, "0004")
        c.exec_driver_sql("INSERT INTO solicitantes(id,nombre) VALUES (1,'Demo')")
        c.exec_driver_sql(
            """INSERT INTO tickets(id,codigo,solicitante_id,nombre,solicitud,estado,
                prioridad,creado_en,actualizado_en,historico)
            VALUES (9,'#900',1,'Demo','Texto FTS','Pendiente','Media',
                '2026-01-01','2026-01-01',1)"""
        )
    engine.dispose()
    store = Store(root)
    try:
        with store.engine.connect() as c:
            assert (
                c.exec_driver_sql("SELECT version_num FROM alembic_version").scalar()
                == "0007"
            )
            assert (
                c.exec_driver_sql(
                    "SELECT rowid FROM tickets_fts WHERE tickets_fts MATCH 'Texto'"
                ).scalar()
                == 9
            )
        assert store.search.tickets("Texto")[0]["codigo"] == "#900"
    finally:
        store.close()
    assert sqlite3.connect(root / DB).execute("PRAGMA integrity_check").fetchone() == (
        "ok",
    )


def test_prune_keeps_newest(store, tmp_path):
    destination = tmp_path / "copias"
    destination.mkdir()
    paths = []
    for index in range(10):
        path = destination / f"BiblioTicket-2026-01-{index + 1:02}-demo.zip"
        path.write_bytes(b"x")
        import os

        os.utime(path, (1_700_000_000 + index * 86400,) * 2)
        paths.append(path)
    removed = prune(destination, keep_daily=2, keep_weekly=1)
    assert paths[-1].exists()
    assert removed and all(path.exists() for path in paths[-2:])


def test_procedure_sources_and_withdrawal(store, monkeypatch):
    client = FakeClient()
    monkeypatch.setattr(store.assistant, "client", lambda: client)
    values = {
        "titulo": "Bandeja",
        "contenido": "Ajustar rodillos",
        "estado_validacion": "Validado",
    }
    key = store.knowledge.save_procedure(values)
    assert store.knowledge.sources("rodillos")[0]["codigo"] == f"PROC-{key}"
    assert store.assistant.index() == 1
    assert store.assistant.ask("rodillos")[
        "insufficient"
    ]  # FakeClient cita otro ticket.
    store.knowledge.save_procedure({**values, "estado_validacion": "Borrador"}, key)
    assert not store.assistant.retrieve("rodillos")
    assert not store.assistant.vectors(client.embed_model)


def test_report_filtered_universe(store, tmp_path):
    from openpyxl import load_workbook

    make(store, "#601")
    resolved(store, "#602")
    book = load_workbook(
        export(store, tmp_path / "filtrado.xlsx", {"states": ["Resuelto"]})
    )
    try:
        summary = dict(book["Resumen"].values)
        assert (
            summary["Total activo"]
            == summary["Resuelto"]
            == book["Tickets"].max_row - 1
            == 1
        )
        assert summary["Pendiente"] == 0
    finally:
        book.close()
