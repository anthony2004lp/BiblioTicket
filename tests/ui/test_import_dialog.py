from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QFileDialog

from biblioticket.application.imports import Imports
from biblioticket.application.store import Store
from biblioticket.infrastructure.historical import Preview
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
        monkeypatch.setattr(
            dlg, "resolution", lambda rows: (imports.RESOLUTIONS[2], (), set())
        )
        batches = []
        monkeypatch.setattr(dlg, "report", lambda *args: batches.append(args[0]))
        dlg.commit()
        assert len(batches) == 1
        item = store.tickets.rows("items_importacion", lote_id=batches[0])[0]
        assert item["resultado"] == "Alta"
        t = store.tickets.rows("tickets")[0]
        assert t["codigo"] == "#0088" and t["revision_pendiente"]
    finally:
        store.close()


def test_confirmation_requires_resolution_and_blocks_incomplete_cases(qtbot, tmp_path):
    store = Store(tmp_path / "dest")
    try:
        service = Imports(store)
        complete = Preview(
            Path("a"),
            fields={
                "codigo": "#0001",
                "nombre": "Caso completo",
                "solicitud": "Solicitud",
                "resolucion": "Resolución",
                "subtipo": 1,
                "fecha_registro": "2026-01-01",
                "estado": "Resuelto",
            },
        )
        without = Preview(
            Path("b"),
            fields={
                "codigo": "#0002",
                "nombre": "Sin resolución",
                "solicitud": "Solicitud",
                "resolucion": "",
                "subtipo": 1,
                "estado": "Resuelto",
            },
        )
        dialog = imports.ImportConfirmation(service, [complete, without])
        qtbot.addWidget(dialog)
        assert not dialog.confirm.isEnabled()
        assert not dialog.authorize.isEnabled()
        dialog.resolution.setCurrentIndex(2)
        assert not dialog.confirm.isEnabled()
        assert not dialog.list.item(1).flags() & Qt.ItemIsUserCheckable
        dialog.list.item(0).setCheckState(Qt.Checked)
        assert dialog.chosen() == (0,)
        assert dialog.confirm.isEnabled()
        assert dialog.authorize.isEnabled() and not dialog.authorize.isChecked()
        assert "Resolución" in dialog.content.toPlainText()
        dialog.authorize.setChecked(True)
        dialog.resolution.setCurrentIndex(1)
        assert not dialog.authorize.isChecked()
    finally:
        store.close()


@pytest.mark.parametrize("authorize", [False, True])
def test_resolved_import_requires_separate_library_approval(
    qtbot, tmp_path, monkeypatch, authorize
):
    store = Store(tmp_path / "dest")
    try:
        source = tmp_path / "#1234"
        source.mkdir()
        (source / "datos.txt").write_text(
            "Nombre sintético\nSOLICITUD: Acceso de prueba\nRESOLUCIÓN: Solución de prueba\n"
            "FECHA DE REGISTRO: 2026-01-01\nCATEGORIA PRINCIPAL: Mesa de Ayuda\n"
            "CATEGORIA TIPO: ERP EXACTUS\nCATEGORIA SUBTIPO: Acceso",
            encoding="utf8",
        )
        dialog = imports.ImportDialog(store)
        qtbot.addWidget(dialog)
        monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_: str(source))
        dialog.pick(False)

        def approve(confirmation):
            confirmation.resolution.setCurrentIndex(1)
            assert confirmation.authorize.isEnabled()
            confirmation.authorize.setChecked(authorize)
            return QDialog.Accepted

        monkeypatch.setattr(imports.ImportConfirmation, "exec", approve)
        results = []
        monkeypatch.setattr(dialog, "report", lambda *args: results.append(args[1]))
        dialog.commit()
        ticket = store.tickets.rows("tickets")[0]
        assert ticket["estado"] == "Resuelto"
        assert bool(ticket["conocimiento_validado"]) == authorize
        assert results[0]["added"] == (["#1234"] if authorize else [])
        assert bool(store.knowledge.sources("solución")) == authorize
        duplicate = imports.ImportConfirmation(dialog.service, dialog.rows)
        qtbot.addWidget(duplicate)
        duplicate.resolution.setCurrentIndex(1)
        assert "Se omitirá por código existente" in duplicate.list.item(0).text()
        assert not duplicate.authorize.isEnabled()
    finally:
        store.close()
