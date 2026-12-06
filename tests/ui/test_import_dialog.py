from PySide6.QtWidgets import QFileDialog

from biblioticket.application.store import Store
from biblioticket.ui import imports


def test_preview_review_confirm(qtbot, tmp_path, monkeypatch):
    store = Store(tmp_path / "dest")
    try:
        root = tmp_path / "fuentes"
        source = root / "caso sin número"
        source.mkdir(parents=True)
        (source / "datos.txt").write_text(
            "Nombre ficticio\nSOLICITANTE: Acceso", encoding="utf8"
        )
        dlg = imports.ImportDialog(store)
        qtbot.addWidget(dlg)
        monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_: str(root))
        dlg.pick(True)
        assert not store.tickets.rows("tickets") and dlg.marked() == [0]
        row = dlg.rows[0]
        editor = imports.Review(store.tickets, row, dlg)
        qtbot.addWidget(editor)
        editor.fields["codigo"].setText("0088")
        editor.save()
        monkeypatch.setattr(imports, "ask", lambda *_: True)
        batches = []
        monkeypatch.setattr(dlg, "report", batches.append)
        dlg.commit()
        assert len(batches) == 1
        item = store.tickets.rows("items_importacion", lote_id=batches[0])[0]
        assert item["resultado"] == "Alta"
        t = store.tickets.rows("tickets")[0]
        assert t["codigo"] == "#0088" and t["revision_pendiente"]
    finally:
        store.close()
