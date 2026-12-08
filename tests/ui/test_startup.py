import sqlite3
from pathlib import Path
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QLabel

from biblioticket import bootstrap
from biblioticket.application.store import DB, Store
from biblioticket.ui.window import Window


def test_launch_twice(qapp, tmp_path, monkeypatch):
    root = tmp_path / "local"
    settings_path = str(tmp_path / "prefs.ini")
    prefs = QSettings(settings_path, QSettings.Format.IniFormat)
    selector = Mock(return_value=str(root))
    welcome = Mock()
    monkeypatch.setattr(bootstrap.QFileDialog, "getExistingDirectory", selector)
    monkeypatch.setattr(bootstrap.QMessageBox, "information", welcome)
    opened = []

    def close_window():
        windows = [
            widget
            for widget in qapp.topLevelWidgets()
            if isinstance(widget, Window) and widget.isVisible()
        ]
        if not windows:
            QTimer.singleShot(50, close_window)
            return
        window = windows[0]
        if window.dashboard.reader.worker is not None:
            QTimer.singleShot(20, close_window)
            return
        opened.append([label.text() for label in window.findChildren(QLabel)])
        window.close()
        qapp.quit()

    for _ in range(2):
        QTimer.singleShot(50, close_window)
        assert (
            bootstrap.run(qapp, QSettings(settings_path, QSettings.Format.IniFormat))
            == 0
        )
    assert selector.call_count == welcome.call_count == 1
    assert len(opened) == 2 and all(str(root / DB) in labels for labels in opened)
    prefs.sync()
    assert Path(prefs.value("almacen")) == root
    assert (root / DB).is_file()
    conn = sqlite3.connect(root / DB)
    try:
        assert conn.execute("pragma integrity_check").fetchall() == [("ok",)]
        tables = {
            row[0]
            for row in conn.execute("select name from sqlite_master where type='table'")
        }
        assert tables.issuperset(
            {
                "configuracion",
                "alembic_version",
                "categorias_principales",
                "categorias_tipo",
                "categorias_subtipo",
                "solicitantes",
                "tickets",
                "historial_tickets",
                "evidencias",
                "operaciones_archivos",
                "etiquetas",
                "ticket_etiquetas",
                "items_importacion",
                "lotes_importacion",
                "originales_importacion",
                "procedimientos",
                "plantillas",
                "favoritos",
                "recordatorios",
                "documentos_conocimiento",
                "embeddings",
                "respaldos",
            }
        )
        assert "tickets_fts" in tables and "conocimiento_fts" in tables
    finally:
        conn.close()


@pytest.mark.parametrize(
    "state", ["cancel", "missing", "empty", "corrupt", "foreign", "denied"]
)
def test_recovery(qapp, tmp_path, monkeypatch, state):
    root = tmp_path / "local"
    prefs = QSettings(str(tmp_path / "prefs.ini"), QSettings.Format.IniFormat)
    db = root / DB
    if state != "cancel":
        prefs.setValue("almacen", str(root))
    if state in ("corrupt", "foreign", "denied"):
        db.parent.mkdir(parents=True)
        if state == "foreign":
            conn = sqlite3.connect(db)
            conn.execute("create table personal(id integer)")
            conn.close()
        else:
            db.write_bytes(b"synthetic damaged database")
    if state == "empty":
        root.mkdir()
    if state == "denied":
        monkeypatch.setattr(Store, "initialize", Mock(side_effect=PermissionError()))
    original = db.read_bytes() if db.exists() else None
    warning = Mock()
    monkeypatch.setattr(bootstrap.QMessageBox, "warning", warning)
    monkeypatch.setattr(bootstrap.QMessageBox, "information", Mock())
    monkeypatch.setattr(
        bootstrap.QFileDialog, "getExistingDirectory", Mock(return_value="")
    )
    assert bootstrap.run(qapp, prefs) == 0
    assert warning.call_count == int(state != "cancel")
    assert (db.read_bytes() if db.exists() else None) == original
    if state == "missing":
        assert not root.exists()
