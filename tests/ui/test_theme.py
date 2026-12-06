from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QComboBox

from biblioticket.application.store import Store
from biblioticket.ui.window import Window


def test_theme(qtbot, tmp_path):
    store = Store(tmp_path / "demo")
    path = str(tmp_path / "prefs.ini")
    try:

        def window():
            widget = Window(store, QSettings(path, QSettings.Format.IniFormat))
            qtbot.addWidget(widget)
            widget.show()
            return widget

        first = window()
        first.findChild(QComboBox).setCurrentText("Oscuro")
        first.close()
        assert window().findChild(QComboBox).currentText() == "Oscuro"
    finally:
        store.close()
