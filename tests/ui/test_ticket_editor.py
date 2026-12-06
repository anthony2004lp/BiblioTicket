from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QDialog

from biblioticket.application.store import Store
from biblioticket.ui.tickets import Editor, EvidenceDialog, TicketDesk
from biblioticket.ui.window import Window


def test_editor_and_dependent_lists(qtbot, tmp_path):
    store = Store(tmp_path / "datos")
    try:
        main = Window(
            store, QSettings(str(tmp_path / "prefs.ini"), QSettings.IniFormat)
        )
        qtbot.addWidget(main)
        desk = TicketDesk(store.tickets, main)
        qtbot.addWidget(desk)
        editor = Editor(store.tickets, None, desk)
        qtbot.addWidget(editor)
        editor.fields["codigo"].setText("0042")
        editor.fields["nombre"].setText("Persona ficticia")
        editor.fields["solicitud"].setPlainText("Solicitud sintética")
        for field in ("principal", "tipo", "subtipo"):
            editor.fields[field].setCurrentIndex(1)
        editor.fields["principal"].setCurrentIndex(2)
        assert editor.fields["tipo"].currentData() is None
        assert editor.fields["subtipo"].count() == 1
        for field in ("principal", "tipo", "subtipo"):
            editor.fields[field].setCurrentIndex(1)
        editor.save()
        assert editor.result() == QDialog.Accepted
        desk.refresh()
        assert desk.selected()["codigo"] == "#0042"
        evidence = EvidenceDialog(store.tickets, desk.selected(), desk)
        qtbot.addWidget(evidence)
        assert evidence.list.count() == 0
        store.tickets.trash(desk.selected()["id"], True)
        desk.refresh()
        assert desk.list.count() == 0
        desk.trash.setChecked(True)
        assert desk.selected()["eliminado_en"]
    finally:
        store.close()
