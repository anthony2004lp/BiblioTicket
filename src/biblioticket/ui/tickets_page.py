"""Tabla de tickets, filtros combinables y detalle."""

import json

from PySide6.QtCore import QDate, QItemSelectionModel, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QDateEdit,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMenu,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy.exc import SQLAlchemyError

from biblioticket.application.search import OPEN_STATES
from biblioticket.application.tickets import PendingFilesError
from biblioticket.domain.dates import readable
from biblioticket.domain.ticket import STATES

from .design import (
    ChoiceBox,
    WrappingRow,
    fit_dialog,
    make_badge,
    make_card,
    priority_tone,
    status_tone,
    tone_colors,
)
from .tickets import Editor, EvidenceDialog, ask, button, show_error
from .work import perform

COLUMNS = (
    "Código",
    "Solicitante",
    "Asunto",
    "Categoría",
    "Estado",
    "Prioridad",
    "Fecha",
    "Evid.",
    "Revisión",
    "Actualizado",
)
CATEGORY_LABELS = {
    "principales": "Todas las principales",
    "tipo": "Todos los tipos",
    "subtipo": "Todos los subtipos",
}
ORDER_COLUMNS = (
    "codigo", "nombre", "asunto", "categoria", "estado", "prioridad",
    "fecha", "evidencias", "revision", "actualizado",
)
QUICK_VIEWS = (
    ("Por revisar", {"pending_review": True}),
    ("Urgentes abiertos", {"states": list(OPEN_STATES), "priorities": ["Urgente"]}),
    ("Sin evidencia", {"has_evidence": False}),
)


class TicketPage(QWidget):
    open_requested = Signal(int)

    def __init__(self, store, window):
        super().__init__()
        self.store = store
        self.main_window = window
        self.page_size = 100
        self.page = 0
        self.order = "actualizado"
        self.descending = True
        self.views_key = f"vistas_tickets/{store.setting('almacen_uuid')}"
        self.saved_views = self.load_views()
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self.refresh)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        top = QHBoxLayout()
        header_text = QVBoxLayout()
        header_text.setSpacing(2)
        title = QLabel("Tickets")
        title.setObjectName("Title")
        header_text.addWidget(title)
        subtitle = QLabel(
            "Busque por código, texto o clasificación. Los filtros se combinan."
        )
        subtitle.setObjectName("Subtitle")
        subtitle.setWordWrap(True)
        header_text.addWidget(subtitle)
        top.addLayout(header_text, 1)

        self.primary = QPushButton("+ Nuevo ticket")
        self.primary.setObjectName("Primary")
        self.primary.clicked.connect(lambda: self.action(self.new))
        top.addWidget(self.primary)
        catalogs_btn = button(top, "Catálogos", lambda: self.action(self.catalogs))
        catalogs_btn.setObjectName("Secondary")
        layout.addLayout(top)

        filter_card, filter_box = make_card("FilterCard", margins=(14, 12, 14, 12), spacing=10)
        search_row = QHBoxLayout()
        search_row.setSpacing(10)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar código, solicitante, asunto, texto…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.changed)
        self.search.returnPressed.connect(self.refresh)
        search_row.addWidget(self.search, 1)
        self.count = QLabel("Sin coincidencias")
        self.count.setObjectName("Badge")
        self.count.setProperty("tone", "accent")
        search_row.addWidget(self.count)
        clear_btn = button(search_row, "Limpiar", self.clear_filters)
        clear_btn.setToolTip("Restablecer todos los filtros")
        filter_box.addLayout(search_row)

        self.state = self.combo("Todos los estados", STATES)
        self.priority = self.combo(
            "Todas las prioridades", ("Baja", "Media", "Alta", "Urgente")
        )
        self.principal = ChoiceBox()
        self.tipo = ChoiceBox()
        self.subtipo = ChoiceBox()
        self.tag = QLineEdit()
        self.tag.setPlaceholderText("Etiqueta")
        self.tag.textChanged.connect(self.changed)
        self.no_evidence = QCheckBox("Sin evidencia")
        self.no_evidence.toggled.connect(self.changed)

        common = WrappingRow()
        common.addWidget(self.state)
        common.addWidget(self.priority)
        self.more_filters = QPushButton("Más filtros")
        self.more_filters.setCheckable(True)
        common.addWidget(self.more_filters)
        self.views_button = QPushButton("Vistas")
        self.views_menu = QMenu(self.views_button)
        self.views_button.setMenu(self.views_menu)
        self.views_menu.aboutToShow.connect(self.populate_views_menu)
        common.addWidget(self.views_button)
        filter_box.addLayout(common)
        self.active_filters = WrappingRow()
        filter_box.addLayout(self.active_filters)

        self.advanced_filters = QWidget()
        advanced = QVBoxLayout(self.advanced_filters)
        advanced.setContentsMargins(0, 0, 0, 0)
        self.more_filters.toggled.connect(self.advanced_filters.setVisible)
        self.advanced_filters.hide()
        filter_box.addWidget(self.advanced_filters)

        row = WrappingRow()
        for control in (self.tag, self.principal, self.tipo, self.subtipo):
            if isinstance(control, ChoiceBox):
                control.setSizeAdjustPolicy(ChoiceBox.AdjustToContents)
            row.addWidget(control)
        advanced.addLayout(row)

        self.favorite = QCheckBox("Favoritos")
        self.favorite.toggled.connect(self.changed)
        self.review = QCheckBox("Solo por revisar")
        self.classified = QCheckBox("Solo clasificados")
        self.valid_duration = QCheckBox("Con duración válida")
        self.trash = QCheckBox("Papelera")
        self.restore_only = QCheckBox("Solo restaurados")
        self.restore_only.toggled.connect(self.changed)
        self.by_date = QCheckBox("Rango de registro")
        self.unknown_date = QCheckBox("Fecha desconocida")
        self.unknown_date.toggled.connect(self.changed)
        self.unknown_date.toggled.connect(
            lambda on: self.by_date.setChecked(False) if on else None
        )
        self.by_date.toggled.connect(
            lambda on: self.unknown_date.setChecked(False) if on else None
        )
        for control in (self.classified, self.valid_duration):
            control.toggled.connect(self.changed)
        self.classified.toggled.connect(
            lambda on: self.review.setChecked(False) if on else None
        )
        self.review.toggled.connect(
            lambda on: self.classified.setChecked(False) if on else None
        )

        flags_row = WrappingRow()
        flags_row.setSpacing(12)
        for widget in (
            self.no_evidence,
            self.favorite,
            self.review,
            self.classified,
            self.valid_duration,
            self.trash,
            self.restore_only,
            self.unknown_date,
        ):
            flags_row.addWidget(widget)
        advanced.addLayout(flags_row)

        self.date_from = QDateEdit(QDate.currentDate().addMonths(-1))
        self.date_to = QDateEdit(QDate.currentDate())
        for edit in (self.date_from, self.date_to):
            edit.setCalendarPopup(True)
            edit.setDisplayFormat("yyyy-MM-dd")
            edit.setMinimumWidth(126)
            edit.setEnabled(False)
        self.by_date.toggled.connect(self.date_from.setEnabled)
        self.by_date.toggled.connect(self.date_to.setEnabled)
        self.by_date.toggled.connect(self.changed)
        self.date_from.dateChanged.connect(self.changed)
        self.date_to.dateChanged.connect(self.changed)

        dates = WrappingRow()
        dates.setSpacing(8)
        for widget in (
            self.by_date,
            QLabel("Desde"),
            self.date_from,
            QLabel("Hasta"),
            self.date_to,
        ):
            dates.addWidget(widget)
        advanced.addLayout(dates)
        layout.addWidget(filter_card)

        self.state.currentIndexChanged.connect(lambda _: self.changed())
        self.priority.currentIndexChanged.connect(lambda _: self.changed())
        self.principal.currentIndexChanged.connect(self.principal_changed)
        self.tipo.currentIndexChanged.connect(self.tipo_changed)
        self.subtipo.currentIndexChanged.connect(lambda _: self.changed())
        self.review.toggled.connect(lambda _: self.changed())
        self.trash.toggled.connect(lambda _: self.changed())

        table_card, table_box = make_card("SectionCard", margins=(12, 12, 12, 12), spacing=10)
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setSortingEnabled(False)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.horizontalHeader().setSectionsClickable(True)
        self.table.horizontalHeader().setSortIndicatorShown(True)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setSortIndicator(9, Qt.DescendingOrder)
        self.table.horizontalHeader().sectionClicked.connect(self.sort_by)
        self.table.doubleClicked.connect(
            lambda index: self.action(lambda: self.detail(index.data(Qt.UserRole)))
        )
        QShortcut(
            QKeySequence(Qt.Key_Return), self.table,
            context=Qt.WidgetWithChildrenShortcut,
            activated=self.open_selected,
        )
        QShortcut(
            QKeySequence(Qt.Key_Enter), self.table,
            context=Qt.WidgetWithChildrenShortcut,
            activated=self.open_selected,
        )
        self.table.itemSelectionChanged.connect(self.update_actions)

        actions_row = WrappingRow()
        actions_row.setSpacing(8)
        self.selection_actions = []
        for label, function in (
            ("Abrir", self.detail),
            ("Editar", self.edit),
            ("Evidencias", self.evidences),
        ):
            self.selection_actions.append(
                button(actions_row, label, lambda _, f=function: self.action(f))
            )
        self.more_actions = QPushButton("Más acciones")
        menu = QMenu(self.more_actions)
        self.more_actions.setMenu(menu)
        actions_row.addWidget(self.more_actions)
        button(actions_row, "Exportar vista…", self.open_report)
        for label, function in (
            ("Favorito", self.toggle_favorite),
            ("Sincronizar", self.sync),
            ("Biblioteca", self.validate),
            ("Recordatorio", self.reminder),
            ("Exportar ZIP", self.export_zip),
            ("Papelera / restaurar", self.trash_ticket),
        ):
            action = menu.addAction(label)
            action.triggered.connect(lambda _, f=function: self.action(f))
            self.selection_actions.append(action)
        table_box.addLayout(actions_row)
        table_box.addWidget(self.table, 1)

        pager = QHBoxLayout()
        self.previous = QPushButton("Anterior")
        self.previous.clicked.connect(self.previous_page)
        self.next = QPushButton("Siguiente")
        self.next.clicked.connect(self.next_page)
        self.page_label = QLabel()
        self.page_label.setObjectName("Subtitle")
        pager.addWidget(self.previous)
        pager.addWidget(self.page_label)
        pager.addWidget(self.next)
        pager.addStretch()
        table_box.addLayout(pager)
        layout.addWidget(table_card, 1)

        self.refresh()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        compact = event.size().width() < 760
        if self.table.isColumnHidden(1) != compact:
            for column in (1, 3, 5, 6, 7, 8, 9):
                self.table.setColumnHidden(column, compact)
            header = self.table.horizontalHeader()
            header.setStretchLastSection(not compact)
            header.setSectionResizeMode(
                2, QHeaderView.Stretch if compact else QHeaderView.Interactive
            )
            if not compact:
                self.size_columns()

    def open_selected(self):
        index = self.table.currentIndex()
        selection = self.table.selectionModel()
        selected = selection.selectedRows()
        if selected:
            key = index.data(Qt.UserRole) if selection.isRowSelected(index.row()) else selected[0].data(Qt.UserRole)
            self.action(lambda: self.detail(key))

    def _theme_name(self):
        selector = getattr(self.main_window, "theme_selector", None)
        return selector.currentText() if selector else "Claro"

    def load_views(self):
        try:
            views = json.loads(self.main_window.prefs.value(self.views_key, "{}", str))
        except (ValueError, TypeError):
            return {}
        if not isinstance(views, dict):
            return {}
        return {
            name: criteria for name, criteria in views.items()
            if name.strip() and isinstance(criteria, dict)
        }

    def populate_views_menu(self):
        self.views_menu.clear()
        for name, criteria in QUICK_VIEWS:
            view = dict(criteria, order="actualizado", descending=True)
            self.views_menu.addAction(name, lambda _=False, f=view: self.open_view(f))
        if self.saved_views:
            self.views_menu.addSeparator()
            for name in sorted(self.saved_views, key=str.casefold):
                self.views_menu.addAction(
                    name, lambda _=False, n=name: self.open_view(self.saved_views[n])
                )
        self.views_menu.addSeparator()
        self.views_menu.addAction("Guardar vista actual…", self.save_view)
        remove = self.views_menu.addAction("Eliminar vista guardada…", self.remove_view)
        remove.setEnabled(bool(self.saved_views))

    def persist_views(self, views):
        prefs = self.main_window.prefs
        prefs.setValue(self.views_key, json.dumps(views, ensure_ascii=False))
        prefs.sync()
        if prefs.status() != QSettings.Status.NoError:
            show_error(self, ValueError("No se pudieron guardar las vistas en las preferencias locales."))
            return
        self.saved_views = views

    def save_view(self):
        name, ok = QInputDialog.getText(self, "Guardar vista", "Nombre")
        name = name.strip()
        if not ok or not name:
            return
        if any(name.casefold() == label.casefold() for label, _ in QUICK_VIEWS):
            show_error(self, ValueError("Use un nombre distinto al de las vistas incluidas."))
            return
        previous = next(
            (label for label in self.saved_views if label.casefold() == name.casefold()),
            None,
        )
        if previous and not ask(self, "Actualizar vista", f"¿Reemplazar «{previous}» con los filtros actuales?"):
            return
        views = self.saved_views.copy()
        if previous:
            del views[previous]
        views[name] = self.view_criteria()
        self.persist_views(views)

    def remove_view(self):
        names = sorted(self.saved_views, key=str.casefold)
        if not names:
            return
        name, ok = QInputDialog.getItem(self, "Eliminar vista guardada", "Vista", names, 0, False)
        if ok and ask(self, "Eliminar vista guardada", f"¿Eliminar «{name}»?"):
            views = self.saved_views.copy()
            del views[name]
            self.persist_views(views)

    def view_criteria(self):
        return dict(self.filters(), order=self.order, descending=self.descending)

    def open_view(self, criteria):
        try:
            for field, level, parent in (
                ("principal", "principales", None),
                ("tipo", "tipo", criteria.get("principal")),
                ("subtipo", "subtipo", criteria.get("tipo")),
            ):
                key = criteria.get(field)
                if key in (None, -1):
                    continue
                categories = self.store.tickets.rows("categorias_" + level, id=key)
                if not categories or (parent is not None and categories[0].get("padre") != parent):
                    raise ValueError("La clasificación de esta vista ya no está disponible. Guarde una vista con la clasificación actual.")
            self.apply_filters(criteria)
        except (ValueError, SQLAlchemyError) as exc:
            show_error(self, exc)

    def open_report(self):
        self.main_window.show_ticket_report(self.view_criteria())

    def combo(self, label, values):
        widget = ChoiceBox()
        widget.addItem(label, None)
        if label == "Todos los estados":
            widget.addItem(
                "Abiertos (sin resolver)",
                (
                    "Pendiente",
                    "En proceso",
                    "En espera",
                    "Por corregir",
                    "Por consultar",
                ),
            )
            for title, group in (
                ("Sin cerrar", (*OPEN_STATES, "Por confirmar")),
                ("Base de resolución", (*OPEN_STATES, "Resuelto")),
            ):
                widget.addItem(title, group)
            widget.addItem("Por confirmar", "Por confirmar")
        for value in values:
            widget.addItem(value, value)
        return widget

    def fill_categories(self, widget, level, parent=None):
        current = widget.currentData()
        widget.blockSignals(True)
        widget.clear()
        widget.addItem(CATEGORY_LABELS[level], None)
        if level in ("principales", "tipo"):
            widget.addItem(
                "Sin principal" if level == "principales" else "Sin tipo", -1
            )
        for row in self.store.search.categories(level):
            if parent is None or row["padre"] == parent:
                widget.addItem(row["nombre"], row["id"])
                widget.setItemData(widget.count() - 1, row["nombre"], Qt.ToolTipRole)
        index = widget.findData(current) if current else 0
        widget.setCurrentIndex(max(0, index))
        widget.setToolTip(widget.currentText())
        widget.blockSignals(False)

    def changed(self, *_):
        self.page = 0
        self.timer.start()

    def search_text(self, query):
        self.search.setText(query)
        self.page = 0
        self.refresh()

    def render_active_filters(self):
        while self.active_filters.count():
            chip = self.active_filters.takeAt(0).widget()
            chip.hide()
            chip.deleteLater()

        controls = []
        if self.search.text().strip():
            controls.append((f"Texto: {self.search.text().strip()}", self.search.clear))
        for control in (self.state, self.priority, self.principal, self.tipo, self.subtipo):
            if control.currentData() is not None:
                controls.append((control.currentText(), lambda c=control: c.setCurrentIndex(0)))
        if self.tag.text().strip():
            controls.append((f"Etiqueta: {self.tag.text().strip()}", self.tag.clear))
        for control in (
            self.no_evidence, self.favorite, self.review, self.classified,
            self.valid_duration, self.trash, self.restore_only, self.unknown_date,
        ):
            if control.isChecked():
                controls.append((control.text(), lambda c=control: c.setChecked(False)))
        if self.by_date.isChecked():
            dates = f"{self.date_from.text()} – {self.date_to.text()}"
            controls.append((dates, lambda: self.by_date.setChecked(False)))

        def remove(reset):
            self.search.setFocus()
            reset()

        for label, reset in controls:
            text = self.fontMetrics().elidedText(label, Qt.ElideRight, 220)
            chip = button(self.active_filters, f"{text} ×", lambda _, f=reset: remove(f))
            chip.setAccessibleName(f"Quitar filtro {label}")
            chip.setToolTip(chip.accessibleName())

    def size_columns(self):
        self.table.resizeColumnsToContents()
        self.table.setColumnWidth(2, min(340, max(180, self.table.columnWidth(2))))

    def principal_changed(self, *_):
        self.fill_categories(self.tipo, "tipo", self.principal.currentData())
        self.tipo_changed()

    def tipo_changed(self, *_):
        self.fill_categories(self.subtipo, "subtipo", self.tipo.currentData())
        self.changed()

    def sort_by(self, column):
        order = ORDER_COLUMNS[column]
        self.set_order(order, not self.descending if order == self.order else True)
        self.page = 0
        self.refresh()

    def set_order(self, order, descending):
        self.order = order
        self.descending = descending
        self.table.horizontalHeader().setSortIndicator(
            ORDER_COLUMNS.index(order),
            Qt.AscendingOrder if not self.descending else Qt.DescendingOrder,
        )

    def previous_page(self):
        if self.page > 0:
            self.page -= 1
            self.refresh()

    def next_page(self):
        if self.next.isEnabled():
            self.page += 1
            self.refresh()

    def clear_filters(self):
        self.search.clear()
        self.state.setCurrentIndex(0)
        self.priority.setCurrentIndex(0)
        self.principal.setCurrentIndex(0)
        self.tipo.setCurrentIndex(0)
        self.subtipo.setCurrentIndex(0)
        self.tag.clear()
        self.no_evidence.setChecked(False)
        self.favorite.setChecked(False)
        self.unknown_date.setChecked(False)
        self.classified.setChecked(False)
        self.valid_duration.setChecked(False)
        self.review.setChecked(False)
        self.trash.setChecked(False)
        self.restore_only.setChecked(False)
        self.by_date.setChecked(False)
        self.set_order("actualizado", True)
        self.page = 0
        self.refresh()

    def action(self, function):
        try:
            function()
        except (ValueError, OSError, SQLAlchemyError) as exc:
            show_error(self, exc)
        self.refresh()

    def filters(self):
        value = self.state.currentData()
        states = (
            list(value)
            if isinstance(value, (list, tuple))
            else ([value] if value else [])
        )
        return {
            "text_value": self.search.text().strip(),
            "states": states,
            "priorities": (
                [self.priority.currentData()] if self.priority.currentData() else []
            ),
            "principal": self.principal.currentData(),
            "tipo": self.tipo.currentData(),
            "subtipo": self.subtipo.currentData(),
            "tag": self.tag.text().strip() or None,
            "has_evidence": False if self.no_evidence.isChecked() else None,
            "trash_only": self.trash.isChecked(),
            "restored_only": self.restore_only.isChecked(),
            "unknown_date": self.unknown_date.isChecked(),
            "favorite": True if self.favorite.isChecked() else None,
            "valid_duration": self.valid_duration.isChecked(),
            "pending_review": True
            if self.review.isChecked()
            else False
            if self.classified.isChecked()
            else None,
            "date_from": (
                self.date_from.date().toString("yyyy-MM-dd")
                if self.by_date.isChecked()
                else None
            ),
            "date_to": (
                self.date_to.date().toString("yyyy-MM-dd")
                if self.by_date.isChecked()
                else None
            ),
        }

    def refresh(self):
        self.timer.stop()
        self.fill_categories(self.principal, "principales")
        self.fill_categories(self.tipo, "tipo", self.principal.currentData())
        self.fill_categories(self.subtipo, "subtipo", self.tipo.currentData())
        try:
            rows = self.store.search.tickets(
                **self.filters(),
                limit=self.page_size + 1,
                offset=self.page * self.page_size,
                order=self.order,
                descending=self.descending,
            )
        except SQLAlchemyError as exc:
            show_error(self, exc)
            return
        if self.page > 0 and not rows:
            self.page -= 1
            self.refresh()
            return
        more = len(rows) > self.page_size
        rows = rows[: self.page_size]
        selection = self.table.selectionModel()
        selected = {index.data(Qt.UserRole) for index in selection.selectedRows()}
        current = self.table.currentIndex().data(Qt.UserRole)
        theme_name = self._theme_name()
        self.table.setRowCount(0)
        for row in rows:
            position = self.table.rowCount()
            self.table.insertRow(position)
            values = (
                row["codigo"],
                row["nombre"],
                row["asunto"] or (row["solicitud"] or "").split("\n")[0][:80],
                " / ".join(
                    value
                    for value in (
                        row["principal_nombre"],
                        row["tipo_nombre"],
                        row["subtipo_nombre"],
                    )
                    if value
                ),
                row["estado"],
                row["prioridad"],
                readable(row["fecha_registro"]) or "Sin fecha",
                row["evidencias"],
                "Sí" if row["revision_pendiente"] else "",
                readable(row["actualizado_en"]),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setData(Qt.UserRole, row["id"])
                if column in (2, 3):
                    item.setToolTip(str(value))
                if column in (0, 4, 5, 7, 8):
                    item.setTextAlignment(Qt.AlignCenter)
                if column == 4:
                    bg, fg = tone_colors(status_tone(row["estado"]), theme_name)
                    item.setBackground(QBrush(QColor(bg)))
                    item.setForeground(QBrush(QColor(fg)))
                elif column == 5:
                    bg, fg = tone_colors(priority_tone(row["prioridad"]), theme_name)
                    item.setBackground(QBrush(QColor(bg)))
                    item.setForeground(QBrush(QColor(fg)))
                self.table.setItem(position, column, item)
        self.size_columns()
        first = self.page * self.page_size + 1
        self.count.setText(
            f"Mostrando {first}–{first + len(rows) - 1}" if rows else "Sin coincidencias"
        )
        self.render_active_filters()
        self.page_label.setText(f"Página {self.page + 1}")
        self.previous.setEnabled(self.page > 0)
        self.next.setEnabled(more)
        if selected:
            for position in range(self.table.rowCount()):
                index = self.table.model().index(position, 0)
                if index.data(Qt.UserRole) in selected:
                    selection.select(index, QItemSelectionModel.Select | QItemSelectionModel.Rows)
                if index.data(Qt.UserRole) == current:
                    selection.setCurrentIndex(index, QItemSelectionModel.NoUpdate)
        self.update_actions()

    def current_id(self):
        selected = self.table.selectionModel().selectedRows()
        return selected[0].data(Qt.UserRole) if selected else None

    def current(self):
        key = self.current_id()
        if not key:
            raise ValueError("Seleccione un ticket.")
        rows = self.store.tickets.rows("tickets", id=key)
        if not rows:
            raise ValueError("El ticket ya no existe.")
        return rows[0]

    def catalogs(self):
        from .tickets import edit_catalogs

        edit_catalogs(self, self.store.tickets)

    def toggle_favorite(self):
        ticket = self.current()
        added = self.store.knowledge.toggle_favorite(ticket["id"])
        status = "en favoritos" if added else "retirado de favoritos"
        self.main_window.notify(f"{ticket['codigo']} {status}.")

    def update_actions(self):
        count = len(self.table.selectionModel().selectedRows())
        self.more_actions.setEnabled(bool(count))
        for control in self.selection_actions:
            control.setEnabled(count == 1 or (count > 1 and control.text() == "Exportar ZIP"))

    def state_index(self, states):
        """Localiza la opción de estado sin depender de findData con tuplas."""
        if not states:
            return 0
        target = tuple(states)
        for index in range(self.state.count()):
            data = self.state.itemData(index)
            if isinstance(data, (list, tuple)):
                if tuple(data) == target:
                    return index
            elif len(states) == 1 and data == states[0]:
                return index
        return 0

    def apply_filters(self, filters, *, refresh=True):
        """Aplica los criterios de Inicio, la búsqueda global o una vista guardada."""
        self.fill_categories(self.principal, "principales")
        self.page = 0
        self.search.setText(filters.get("text_value", ""))
        states = filters.get("states") or []
        self.state.setCurrentIndex(self.state_index(states))
        priorities = filters.get("priorities") or []
        self.priority.setCurrentIndex(
            self.priority.findData(priorities[0]) if priorities else 0
        )
        principal = filters.get("principal")
        self.principal.setCurrentIndex(
            self.principal.findData(-1 if filters.get("unclassified") else principal)
            if principal or filters.get("unclassified")
            else 0
        )
        self.fill_categories(self.tipo, "tipo", self.principal.currentData())
        tipo = filters.get("tipo")
        self.tipo.setCurrentIndex(
            self.tipo.findData(-1 if filters.get("missing_type") else tipo)
            if tipo or filters.get("missing_type")
            else 0
        )
        self.fill_categories(self.subtipo, "subtipo", self.tipo.currentData())
        subtipo = filters.get("subtipo")
        self.subtipo.setCurrentIndex(self.subtipo.findData(subtipo) if subtipo else 0)
        self.tag.setText(filters.get("tag") or "")
        self.no_evidence.setChecked(filters.get("has_evidence") is False)
        self.favorite.setChecked(bool(filters.get("favorite")))
        self.unknown_date.setChecked(bool(filters.get("unknown_date")))
        self.classified.setChecked(filters.get("pending_review") is False)
        self.valid_duration.setChecked(bool(filters.get("valid_duration")))
        self.by_date.setChecked(False)
        self.review.setChecked(bool(filters.get("pending_review")))
        self.trash.setChecked(bool(filters.get("trash_only")))
        self.restore_only.setChecked(bool(filters.get("restored_only")))
        if filters.get("date_from") and filters.get("date_to"):
            self.by_date.setChecked(True)
            self.date_from.setDate(QDate.fromString(filters["date_from"], "yyyy-MM-dd"))
            self.date_to.setDate(QDate.fromString(filters["date_to"], "yyyy-MM-dd"))
        order = filters.get("order")
        if order in ORDER_COLUMNS:
            self.set_order(order, filters.get("descending", True))
        if refresh:
            self.refresh()

    def new(self):
        Editor(self.store.tickets, None, self).exec()

    def edit(self):
        ticket = self.current()
        if ticket["eliminado_en"]:
            raise ValueError("Restaure primero el ticket.")
        if ticket["id"] in self.store.tickets.pending():
            raise ValueError("Complete la sincronización pendiente antes de editar.")
        Editor(self.store.tickets, ticket, self).exec()

    def detail(self, key=None):
        ticket = self.store.tickets.rows("tickets", id=key)[0] if key is not None else self.current()
        TicketDetail(self.store, ticket, self).exec()

    def evidences(self):
        ticket = self.current()
        if ticket["eliminado_en"]:
            raise ValueError("Restaure primero el ticket.")
        EvidenceDialog(self.store.tickets, ticket, self).exec()

    def trash_ticket(self):
        ticket = self.current()
        action = "Restaurar" if ticket["eliminado_en"] else "Enviar a papelera"
        if ask(self, action, f"¿{action} {ticket['codigo']}?"):
            perform(
                self, self.store.tickets.trash, ticket["id"], not ticket["eliminado_en"]
            )

    def sync(self):
        ticket = self.current()
        try:
            perform(self, self.store.tickets.sync, ticket["id"])
        except PendingFilesError as exc:
            show_error(self, exc)
        except ValueError as exc:
            if "Markdown modificado" in str(exc) and ask(
                self,
                "Cambio externo",
                "¿Conservar una copia externa y regenerar desde la base?",
            ):
                perform(self, self.store.tickets.sync, ticket["id"], preserve=True)
            else:
                raise

    def validate(self):
        ticket = self.current()
        if ticket["conocimiento_validado"]:
            if ask(
                self, "Biblioteca", "¿Retirar este ticket de la biblioteca validada?"
            ):
                perform(self, self.store.knowledge.revoke, ticket["id"])
            return
        if not ask(
            self,
            "Validar para biblioteca",
            "Confirme que revisó la resolución, que no contiene datos sensibles "
            "innecesarios y que es reutilizable.",
        ):
            return
        perform(self, self.store.knowledge.validate, ticket["id"])

    def reminder(self):
        ticket = self.current()
        text, ok = QInputDialog.getText(
            self,
            "Recordatorio",
            "Fecha objetivo (AAAA-MM-DD)",
            text=QDate.currentDate().addDays(3).toString("yyyy-MM-dd"),
        )
        if not ok:
            return
        note, ok = QInputDialog.getText(self, "Recordatorio", "Nota")
        if ok:
            perform(self, self.store.reminders.add, ticket["id"], text, note)

    def export_zip(self):
        ticket = self.current()
        selected = [
            self.table.item(i.row(), 0).data(Qt.UserRole)
            for i in self.table.selectionModel().selectedRows()
        ]
        from PySide6.QtWidgets import QFileDialog

        from biblioticket.application.reports import export_tickets

        path, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar ticket",
            f"{ticket['codigo'].lstrip('#')}.zip",
            "ZIP (*.zip)",
        )
        if path:
            if not ask(
                self,
                "Datos sensibles",
                "El ZIP incluye textos y evidencias del ticket. Guárdelo en una "
                "ubicación autorizada. ¿Continuar?",
            ):
                return
            perform(self, export_tickets, self.store, selected, path)


class TicketDetail(QDialog):
    def __init__(self, store, ticket, parent=None):
        super().__init__(parent)
        self.store = store
        self.ticket = ticket
        self.setWindowTitle(ticket["codigo"])
        fit_dialog(self, 900, 660)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        header_row = QHBoxLayout()
        header = QLabel(f"{ticket['codigo']} · {ticket['estado']}")
        header.setObjectName("Title")
        header_row.addWidget(header)
        header_row.addWidget(
            make_badge(ticket["estado"], status_tone(ticket["estado"]))
        )
        header_row.addWidget(
            make_badge(
                f"Prioridad: {ticket['prioridad']}",
                priority_tone(ticket["prioridad"]),
            )
        )
        header_row.addStretch()
        layout.addLayout(header_row)

        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)

        summary_scroll = QScrollArea()
        summary_scroll.setWidgetResizable(True)
        summary_scroll.setWidget(self.summary())
        self.tabs.addTab(summary_scroll, "Información")
        self.tabs.addTab(self.markdown(), "Markdown")
        self.tabs.addTab(self.history(), "Historial")
        self.tabs.addTab(self.similar(), "Casos similares")

        actions = WrappingRow()
        actions.setSpacing(8)
        for label, field in (
            ("Copiar solicitud", "solicitud"),
            ("Copiar resolución", "resolucion"),
        ):
            btn = button(
                actions,
                label,
                lambda _, f=field: QApplication.clipboard().setText(
                    self.ticket[f] or ""
                ),
            )
            btn.setObjectName("Secondary")
        if store.knowledge.eligible(ticket) and not ticket["conocimiento_validado"]:
            val_btn = button(actions, "Validar solución", self.validate_solution)
            val_btn.setObjectName("Primary")
        button(actions, "Abrir carpeta", self.open_folder)
        evidences = store.tickets.rows("evidencias", ticket_id=ticket["id"], eliminado_en=None)
        evidence_button = button(
            actions, f"Ver evidencias ({len(evidences)})",
            lambda: EvidenceDialog(store.tickets, ticket, self, read_only=True).exec(),
        )
        evidence_button.setEnabled(bool(evidences))
        button(actions, "Cerrar", self.accept)
        layout.addLayout(actions)

    def validate_solution(self):
        if ask(
            self,
            "Biblioteca",
            "¿Confirmar que la solución es reutilizable y está libre de datos sensibles?",
        ):
            try:
                perform(self, self.store.knowledge.validate, self.ticket["id"])
            except (ValueError, OSError, SQLAlchemyError) as exc:
                show_error(self, exc)
                return
            self.accept()

    def summary(self):
        widget = QWidget()
        container = QVBoxLayout(widget)
        container.setContentsMargins(12, 12, 12, 12)
        container.setSpacing(12)

        meta_card, meta_box = make_card("SectionCard")
        form = QFormLayout()
        form.setSpacing(8)
        names = {}
        with self.store.engine.connect() as c:
            for level, field in (
                ("principales", "principal"),
                ("tipo", "tipo"),
                ("subtipo", "subtipo"),
            ):
                table = self.store.tickets.tables["categorias_" + level]
                from sqlalchemy import select

                names[field] = c.scalar(
                    select(table.c.nombre).filter_by(id=self.ticket[field])
                )
        for label, value in (
            ("Solicitante", self.ticket["nombre"]),
            ("Empresa", self.ticket["empresa"]),
            ("USER", self.ticket["user"]),
            ("EMAIL", self.ticket["email"]),
            ("Asunto", self.ticket["asunto"]),
            ("Palabras clave", self.ticket["palabras_clave"]),
            ("Principal", names["principal"]),
            ("Tipo", names["tipo"]),
            ("Subtipo", names["subtipo"]),
            ("Estado", self.ticket["estado"]),
            ("Prioridad", self.ticket["prioridad"]),
            (
                "Fecha de registro",
                readable(self.ticket["fecha_registro"]) or "Desconocida",
            ),
            ("Fecha de resolución", readable(self.ticket["fecha_resolucion"])),
            ("Creado", readable(self.ticket["creado_en"])),
            ("Actualizado", readable(self.ticket["actualizado_en"])),
            ("En papelera desde", readable(self.ticket["eliminado_en"])),
            ("Revisión pendiente", "Sí" if self.ticket["revision_pendiente"] else "No"),
            (
                "Validado en biblioteca",
                "Sí" if self.ticket["conocimiento_validado"] else "No",
            ),
        ):
            field = QLabel(str(value or ""))
            field.setWordWrap(True)
            field.setTextInteractionFlags(Qt.TextSelectableByMouse)
            form.addRow(label + ":", field)
        meta_box.addLayout(form)
        container.addWidget(meta_card)

        text_card, text_box = make_card("SectionCard")
        text_form = QFormLayout()
        text_form.setSpacing(10)
        for label, key in (
            ("Solicitud", "solicitud"),
            ("Diagnóstico", "diagnostico"),
            ("Resolución", "resolucion"),
            ("Observaciones", "observaciones"),
        ):
            view = QTextBrowser()
            view.setPlainText(self.ticket[key] or "")
            view.setMinimumHeight(90)
            view.setMaximumHeight(130)
            text_form.addRow(label + ":", view)
        text_box.addLayout(text_form)
        container.addWidget(text_card)
        return widget

    def markdown(self):
        from pathlib import Path

        from biblioticket.infrastructure.ticket_files import digest

        view = QTextBrowser()
        view.setObjectName("MonoPreview")
        from biblioticket.infrastructure.filesystem import checked

        path = checked(
            Path(self.store.tickets.folder(self.ticket["codigo"])) / "ticket.md"
        )
        if path.exists():
            if digest(path.read_bytes()) != self.ticket["md_hash"]:
                view.setPlainText(
                    "El Markdown cambió fuera de BiblioTicket. Sincronice el ticket "
                    "para conservar una copia y regenerarlo."
                )
            else:
                view.setPlainText(path.read_text(encoding="utf8"))
        else:
            view.setPlainText("Markdown pendiente de sincronización.")
        return view

    def history(self):
        widget = QListWidget()
        widget.setAlternatingRowColors(True)
        for row in self.store.tickets.rows(
            "historial_tickets", ticket_id=self.ticket["id"]
        ):
            widget.addItem(f"{row['fecha']} · {row['accion']} · {row['detalle']}")
        return widget

    def similar(self):
        widget = QListWidget()
        widget.setAlternatingRowColors(True)
        for row in self.store.search.similar(self.ticket):
            widget.addItem(
                f"{row['codigo']} · {row['estado']} · {row['asunto'] or row['solicitud'][:80]}"
            )
            widget.item(widget.count() - 1).setData(Qt.UserRole, row["id"])
        widget.itemDoubleClicked.connect(
            lambda item: TicketDetail(
                self.store,
                self.store.tickets.rows("tickets", id=item.data(Qt.UserRole))[0],
                self,
            ).exec()
        )
        return widget

    def open_folder(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        path = self.store.tickets.folder(self.ticket["codigo"])
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            show_error(self, ValueError("Windows no pudo abrir la carpeta."))
