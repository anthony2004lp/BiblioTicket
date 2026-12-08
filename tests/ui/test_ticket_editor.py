from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QDialog, QPushButton

from biblioticket.application.store import Store
from biblioticket.ui import tickets
from biblioticket.ui.tickets import Editor, EvidenceDialog, TicketDesk
from biblioticket.ui.window import Window


def test_applicant_picker_is_compact_and_fills_fields(qtbot, tmp_path):
    store = Store(tmp_path / "datos")
    first = {
        "nombre": "Ana Ruiz", "empresa": "Soporte", "user": "aruiz", "email": "ana@example.test",
    }
    second = {
        "nombre": "Ana Ruiz", "empresa": "Operaciones",
        "user": "ana.ops", "email": "ana.ops@example.test",
    }
    others = [
        {"nombre": f"Persona sintética {number:02}", "empresa": "Oficina de pruebas " * 8,
         "user": "", "email": ""}
        for number in range(20)
    ]
    try:
        with store.engine.begin() as connection:
            connection.execute(store.tickets.people.insert(), [first, second, *others])
        editor = Editor(store.tickets, None, None)
        qtbot.addWidget(editor)
        editor.resize(820, 520)
        editor.show()
        picker = editor.person

        qtbot.mouseClick(picker.browse, Qt.LeftButton)
        qtbot.waitUntil(picker.popup.isVisible)
        assert picker.popup.width() <= picker.MAX_WIDTH
        assert picker.popup.width() < editor.width()
        assert picker.popup.verticalScrollBar().maximum() > 0
        assert picker.popup.height() <= picker.popup.sizeHintForRow(0) * picker.MAX_ROWS + 10
        picker.clear_search()

        qtbot.keyClicks(picker.search, "ANA.OPS")
        qtbot.waitUntil(picker.popup.isVisible)
        qtbot.keyClick(picker.search, Qt.Key_Return)
        assert picker.selected_data() is not None
        assert all(editor.fields[field].text() == value for field, value in second.items())
        assert editor.isVisible()

        picker.search.selectAll()
        qtbot.keyClicks(picker.search, "Ana Ruiz")
        qtbot.waitUntil(lambda: picker.popup.isVisible() and picker.popup.model().rowCount() == 2)
        row = picker.popup.model().index(0, 0)
        qtbot.mouseClick(picker.popup.viewport(), Qt.LeftButton, pos=picker.popup.visualRect(row).center())
        assert all(editor.fields[field].text() == value for field, value in first.items())

        picker.search.selectAll()
        qtbot.keyClicks(picker.search, "Ana Ruiz")
        qtbot.waitUntil(lambda: picker.popup.isVisible() and picker.popup.model().rowCount() == 2)
        qtbot.keyClick(picker.popup, Qt.Key_Down)
        qtbot.keyClick(picker.popup, Qt.Key_Down)
        qtbot.keyClick(picker.popup, Qt.Key_Return)
        assert all(editor.fields[field].text() == value for field, value in second.items())

        picker.search.selectAll()
        qtbot.keyClicks(picker.search, "ana@example.test")
        qtbot.waitUntil(picker.popup.isVisible)
        qtbot.keyClick(picker.search, Qt.Key_Enter)
        assert all(editor.fields[field].text() == value for field, value in first.items())

        picker.search.selectAll()
        qtbot.keyClicks(picker.search, "Sin coincidencias")
        qtbot.keyClick(picker.search, Qt.Key_Return)
        assert editor.isVisible()
        assert all(editor.fields[field].text() == value for field, value in first.items())
        assert not picker.popup.isVisible()
        picker.clear_search()
        assert picker.search.text() == first["nombre"]
        editor.accept()
    finally:
        store.close()


def test_use_template_previews_and_protects_existing_text(qtbot, tmp_path, monkeypatch):
    store = Store(tmp_path / "datos")
    try:
        store.knowledge.save_template({
            "titulo": "Acceso", "categoria": "Soporte", "contenido": "Solución sintética",
        })
        store.knowledge.save_template({
            "titulo": "Archivada", "contenido": "Contenido antiguo", "activo": 0,
        })
        editor = Editor(store.tickets, None, None)
        qtbot.addWidget(editor)
        editor.fields["solicitud"].setPlainText("Solicitud original")
        editor.fields["resolucion"].setPlainText("Texto escrito")

        def select_template(dialog):
            assert dialog.templates.count() == 1
            assert dialog.preview.toPlainText() == "Solución sintética"
            dialog.target.setCurrentIndex(dialog.target.findData("resolucion"))
            return QDialog.Accepted

        monkeypatch.setattr(tickets.TicketTemplateDialog, "exec", select_template)
        confirmations = iter((False, True))
        monkeypatch.setattr(tickets, "ask", lambda *_: next(confirmations))
        use = next(b for b in editor.findChildren(QPushButton) if b.text() == "Usar plantilla…")
        use.click()
        assert editor.fields["resolucion"].toPlainText() == "Texto escrito"
        use.click()
        assert editor.fields["resolucion"].toPlainText() == "Solución sintética"
        assert editor.fields["solicitud"].toPlainText() == "Solicitud original"
        assert editor.fields["estado"].currentText() == "Pendiente"
        assert not store.tickets.rows("tickets")
        editor.fields["resolucion"].undo()
        assert editor.fields["resolucion"].toPlainText() == "Texto escrito"
        editor.accept()
    finally:
        store.close()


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
        assert editor.person.search.placeholderText() == "Buscar por nombre, usuario o correo"
        assert editor.person.selected_data() is None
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
        assert reopened.person.selected_data() == person_id
        assert reopened.person.search.text() == "Persona ficticia"
        reopened.person.search.setText("persona")
        assert reopened.person.selected_data() is None
        reopened.person.clear_search()
        assert reopened.person.selected_data() == person_id
        reopened.fields["nombre"].setText("")
        reopened.person.select(person_id)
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
