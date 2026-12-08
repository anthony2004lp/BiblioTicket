"""Prueba de humo de la ventana principal y sus páginas."""

from threading import Event

from PySide6.QtCore import QSettings, Qt

from biblioticket.application.store import Store
from biblioticket.ui.main_window import PAGES, Window
from biblioticket.ui.work import LatestRead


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


def test_latest_read_discards_obsolete_results(qtbot, qapp):
    reader = LatestRead(qapp)
    started, release = Event(), Event()
    seen = []
    reader.ready.connect(seen.append)

    def first():
        started.set()
        if not release.wait(5):
            raise TimeoutError("La prueba no liberó la primera lectura.")
        return "obsoleto"

    try:
        reader.request(first)
        qtbot.waitUntil(started.is_set)
        reader.request(lambda: "intermedio")
        reader.request(lambda: "actual")
        release.set()
        qtbot.waitUntil(lambda: bool(seen))
        assert seen == ["actual"]
    finally:
        release.set()
        reader.stop()
        qtbot.waitUntil(lambda: reader.worker is None)
        reader.deleteLater()


def test_window_pages_dashboard_and_filters(qtbot, tmp_path):
    store = Store(tmp_path / "almacen")
    key = make(store, "#100")
    resolved = make(
        store,
        "#101",
        estado="Resuelto",
        resolucion="Se restableció la contraseña.",
    )
    make(store, "#102", prioridad="Urgente")
    window = Window(
        store, QSettings(str(tmp_path / "prefs.ini"), QSettings.Format.IniFormat)
    )
    qtbot.addWidget(window)
    try:
        assert window.sidebar.count() == len(PAGES)
        assert window.stack.count() == len(PAGES)
        assert [
            window.sidebar.item(i).text() for i in range(window.sidebar.count())
        ] == list(PAGES)

        window.dashboard.refresh()
        qtbot.waitUntil(lambda: window.dashboard.results.isEnabled())
        assert window.dashboard.cards["total"].value.text() == "3"
        assert window.dashboard.cards["resolved"].value.text() == "1"
        assert window.dashboard.cards["urgent"].value.text() == "1"
        assert window.dashboard.states["Cancelado"].text() == "Cancelado · 0"

        page = window.tickets
        page.apply_filters({"states": ["Resuelto"]})
        assert page.filters()["states"] == ["Resuelto"]
        assert page.table.rowCount() == 1
        assert page.table.item(0, 0).text() == "#101"

        open_states = [
            "Pendiente",
            "En proceso",
            "En espera",
            "Por corregir",
            "Por consultar",
        ]
        page.apply_filters({"states": open_states})
        assert page.filters()["states"] == open_states
        assert page.table.rowCount() == 2

        page.apply_filters({"text_value": "ERP", "priorities": ["Urgente"]})
        assert page.table.rowCount() == 1
        assert page.table.item(0, 0).text() == "#102"

        page.apply_filters({})
        page.page_size = 2
        page.page = 0
        page.refresh()
        assert page.table.rowCount() == 2
        assert page.next.isEnabled()
        page.next_page()
        assert page.page == 1
        assert page.table.rowCount() == 1
        assert page.previous.isEnabled()
        page.previous_page()
        assert page.page == 0

        page.sort_by(0)
        assert page.order == "codigo" and page.descending is True
        page.sort_by(0)
        assert page.descending is False

        page.principal.setCurrentIndex(page.principal.findData(1))
        assert page.tipo.count() >= 2
        page.clear_filters()
        assert page.page == 0 and page.order == "actualizado"

        window.search_tickets()
        assert window.stack.currentIndex() == PAGES.index("Tickets")

        store.knowledge.validate(resolved)
        window.library.refresh()
        assert window.library.tabs.count() == 4
        assert window.library.tickets.listing.count() == 1
        assert window.library.tickets.listing.item(0).data(Qt.UserRole)[0] == "ticket"

        store.reminders.add(key, "2026-01-01", "Revisar acceso")
        window.reminders.refresh()
        assert window.reminders.table.rowCount() == 1
        assert window.reminders.table.item(0, 1).text() == "#100"

        window.reports.preview()
        qtbot.waitUntil(lambda: "Total activo: 3" in window.reports.summary.toPlainText())
        assert "Total activo: 3" in window.reports.summary.toPlainText()
        assert "Integridad SQLite: ok" in window.settings.diagnostics.toPlainText()
        assert "IA" in window.assistant_page.status.text()
    finally:
        window.close()
        store.close()


def test_historical_filters_and_dashboard_population(qtbot, tmp_path):
    store = Store(tmp_path / "local")
    window = None
    try:
        make(store, "#111", estado="Por consultar")
        with store.engine.begin() as c:
            c.exec_driver_sql(
                "INSERT INTO tickets(codigo,nombre,solicitud,estado,prioridad,creado_en,"
                "actualizado_en,historico,revision_pendiente) VALUES "
                "('#112','','ERP','Por confirmar','Urgente','2026-01-02','2026-01-02',1,1)"
            )
        window = Window(
            store, QSettings(str(tmp_path / "local.ini"), QSettings.Format.IniFormat)
        )
        qtbot.addWidget(window)
        page = window.tickets
        page.apply_filters(
            {"text_value": "erp", "unknown_date": True, "has_evidence": False}
        )
        assert page.filters()["has_evidence"] is False
        assert page.table.rowCount() == 1 and page.table.item(0, 0).text() == "#112"
        page.clear_filters()
        assert page.table.rowCount() == 2 and page.filters()["has_evidence"] is None
        qtbot.waitUntil(lambda: window.dashboard.results.isEnabled())
        window.dashboard.states["Por consultar"].click()
        assert page.table.rowCount() == 1 and page.table.item(0, 0).text() == "#111"
        window.dashboard.cards["rate"].clicked.emit()
        assert page.table.rowCount() == 1 and page.table.item(0, 0).text() == "#111"
        window.dashboard.cards["urgent"].clicked.emit()
        assert page.table.rowCount() == 1 and page.table.item(0, 0).text() == "#112"
        window.dashboard.period.setCurrentIndex(1)
        qtbot.waitUntil(lambda: window.dashboard.results.isEnabled())
        window.dashboard.states["Por consultar"].click()
        assert page.filters()["date_from"] and page.table.rowCount() == 0
    finally:
        if window:
            window.close()
        store.close()


def test_ticket_actions_from_table(qtbot, tmp_path, monkeypatch):
    from io import BytesIO
    from zipfile import ZipFile

    import pytest
    from openpyxl import Workbook
    from PySide6.QtWidgets import (
        QDialog,
        QFileDialog,
        QInputDialog,
        QPushButton,
        QTableWidget,
    )

    from biblioticket.ui import tickets_page
    from biblioticket.ui.tickets import Editor, EvidenceDialog
    from biblioticket.ui.tickets_page import TicketDetail

    store = Store(tmp_path / "datos")
    key = make(store, "#105", estado="Resuelto", resolucion="Solución sintética")
    make(store, "#106")
    window = Window(store, QSettings(str(tmp_path / "local.ini"), QSettings.IniFormat))
    qtbot.addWidget(window)
    window.show()
    window.sidebar.setCurrentRow(1)
    page = window.tickets
    dialogs = []

    def inspect_dialog(dialog):
        dialogs.append(type(dialog))
        if isinstance(dialog, TicketDetail):
            assert dialog.ticket["id"] == key
            evidence = next(b for b in dialog.findChildren(QPushButton) if b.text() == "Ver evidencias (1)")
            evidence.click()
        elif isinstance(dialog, EvidenceDialog):
            assert dialog.list.item(0).text() == "demo.xlsx"
            dialog.preview()
        elif dialog.windowTitle() == "demo.xlsx":
            assert dialog.findChild(QTableWidget).item(0, 0).text() == "Evidencia sintética"
        return QDialog.Rejected

    try:
        workbook = Workbook()
        workbook.active["A1"] = "Evidencia sintética"
        stream = BytesIO()
        workbook.save(stream)
        workbook.close()
        with pytest.raises(ValueError):
            store.tickets.attach(key, "falso.xlsx", b"formato incorrecto")
        store.tickets.attach(key, "demo.xlsx", stream.getvalue())
        page.no_evidence.click()
        qtbot.waitUntil(lambda: page.table.rowCount() == 1)
        assert page.table.item(0, 0).text() == "#106"
        page.no_evidence.click()
        qtbot.waitUntil(lambda: page.table.rowCount() == 2)
        monkeypatch.setattr(QDialog, "exec", inspect_dialog)
        page.primary.click()
        assert dialogs.pop() is Editor
        row = next(i for i in range(2) if page.table.item(i, 0).text() == "#105")
        cell = page.table.visualItemRect(page.table.item(row, 0)).center()
        qtbot.mouseClick(page.table.viewport(), Qt.LeftButton, pos=cell)
        qtbot.mouseDClick(page.table.viewport(), Qt.LeftButton, pos=cell)
        assert TicketDetail in dialogs
        buttons = {b.text(): b for b in page.selection_actions}
        assert all(b.isEnabled() for b in buttons.values())
        for label, kind in (("Detalle", TicketDetail), ("Editar", Editor), ("Evidencias", EvidenceDialog)):
            dialogs.clear()
            buttons[label].click()
            assert kind in dialogs
        buttons["Favorito"].click()
        assert key in store.knowledge.favorites()
        buttons["Sincronizar"].click()
        assert (store.tickets.folder("#105") / "ticket.md").is_file()
        monkeypatch.setattr(tickets_page, "ask", lambda *args: True)
        buttons["Biblioteca"].click()
        assert store.tickets.rows("tickets", id=key)[0]["conocimiento_validado"]
        answers = iter([("2027-01-01", True), ("Seguimiento", True)])
        monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: next(answers))
        buttons["Recordatorio"].click()
        assert store.tickets.rows("recordatorios", ticket_id=key)
        zip_path = tmp_path / "salida.zip"
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(zip_path), ""))
        buttons["Exportar ZIP"].click()
        with ZipFile(zip_path) as archive:
            assert any(name.endswith(".xlsx") for name in archive.namelist())
        buttons["Papelera / restaurar"].click()
        assert store.tickets.rows("tickets", id=key)[0]["eliminado_en"]
        assert not store.search.tickets(restored_only=True, trash_only=True)
        page.trash.click()
        qtbot.waitUntil(lambda: page.table.item(0, 0).text() == "#105")
        page.table.selectRow(0)
        buttons["Papelera / restaurar"].click()
        assert not store.tickets.rows("tickets", id=key)[0]["eliminado_en"]
        assert [row["id"] for row in store.search.tickets(restored_only=True)] == [key]
    finally:
        qtbot.waitUntil(lambda: window.close())
        store.close()
