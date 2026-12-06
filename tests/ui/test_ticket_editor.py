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
        assert editor.person.isEditable()
        assert editor.person.lineEdit().placeholderText() == "Nuevo solicitante"
        assert editor.person.currentIndex() == -1
        assert all(
            editor.person.itemText(i) != "Nuevo solicitante"
            for i in range(editor.person.count())
        )
        editor.fields["codigo"].setText("0042")
        editor.fields["nombre"].setText("Persona ficticia")
        editor.fields["solicitud"].setPlainText("Solicitud sintética")
        for field in ("principal", "tipo", "subtipo"):
            assert not editor.fields[field].isEditable()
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

        reopened = Editor(store.tickets, desk.selected(), desk)
        qtbot.addWidget(reopened)
        person_id = desk.selected()["solicitante_id"]
        person_index = reopened.person.findData(person_id)
        assert person_index >= 0
        assert reopened.person.currentText() == reopened.person.itemText(person_index)
        reopened.person.setEditText("persona")
        assert reopened.person.selected_data() is None
        reopened.person.clear_search()
        assert reopened.person.currentText() == reopened.person.itemText(person_index)
        reopened.fields["nombre"].setText("")
        reopened.person.setCurrentIndex(-1)
        reopened.person.setCurrentIndex(person_index)
        assert reopened.fields["nombre"].text() == "Persona ficticia"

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


def test_editor_evidence_batch_and_replacement(qtbot, tmp_path, monkeypatch):
    from zipfile import ZipFile

    from openpyxl import Workbook
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QFileDialog, QPushButton

    from biblioticket.ui import tickets

    document = tmp_path / "informe.docx"
    with ZipFile(document, "w") as archive:
        archive.writestr("[Content_Types].xml", '<Types><Override PartName="/word/document.xml" '
                         'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        archive.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                         '<w:body><w:p><w:r><w:t>Prueba</w:t></w:r></w:p></w:body></w:document>')
    sheet = tmp_path / "revision.xlsx"
    book = Workbook()
    book.save(sheet)
    book.close()
    image = tmp_path / "foto.jpg"
    pix = QImage(2, 2, QImage.Format_RGB32)
    pix.fill(0)
    assert pix.save(str(image))
    store = Store(tmp_path / "almacen")
    errors = []
    monkeypatch.setattr(tickets, "show_error", lambda parent, exc: errors.append(str(exc)))
    monkeypatch.setattr(tickets, "ask", lambda *args: True)
    try:
        def editor(record=None):
            widget = Editor(store.tickets, record, None)
            qtbot.addWidget(widget)
            return widget

        def click(widget, label):
            next(b for b in widget.findChildren(QPushButton) if b.text() == label).click()

        new = editor()
        new.fields["nombre"].setText("Demo")
        new.fields["codigo"].setText("123")
        new.fields["solicitud"].setPlainText("Caso sintético")
        for field in ("principal", "tipo", "subtipo"):
            new.fields[field].setCurrentIndex(1)
        invalid = tmp_path / "falso.docx"
        invalid.write_bytes(b"Texto")
        paths = [str(image), str(invalid)]
        monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *a: (paths, ""))
        click(new, "Adjuntar archivos…")
        new.save()
        assert errors and not store.tickets.rows("tickets")
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (str(document), ""))
        click(new, "Reemplazar…")
        new.save()
        assert new.result() == QDialog.Accepted
        record = store.tickets.rows("tickets")[0]
        originals = store.tickets.rows("evidencias", eliminado_en=None)
        assert [r["nombre_original"] for r in originals] == [image.name, document.name]
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (str(sheet), ""))
        for commit in (False, True):
            edit = editor(record)
            edit.files.setCurrentRow(0)
            click(edit, "Reemplazar…")
            if commit:
                edit.save()
                assert edit.result() == QDialog.Accepted
            else:
                edit.reject()
                assert len(store.tickets.rows("evidencias")) == 2
        active = store.tickets.rows("evidencias", eliminado_en=None)
        assert {r["nombre_original"] for r in active} == {document.name, sheet.name}
        for row, path in ((originals[0], image), (originals[1], document), (active[-1], sheet)):
            assert store.tickets.evidence_path("#123", row["archivo"]).read_bytes() == path.read_bytes()
        assert not store.tickets.pending()
    finally:
        store.close()
