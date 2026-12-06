"""Prueba de humo de la ventana principal y sus páginas."""

from PySide6.QtCore import QSettings, Qt

from biblioticket.application.store import Store
from biblioticket.ui.main_window import PAGES, Window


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
        assert window.dashboard.cards["total"].value.text() == "3"
        assert window.dashboard.cards["resolved"].value.text() == "1"
        assert window.dashboard.cards["urgent"].value.text() == "1"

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
        for key, expected in (
            ("urgent", "#112"),
            ("Por consultar", "#111"),
            ("rate", "#111"),
        ):
            window.dashboard.cards[key].clicked.emit()
            assert (
                page.table.rowCount() == 1 and page.table.item(0, 0).text() == expected
            )
        window.dashboard.period.setCurrentIndex(1)
        window.dashboard.cards["urgent"].clicked.emit()
        assert page.filters()["date_from"] and page.table.rowCount() == 0
    finally:
        if window:
            window.close()
        store.close()
