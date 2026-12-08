from PySide6.QtCore import QPoint, QSettings
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QScrollArea, QTabWidget

from biblioticket.application.store import Store
from biblioticket.ui.library import ProcedureDialog, TemplateDialog
from biblioticket.ui.main_window import PAGES, Window
from biblioticket.ui.tickets import Editor


def test_compact_navigation_and_forms(qtbot, tmp_path):
    store = Store(tmp_path / "datos")
    window = Window(store, QSettings(str(tmp_path / "prefs.ini"), QSettings.IniFormat))
    qtbot.addWidget(window)
    try:
        window.resize(820, 520)
        window.show()
        window.resize(700, 600)
        QApplication.processEvents()
        assert window.dashboard.compact
        assert window.dashboard.activity_grid.getItemPosition(1)[:2] == (1, 0)
        window.resize(1280, 740)
        QApplication.processEvents()
        assert not window.dashboard.compact
        assert window.dashboard.activity_grid.getItemPosition(1)[:2] == (0, 1)
        window.resize(820, 520)
        for index in range(len(PAGES)):
            window.route_selector.setCurrentIndex(index)
            assert window.sidebar.currentRow() == window.stack.currentIndex() == index
        window.resize(1280, 740)
        assert window.sidebar.isVisible() and window.route_selector.isHidden()
        window.sidebar.setCurrentRow(3)
        assert window.route_selector.currentText() == "Biblioteca"

        window.resize(700, 700)
        window.route_selector.setCurrentIndex(PAGES.index("Tickets"))
        QApplication.processEvents()
        page = window.tickets
        assert not page.principal.isVisible()
        assert page.priority.geometry().top() == page.state.geometry().top()
        assert [i for i in range(page.table.columnCount()) if not page.table.isColumnHidden(i)] == [0, 2, 4]
        page.more_filters.click()
        assert page.principal.isVisible()
        window.resize(1280, 740)
        QApplication.processEvents()
        assert not any(page.table.isColumnHidden(i) for i in range(page.table.columnCount()))
        window.resize(700, 700)

        editor = Editor(store.tickets, None, window)
        qtbot.addWidget(editor)
        editor.resize(600, 420)
        editor.show()
        assert not editor.findChildren(QScrollArea)
        tabs = editor.findChild(QTabWidget)
        save = editor.findChild(QDialogButtonBox).button(QDialogButtonBox.Save)
        seen = set()
        for index in range(tabs.count()):
            tabs.setCurrentIndex(index)
            QApplication.processEvents()
            for key, field in editor.fields.items():
                if field.isVisible():
                    seen.add(key)
                    assert editor.rect().contains(field.mapTo(editor, field.rect().bottomRight()))
            assert editor.rect().contains(save.mapTo(editor, save.rect().bottomRight()))
        assert seen == set(editor.fields)
        editor.hide()

        for dialog in (ProcedureDialog(parent=window), TemplateDialog(parent=window)):
            qtbot.addWidget(dialog)
            dialog.resize(600, 420)
            dialog.show()
            assert dialog.content.isVisible()
            assert dialog.rect().contains(dialog.content.mapTo(dialog, QPoint(0, 0)))
            dialog.hide()
        combo = window.library.category
        label = "Categoría sintética de soporte especializado"
        combo.addItem(label)
        combo.setFixedWidth(100)
        combo.showPopup()
        QApplication.processEvents()
        assert combo.view().viewport().width() >= combo.fontMetrics().horizontalAdvance(label)
        combo.hidePopup()
    finally:
        qtbot.waitUntil(lambda: window.close())
        store.close()
