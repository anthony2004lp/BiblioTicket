"""Tabla de tickets, filtros combinables y detalle."""

from PySide6.QtCore import QDate, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy.exc import SQLAlchemyError

from biblioticket.application.tickets import PendingFilesError
from biblioticket.domain.ticket import STATES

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


class TicketPage(QWidget):
    open_requested = Signal(int)

    def __init__(self, store, window):
        super().__init__()
        self.store = store
        self.window = window
        self.page_size = 100
        self.page = 0
        self.order = "actualizado"
        self.descending = True
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self.refresh)
        layout = QVBoxLayout(self)
        title = QLabel("Tickets")
        title.setObjectName("Title")
        layout.addWidget(title)
        subtitle = QLabel(
            "Busque por código, texto o clasificación. Los filtros se combinan."
        )
        subtitle.setObjectName("Subtitle")
        layout.addWidget(subtitle)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar código, solicitante, asunto, texto…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.changed)
        self.search.returnPressed.connect(self.refresh)
        layout.addWidget(self.search)

        filters = QHBoxLayout()
        self.state = self.combo("Todos los estados", STATES)
        self.priority = self.combo(
            "Todas las prioridades", ("Baja", "Media", "Alta", "Urgente")
        )
        self.principal = QComboBox()
        self.tipo = QComboBox()
        self.subtipo = QComboBox()
        self.person = QComboBox()
        self.tag = QLineEdit()
        self.tag.setPlaceholderText("Etiqueta")
        self.tag.setMaximumWidth(120)
        self.tag.textChanged.connect(self.changed)
        self.evidence = QComboBox()
        for label, value in (
            ("Cualquier evidencia", None),
            ("Con evidencias", True),
            ("Sin evidencias", False),
        ):
            self.evidence.addItem(label, value)
        self.favorite = QCheckBox("Favoritos")
        self.favorite.toggled.connect(self.changed)
        self.review = QCheckBox("Solo por revisar")
        self.trash = QCheckBox("Papelera")
        self.restore_only = QCheckBox("Solo restaurados")
        self.restore_only.setEnabled(False)
        self.trash.toggled.connect(self.restore_only.setEnabled)
        self.restore_only.toggled.connect(self.changed)
        self.fill_categories(self.principal, "principales")
        self.fill_categories(self.tipo, "tipo")
        self.fill_categories(self.subtipo, "subtipo")
        self.person.addItem("Todos los solicitantes", None)
        for row in store.tickets.rows("solicitantes"):
            self.person.addItem(
                " · ".join(
                    filter(
                        None, (row["nombre"], row["empresa"], row["user"], row["email"])
                    )
                ),
                row["id"],
            )
        for widget in (
            self.state,
            self.priority,
            self.principal,
            self.tipo,
            self.subtipo,
            self.person,
            self.tag,
        ):
            filters.addWidget(widget)
        layout.addLayout(filters)
        filters = QHBoxLayout()
        filters.addWidget(self.favorite)
        filters.addWidget(self.evidence)
        filters.addWidget(self.review)
        filters.addWidget(self.trash)
        filters.addWidget(self.restore_only)
        button(filters, "Limpiar", self.clear_filters)
        filters.addStretch()
        layout.addLayout(filters)

        dates = QHBoxLayout()
        self.by_date = QCheckBox("Rango de registro")
        self.unknown_date = QCheckBox("Fecha desconocida")
        self.unknown_date.toggled.connect(self.changed)
        self.unknown_date.toggled.connect(
            lambda on: self.by_date.setChecked(False) if on else None
        )
        self.by_date.toggled.connect(
            lambda on: self.unknown_date.setChecked(False) if on else None
        )
        dates.addWidget(self.unknown_date)
        self.classified = QCheckBox("Solo clasificados")
        self.valid_duration = QCheckBox("Con duración válida")
        for control in (self.classified, self.valid_duration):
            filters.addWidget(control)
            control.toggled.connect(self.changed)
        self.classified.toggled.connect(
            lambda on: self.review.setChecked(False) if on else None
        )
        self.review.toggled.connect(
            lambda on: self.classified.setChecked(False) if on else None
        )
        self.date_from = QDateEdit(QDate.currentDate().addMonths(-1))
        self.date_to = QDateEdit(QDate.currentDate())
        for edit in (self.date_from, self.date_to):
            edit.setCalendarPopup(True)
            edit.setDisplayFormat("yyyy-MM-dd")
            edit.setEnabled(False)
        self.by_date.toggled.connect(self.date_from.setEnabled)
        self.by_date.toggled.connect(self.date_to.setEnabled)
        self.by_date.toggled.connect(self.changed)
        self.date_from.dateChanged.connect(self.changed)
        self.date_to.dateChanged.connect(self.changed)
        for widget in (
            self.by_date,
            QLabel("Desde"),
            self.date_from,
            QLabel("Hasta"),
            self.date_to,
        ):
            dates.addWidget(widget)
        dates.addStretch()
        self.count = QLabel()
        self.count.setObjectName("Subtitle")
        dates.addWidget(self.count)
        layout.addLayout(dates)
        self.state.currentIndexChanged.connect(lambda _: self.changed())
        self.priority.currentIndexChanged.connect(lambda _: self.changed())
        self.principal.currentIndexChanged.connect(self.principal_changed)
        self.tipo.currentIndexChanged.connect(self.tipo_changed)
        self.subtipo.currentIndexChanged.connect(lambda _: self.changed())
        self.person.currentIndexChanged.connect(lambda _: self.changed())
        self.evidence.currentIndexChanged.connect(lambda _: self.changed())
        self.review.toggled.connect(lambda _: self.changed())
        self.trash.toggled.connect(lambda _: self.changed())

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setSortingEnabled(False)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionsClickable(True)
        self.table.horizontalHeader().setSortIndicatorShown(True)
        self.table.horizontalHeader().setSortIndicator(9, Qt.DescendingOrder)
        self.table.horizontalHeader().sectionClicked.connect(self.sort_by)
        self.table.doubleClicked.connect(lambda _: self.action(self.detail))
        self.table.itemSelectionChanged.connect(self.update_actions)
        layout.addWidget(self.table, 1)

        pager = QHBoxLayout()
        self.previous = QPushButton("Anterior")
        self.previous.clicked.connect(self.previous_page)
        self.next = QPushButton("Siguiente")
        self.next.clicked.connect(self.next_page)
        self.page_label = QLabel()
        self.page_label.setObjectName("Subtitle")
        pager.addWidget(self.previous)
        pager.addWidget(self.next)
        pager.addWidget(self.page_label)
        pager.addStretch()
        layout.addLayout(pager)

        actions = QHBoxLayout()
        self.primary = QPushButton("Nuevo ticket")
        self.primary.setObjectName("Primary")
        self.primary.clicked.connect(lambda: self.action(self.new))
        actions.addWidget(self.primary)
        self.selection_actions = []
        for label, function in (
            ("Editar", self.edit),
            ("Detalle", self.detail),
            ("Evidencias", self.evidences),
            ("Papelera / restaurar", self.trash_ticket),
            ("Sincronizar", self.sync),
            ("Biblioteca", self.validate),
            ("Recordatorio", self.reminder),
            ("Exportar ZIP", self.export_zip),
        ):
            if label == "Sincronizar":
                layout.addLayout(actions)
                actions = QHBoxLayout()
            self.selection_actions.append(
                button(actions, label, lambda _, f=function: self.action(f))
            )
        self.selection_actions.append(
            button(actions, "Favorito", lambda: self.action(self.toggle_favorite))
        )
        button(actions, "Catálogos", lambda: self.action(self.catalogs))
        layout.addLayout(actions)
        self.refresh()

    def combo(self, label, values):
        widget = QComboBox()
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
        if label == "Todos los estados":
            from biblioticket.application.search import OPEN_STATES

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
        index = widget.findData(current) if current else 0
        widget.setCurrentIndex(max(0, index))
        widget.blockSignals(False)

    def changed(self, *_):
        self.page = 0
        self.timer.start()

    def principal_changed(self, *_):
        self.fill_categories(self.tipo, "tipo", self.principal.currentData())
        self.tipo_changed()

    def tipo_changed(self, *_):
        self.fill_categories(self.subtipo, "subtipo", self.tipo.currentData())
        self.changed()

    def sort_by(self, column):
        order = (
            "codigo",
            "nombre",
            "asunto",
            "categoria",
            "estado",
            "prioridad",
            "fecha",
            "evidencias",
            "revision",
            "actualizado",
        )[column]
        if order == self.order:
            self.descending = not self.descending
        else:
            self.order = order
            self.descending = True
        self.table.horizontalHeader().setSortIndicator(
            column,
            Qt.AscendingOrder if not self.descending else Qt.DescendingOrder,
        )
        self.page = 0
        self.refresh()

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
        self.person.setCurrentIndex(0)
        self.tag.clear()
        self.evidence.setCurrentIndex(0)
        self.favorite.setChecked(False)
        self.unknown_date.setChecked(False)
        self.classified.setChecked(False)
        self.valid_duration.setChecked(False)
        self.review.setChecked(False)
        self.trash.setChecked(False)
        self.restore_only.setChecked(False)
        self.by_date.setChecked(False)
        self.order = "actualizado"
        self.descending = True
        self.page = 0
        self.table.horizontalHeader().setSortIndicator(9, Qt.DescendingOrder)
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
            "solicitante": self.person.currentData(),
            "tag": self.tag.text().strip() or None,
            "has_evidence": self.evidence.currentData(),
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
        self.fill_categories(self.principal, "principales")
        self.fill_categories(self.tipo, "tipo", self.principal.currentData())
        self.fill_categories(self.subtipo, "subtipo", self.tipo.currentData())
        selected_person = self.person.currentData()
        self.person.blockSignals(True)
        self.person.clear()
        self.person.addItem("Todos los solicitantes", None)
        for person in self.store.tickets.rows("solicitantes"):
            self.person.addItem(
                " · ".join(
                    filter(None, (person["nombre"], person["empresa"], person["user"]))
                ),
                person["id"],
            )
        self.person.setCurrentIndex(max(0, self.person.findData(selected_person)))
        self.person.blockSignals(False)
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
        selected = self.current_id()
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
                row["fecha_registro"] or "Sin fecha",
                row["evidencias"],
                "Sí" if row["revision_pendiente"] else "",
                row["actualizado_en"],
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setData(Qt.UserRole, row["id"])
                if column in (0, 7, 8):
                    item.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(position, column, item)
        self.table.resizeColumnsToContents()
        self.table.setColumnWidth(2, min(340, max(180, self.table.columnWidth(2))))
        self.count.setText(f"{len(rows)} resultados")
        self.page_label.setText(f"Página {self.page + 1}")
        self.previous.setEnabled(self.page > 0)
        self.next.setEnabled(more)
        if selected:
            for position in range(self.table.rowCount()):
                if self.table.item(position, 0).data(Qt.UserRole) == selected:
                    self.table.selectRow(position)
                    break
        self.update_actions()

    def current_id(self):
        row = self.table.currentRow()
        if row < 0 or not self.table.item(row, 0):
            return None
        return self.table.item(row, 0).data(Qt.UserRole)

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
        self.store.knowledge.toggle_favorite(self.current()["id"])

    def update_actions(self):
        for control in self.selection_actions:
            control.setEnabled(self.current_id() is not None)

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

    def apply_filters(self, filters):
        """Aplica filtros procedentes del dashboard o del buscador global."""
        self.refresh()  # Actualiza catálogos creados en otras pantallas.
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
        if not principal:
            self.fill_categories(self.tipo, "tipo")
            self.fill_categories(self.subtipo, "subtipo")
        tipo = filters.get("tipo")
        self.tipo.setCurrentIndex(
            self.tipo.findData(-1 if filters.get("missing_type") else tipo)
            if tipo or filters.get("missing_type")
            else 0
        )
        subtipo = filters.get("subtipo")
        self.subtipo.setCurrentIndex(self.subtipo.findData(subtipo) if subtipo else 0)
        person = filters.get("solicitante")
        self.person.setCurrentIndex(self.person.findData(person) if person else 0)
        self.tag.setText(filters.get("tag") or "")
        evidence = filters.get("has_evidence")
        self.evidence.setCurrentIndex(0 if evidence is None else 1 if evidence else 2)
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

    def detail(self):
        ticket = self.current()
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
        self.resize(880, 640)
        layout = QVBoxLayout(self)
        header = QLabel(f"{ticket['codigo']} · {ticket['estado']}")
        header.setObjectName("Title")
        layout.addWidget(header)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        from PySide6.QtWidgets import QScrollArea

        summary_scroll = QScrollArea()
        summary_scroll.setWidgetResizable(True)
        summary_scroll.setWidget(self.summary())
        self.tabs.addTab(summary_scroll, "Información")
        self.tabs.addTab(self.markdown(), "Markdown")
        self.tabs.addTab(self.history(), "Historial")
        self.tabs.addTab(self.similar(), "Casos similares")
        actions = QHBoxLayout()
        for label, field in (
            ("Copiar solicitud", "solicitud"),
            ("Copiar resolución", "resolucion"),
        ):
            button(
                actions,
                label,
                lambda _, f=field: QApplication.clipboard().setText(
                    self.ticket[f] or ""
                ),
            )
        if store.knowledge.eligible(ticket) and not ticket["conocimiento_validado"]:
            button(actions, "Validar solución", self.validate_solution)
        button(actions, "Abrir carpeta", self.open_folder)
        actions.addStretch()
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
        form = QFormLayout(widget)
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
            ("Principal", names["principal"]),
            ("Tipo", names["tipo"]),
            ("Subtipo", names["subtipo"]),
            ("Estado", self.ticket["estado"]),
            ("Prioridad", self.ticket["prioridad"]),
            ("Fecha de registro", self.ticket["fecha_registro"] or "Desconocida"),
            ("Fecha de resolución", self.ticket["fecha_resolucion"]),
            ("Revisión pendiente", "Sí" if self.ticket["revision_pendiente"] else "No"),
            (
                "Validado en biblioteca",
                "Sí" if self.ticket["conocimiento_validado"] else "No",
            ),
        ):
            field = QLabel(str(value or ""))
            field.setWordWrap(True)
            form.addRow(label + ":", field)
        for label, key in (
            ("Solicitud", "solicitud"),
            ("Diagnóstico", "diagnostico"),
            ("Resolución", "resolucion"),
            ("Observaciones", "observaciones"),
        ):
            view = QTextBrowser()
            view.setPlainText(self.ticket[key] or "")
            view.setFixedHeight(90)
            form.addRow(label + ":", view)
        return widget

    def markdown(self):
        from pathlib import Path

        from biblioticket.infrastructure.ticket_files import digest

        view = QTextBrowser()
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
        for row in self.store.tickets.rows(
            "historial_tickets", ticket_id=self.ticket["id"]
        ):
            widget.addItem(f"{row['fecha']} · {row['accion']} · {row['detalle']}")
        return widget

    def similar(self):
        widget = QListWidget()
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
            raise ValueError("Windows no pudo abrir la carpeta.")
