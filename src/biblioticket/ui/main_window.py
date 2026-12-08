"""Ventana principal con navegación lateral y páginas integradas."""

import logging
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from biblioticket.application.store import DB
from biblioticket.infrastructure.backups import (
    automatic,
    backup,
    prune,
    register,
    registered_paths,
)

from .admin import AdminPage
from .assistant_page import AssistantPage
from .dashboard import DashboardPage
from .design import (
    ChoiceBox,
    ModernStyle,
    SidebarDelegate,
    fade_to_page,
    make_card,
    nav_icon,
)
from .imports import ImportDialog
from .library import LibraryPage
from .settings import RemindersPage, ReportsPage, SettingsPage
from .theme import stylesheet, tokens
from .tickets import show_error
from .tickets_page import TicketPage

PAGES = (
    "Inicio",
    "Tickets",
    "Importar",
    "Biblioteca",
    "Asistente IA",
    "Recordatorios",
    "Reportes",
    "Administración",
    "Configuración",
)


class BackupThread(QThread):
    result = Signal(str)
    completed = Signal(bool)

    def __init__(self, store, destination, daily=False, parent=None):
        super().__init__(parent)
        self.store = store
        self.destination = destination
        self.daily = daily

    def run(self):
        try:
            if self.daily:
                path = automatic(
                    self.store, self.destination, self.isInterruptionRequested
                )
            else:
                path = backup(
                    self.store, self.destination, self.isInterruptionRequested
                )
                if path:
                    with self.store.engine.connect() as c:
                        schema = c.exec_driver_sql(
                            "SELECT version_num FROM alembic_version"
                        ).scalar()
                    register(self.store, path, schema)
            if path:
                self.result.emit(f"Respaldo verificado: {path}")
            else:
                self.result.emit(
                    "El respaldo registrado ya cubre este periodo o los datos siguen iguales."
                )
            try:
                prune(
                    self.destination,
                    int(self.store.setting("respaldo_dias", "7")),
                    int(self.store.setting("respaldo_semanas", "4")),
                    registered=registered_paths(self.store),
                )
            except OSError:
                pass
            self.completed.emit(True)
        except InterruptedError:
            self.result.emit("Respaldo cancelado.")
            self.completed.emit(False)
        except ValueError as exc:
            self.result.emit(str(exc))
            self.completed.emit(False)
        except Exception as exc:  # noqa: BLE001 - informar al usuario
            logging.getLogger(__name__).error(
                "Respaldo fallido (%s)", type(exc).__name__
            )
            self.result.emit("Falló el respaldo. Revise espacio, ruta y permisos.")
            self.completed.emit(False)


class ImportPage(QWidget):
    def __init__(self, store, window):
        super().__init__()
        self.store = store
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        title = QLabel("Importar históricos")
        title.setObjectName("Title")
        layout.addWidget(title)
        subtitle = QLabel(
            "Escanee, previsualice y confirme. Las carpetas de origen nunca se "
            "modifican; los originales se copian y verifican por hash."
        )
        subtitle.setObjectName("Subtitle")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        action_card, action_layout = make_card("SectionCard")
        action_title = QLabel("Asistente de importación guiada")
        action_title.setObjectName("SectionTitle")
        action_layout.addWidget(action_title)
        action_hint = QLabel(
            "Inspeccione carpetas individuales o raíces completas, revise duplicados "
            "y confirme cada lote con trazabilidad."
        )
        action_hint.setObjectName("Subtitle")
        action_hint.setWordWrap(True)
        action_layout.addWidget(action_hint)
        bar = QHBoxLayout()
        button = QPushButton("Abrir asistente de importación")
        button.setObjectName("Primary")
        button.clicked.connect(self.open)
        bar.addWidget(button)
        bar.addStretch()
        action_layout.addLayout(bar)
        layout.addWidget(action_card)

        batches_card, batches_layout = make_card("SectionCard")
        batches_title = QLabel("Lotes recientes")
        batches_title.setObjectName("SectionTitle")
        batches_layout.addWidget(batches_title)
        self.batches = QListWidget()
        self.batches.setAlternatingRowColors(True)
        batches_layout.addWidget(self.batches, 1)
        layout.addWidget(batches_card, 1)
        self.refresh()

    def open(self):
        ImportDialog(self.store, self).exec()
        self.refresh()

    def refresh(self):
        self.batches.clear()
        for row in self.store.tickets.rows("lotes_importacion"):
            self.batches.addItem(f"Lote {row['id']} · {row['fecha']} · {row['estado']}")
        if not self.batches.count():
            self.batches.addItem("Aún no hay importaciones registradas.")


class Window(QMainWindow):
    def __init__(self, store, prefs):
        super().__init__()
        self.store = store
        self.prefs = prefs
        self.worker = None
        self.assistant_page = None
        self._reminders_shown = set()
        self.setWindowTitle("BiblioTicket")
        self.resize(1240, 780)
        self.setMinimumSize(680, 420)
        app = QApplication.instance()
        if app is not None and not isinstance(app.style(), ModernStyle):
            app.setStyle(ModernStyle(prefs.value("tema", "Claro")))

        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        sidebar_panel = QFrame()
        self.sidebar_panel = sidebar_panel
        sidebar_panel.setObjectName("SidebarPanel")
        sidebar_panel.setFixedWidth(224)
        sidebar_layout = QVBoxLayout(sidebar_panel)
        sidebar_layout.setContentsMargins(0, 0, 0, 12)
        sidebar_layout.setSpacing(4)

        brand_box = QWidget()
        brand_layout = QVBoxLayout(brand_box)
        brand_layout.setContentsMargins(18, 18, 18, 12)
        brand_layout.setSpacing(2)
        brand = QLabel("BiblioTicket")
        brand.setObjectName("BrandTitle")
        brand_sub = QLabel("Mesa de Ayuda local")
        brand_sub.setObjectName("BrandSubtitle")
        brand_layout.addWidget(brand)
        brand_layout.addWidget(brand_sub)
        sidebar_layout.addWidget(brand_box)

        divider = QFrame()
        divider.setObjectName("Divider")
        sidebar_layout.addWidget(divider)

        self.sidebar = QListWidget()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setAccessibleName("Navegación principal")
        self.sidebar.setIconSize(QSize(18, 18))
        self.sidebar.setSpacing(2)
        self.sidebar_delegate = SidebarDelegate(parent=self.sidebar)
        self.sidebar.setItemDelegate(self.sidebar_delegate)
        for name in PAGES:
            self.sidebar.addItem(QListWidgetItem(name))
        sidebar_layout.addWidget(self.sidebar, 1)

        shortcut_hint = QLabel("Ctrl+N nuevo · Ctrl+F buscar")
        shortcut_hint.setObjectName("Subtitle")
        shortcut_hint.setContentsMargins(16, 4, 16, 2)
        sidebar_layout.addWidget(shortcut_hint)
        root.addWidget(sidebar_panel)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)

        top_header = QFrame()
        top_header.setObjectName("TopHeader")
        header = QHBoxLayout(top_header)
        header.setContentsMargins(20, 10, 20, 10)
        header.setSpacing(10)
        self.header_route = QLabel(PAGES[0])
        self.header_route.setObjectName("SectionTitle")
        header.addWidget(self.header_route)
        self.route_selector = ChoiceBox()
        self.route_selector.setAccessibleName("Ir a la sección")
        self.route_selector.setSizeAdjustPolicy(ChoiceBox.AdjustToContents)
        self.route_selector.addItems(PAGES)
        self.route_selector.currentIndexChanged.connect(self.sidebar.setCurrentRow)
        header.addWidget(self.route_selector)
        header.addStretch()

        self.global_search = QLineEdit()
        self.global_search.setPlaceholderText("Buscar y abrir Tickets (Ctrl+F)")
        self.global_search.setClearButtonEnabled(True)
        self.global_search.setMinimumWidth(100)
        self.global_search.setMaximumWidth(360)
        self.global_search.returnPressed.connect(self.search_tickets)
        header.addWidget(self.global_search, 1)

        quick_new = QPushButton("+ Nuevo ticket")
        quick_new.setObjectName("Primary")
        quick_new.setToolTip("Crear un nuevo ticket (Ctrl+N)")
        quick_new.clicked.connect(self.new_ticket)
        header.addWidget(quick_new)

        self.theme_selector = ChoiceBox()
        self.theme_selector.addItems(["Claro", "Oscuro"])
        self.theme_selector.setCurrentText(prefs.value("tema", "Claro"))
        self.theme_selector.currentTextChanged.connect(self.set_theme)
        header.addWidget(QLabel("Tema"))
        header.addWidget(self.theme_selector)
        content_layout.addWidget(top_header)

        stack_wrap = QWidget()
        stack_layout = QVBoxLayout(stack_wrap)
        stack_layout.setContentsMargins(20, 16, 20, 12)
        self.stack = QStackedWidget()
        stack_layout.addWidget(self.stack, 1)
        content_layout.addWidget(stack_wrap, 1)
        root.addWidget(content, 1)

        self.dashboard = DashboardPage(store, self)
        self.tickets = TicketPage(store, self)
        self.imports = ImportPage(store, self)
        self.library = LibraryPage(store, self)
        self.assistant_page = AssistantPage(store, self)
        self.reminders = RemindersPage(store, self)
        self.reports = ReportsPage(store, self)
        self.admin = AdminPage(store, self)
        self.settings = SettingsPage(store, self)
        self.pages = (
            self.dashboard,
            self.tickets,
            self.imports,
            self.library,
            self.assistant_page,
            self.reminders,
            self.reports,
            self.admin,
            self.settings,
        )
        for page in self.pages:
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.NoFrame)
            scroll.setWidget(page)
            self.stack.addWidget(scroll)
        self.sidebar.currentRowChanged.connect(self._switch_page)
        self.sidebar.currentRowChanged.connect(self.page_changed)
        self.dashboard.open_tickets.connect(self.show_tickets)
        self.sidebar.setCurrentRow(0)

        self.status_path = QLabel(str(store.root / DB))
        self.status_path.setMinimumWidth(0)
        self.status_path.setToolTip(self.status_path.text())
        self.status_path.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.statusBar().addWidget(self.status_path, 1)
        self.status_ai = QLabel("IA: sin comprobar")
        self.statusBar().addPermanentWidget(self.status_ai)
        self.status_pending = QLabel()
        self.statusBar().addPermanentWidget(self.status_pending)
        self.update_status()

        QShortcut(QKeySequence.New, self, activated=self.new_ticket)
        QShortcut(QKeySequence.Find, self, activated=self.global_search.setFocus)
        QShortcut(
            QKeySequence("Ctrl+Shift+I"),
            self,
            activated=lambda: self.sidebar.setCurrentRow(2),
        )
        self.set_theme(self.theme_selector.currentText())
        self.startup_timers = []
        for delay, action in (
            (900, self.start_automatic_backup),
            (400, self.show_overdue),
        ):
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(action)
            timer.start(delay)
            self.startup_timers.append(timer)
        self.daily_timer = QTimer(self)
        self.daily_timer.setInterval(60000)
        self.daily_timer.timeout.connect(self.show_overdue)
        self.daily_timer.timeout.connect(self.check_daily)
        self.daily_timer.start()
        self.backup_day = None

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "route_selector"):
            compact = event.size().width() < 1140
            self.sidebar_panel.setVisible(not compact)
            self.header_route.setVisible(not compact)
            self.route_selector.setVisible(compact)

    def _switch_page(self, index):
        fade_to_page(self.stack, index)

    def _refresh_sidebar_icons(self, theme_name):
        t = tokens(theme_name)
        current = self.sidebar.currentRow()
        self.sidebar_delegate.set_accent(t["accent"])
        for index, name in enumerate(PAGES):
            item = self.sidebar.item(index)
            if item:
                color = t["badge_accent_fg"] if index == current else t["muted"]
                item.setIcon(nav_icon(name, color))

    def check_daily(self):
        from datetime import date

        if self.backup_day != date.today():
            self.start_automatic_backup()

    def page_changed(self, index):
        if 0 <= index < len(PAGES) and hasattr(self, "header_route"):
            self.header_route.setText(PAGES[index])
            self.route_selector.setCurrentIndex(index)
            self._refresh_sidebar_icons(self.theme_selector.currentText())
        page = self.pages[index] if 0 <= index < len(self.pages) else None
        if page is None:
            return
        refresh = getattr(page, "refresh", None)
        if callable(refresh):
            try:
                refresh()
            except Exception as exc:  # noqa: BLE001 - la página informa el fallo
                show_error(self, exc)
        if hasattr(self, "status_pending"):
            self.update_status()

    def set_theme(self, name):
        app = QApplication.instance()
        if app is not None:
            current_style = app.style()
            if isinstance(current_style, ModernStyle):
                current_style.set_theme(name)
            else:
                app.setStyle(ModernStyle(name))
        self.setStyleSheet(stylesheet(name))
        self._refresh_sidebar_icons(name)
        for selector in (
            self.theme_selector,
            getattr(getattr(self, "settings", None), "theme", None),
        ):
            if selector and selector.currentText() != name:
                selector.blockSignals(True)
                selector.setCurrentText(name)
                selector.blockSignals(False)
        for page_name in ("tickets", "reminders"):
            page = getattr(self, page_name, None)
            if (
                page is not None
                and hasattr(self, "stack")
                and self.stack.currentWidget()
                and self.stack.currentWidget().widget() is page
            ):
                page.refresh()
        self.prefs.setValue("tema", name)
        self.prefs.sync()

    def notify(self, message):
        self.statusBar().showMessage(message, 8000)

    def update_status(self):
        try:
            pending = len(self.store.tickets.pending())
            self.status_pending.setText(f"Pendientes: {pending}")
        except Exception:  # noqa: BLE001 - estado informativo
            self.status_pending.setText("Pendientes: —")
            self.status_ai.setText("IA: —")

    def show_tickets(self, filters):
        self.tickets.apply_filters(filters, refresh=self.sidebar.currentRow() == 1)
        self.sidebar.setCurrentRow(1)

    def show_admin(self, tab=None):
        self.sidebar.setCurrentRow(PAGES.index("Administración"))
        if tab:
            self.admin.show_tab(tab)

    def show_ticket_report(self, filters):
        index = PAGES.index("Reportes")
        self.reports.use_ticket_filters(filters)
        if self.sidebar.currentRow() == index:
            self.reports.preview()
        else:
            self.sidebar.setCurrentRow(index)

    def search_tickets(self):
        text = self.global_search.text().strip()
        if self.sidebar.currentRow() == 1:
            self.tickets.search_text(text)
        else:
            self.show_tickets({"text_value": text})
        self.global_search.clear()
        self.tickets.search.setFocus()

    def new_ticket(self):
        self.sidebar.setCurrentRow(1)
        self.tickets.action(self.tickets.new)

    def show_overdue(self):
        overdue = [
            row
            for row in self.store.reminders.overdue()
            if row["id"] not in self._reminders_shown
        ]
        self._reminders_shown.update(row["id"] for row in overdue)
        if overdue:
            lines = [
                f"{row['fecha_objetivo']} · {row['codigo']} · {row['nota'] or 'Sin nota'}"
                for row in overdue[:6]
            ]
            QMessageBox.information(
                self,
                "Recordatorios vencidos",
                "\n".join(lines) + "\n\nPuede gestionarlos en Recordatorios.",
            )

    def start_automatic_backup(self):
        destination = self.prefs.value("backup", "")
        if (
            destination
            and self.store.setting("respaldo_diario", "1") == "1"
            and Path(destination).is_dir()
            and not (self.worker and self.worker.isRunning())
        ):
            self.start_backup(destination, daily=True)

    def start_backup(self, destination, daily=False):
        if self.worker and self.worker.isRunning():
            self.worker.requestInterruption()
            return
        self.worker = BackupThread(self.store, destination, daily, self)
        self.worker.result.connect(self.notify)
        self.worker.result.connect(self.backup_result)
        self.worker.result.connect(self.update_status)
        self.worker.completed.connect(lambda _: self.settings.refresh_diagnostics())
        self.worker.start()
        self.notify("Verificando y copiando el almacén…")

    def backup_result(self, message):
        from datetime import date

        if message.startswith("Respaldo verificado"):
            self.backup_day = date.today()

    def closeEvent(self, event):
        for timer in (*self.startup_timers, self.daily_timer, self.tickets.timer):
            timer.stop()
        readers = (self.dashboard.reader, self.reports.reader)
        for reader in readers:
            reader.stop()
        workers = (self.worker, self.assistant_page.worker, *(reader.worker for reader in readers))
        running = [worker for worker in workers if worker and worker.isRunning()]
        if running:
            event.ignore()
            self.centralWidget().setEnabled(False)
            for worker in running:
                worker.requestInterruption()
            self.notify("Cerrando al terminar la operación en curso…")
            QTimer.singleShot(300, self.close)
            return
        event.accept()
