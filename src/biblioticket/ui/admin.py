"""Administración de catálogos, etiquetas y contenidos auxiliares."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy.exc import SQLAlchemyError

from biblioticket.domain.ticket import LEVELS, PERSON

from .design import fit_dialog
from .library import ProcedureDialog, TemplateDialog
from .tickets import ask, button, show_error
from .work import perform

TAB_NAMES = (
    "Categorías",
    "Solicitantes",
    "Etiquetas",
    "Plantillas y procedimientos",
)
LEVEL_TITLES = {
    "principales": "Principal",
    "tipo": "Tipo",
    "subtipo": "Subtipo",
}
PERSON_LABELS = {
    "nombre": "Nombre",
    "empresa": "Empresa",
    "user": "USER",
    "email": "Correo",
}


class PersonDialog(QDialog):
    def __init__(self, values, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Solicitante")
        fit_dialog(self, 460, 300)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        form.setSpacing(10)
        self.fields = {}
        for field in PERSON:
            widget = QLineEdit(values.get(field) or "")
            form.addRow(PERSON_LABELS[field], widget)
            self.fields[field] = widget
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        save = buttons.button(QDialogButtonBox.Save)
        if save:
            save.setObjectName("Primary")
            save.setText("Guardar")
        cancel = buttons.button(QDialogButtonBox.Cancel)
        if cancel:
            cancel.setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def values(self):
        return {field: widget.text().strip() for field, widget in self.fields.items()}


class AdminPage(QWidget):
    def __init__(self, store, window=None):
        super().__init__()
        self.store = store
        self.main_window = window
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        title = QLabel("Administración")
        title.setObjectName("Title")
        layout.addWidget(title)
        subtitle = QLabel(
            "Corrija, habilite o elimine las opciones que alimentan los tickets. "
            "Lo que ya está en uso se deshabilita para conservar el historial."
        )
        subtitle.setObjectName("Subtitle")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        self.tabs = QTabWidget()
        self.tabs.addTab(self.categories_tab(), TAB_NAMES[0])
        self.tabs.addTab(self.people_tab(), TAB_NAMES[1])
        self.tabs.addTab(self.tags_tab(), TAB_NAMES[2])
        self.tabs.addTab(self.library_tab(), TAB_NAMES[3])
        self.tabs.currentChanged.connect(self.refresh_tab)
        layout.addWidget(self.tabs, 1)
        self.refresh()

    # ------------------------------------------------------------------ común
    def refresh(self):
        for index in range(len(TAB_NAMES)):
            self.refresh_tab(index)

    def refresh_tab(self, index):
        readers = (
            self.refresh_categories,
            self.refresh_people,
            self.refresh_tags,
            self.refresh_library,
        )
        if 0 <= index < len(readers):
            readers[index]()

    def show_tab(self, name):
        for index in range(self.tabs.count()):
            if self.tabs.tabText(index) == name:
                self.tabs.setCurrentIndex(index)
                return

    def execute(self, function, *args, **kwargs):
        """Ejecuta una mutación con progreso y muestra el motivo si se rechaza."""
        try:
            perform(self, function, *args, **kwargs)
        except (ValueError, OSError, SQLAlchemyError) as exc:
            show_error(self, exc)
            return False
        self.refresh()
        return True

    def table(self, headers):
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.verticalHeader().setVisible(False)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setSelectionMode(QAbstractItemView.SingleSelection)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setAlternatingRowColors(True)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        table.horizontalHeader().setStretchLastSection(True)
        return table

    @staticmethod
    def fill(table, rows):
        table.setRowCount(0)
        for values, data in rows:
            index = table.rowCount()
            table.insertRow(index)
            for column, value in enumerate(values):
                item = QTableWidgetItem("" if value is None else str(value))
                if column == 0:
                    item.setData(Qt.UserRole, data)
                table.setItem(index, column, item)

    def counts(self, table, column):
        query = f"SELECT {column} AS id, COUNT(*) AS total FROM {table} GROUP BY 1"
        return {row["id"]: row["total"] for row in self.store.search.rows(query)}

    def selected(self, table, kind):
        index = table.currentRow()
        if index < 0:
            raise ValueError(f"Seleccione un registro de {kind}.")
        return table.item(index, 0).data(Qt.UserRole)

    # ------------------------------------------------------------- categorías
    def categories_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)
        bar = QHBoxLayout()
        bar.setSpacing(8)
        new = button(bar, "+ Nueva categoría", self.new_category)
        new.setObjectName("Primary")
        button(bar, "Renombrar", self.rename_category)
        button(bar, "Habilitar / deshabilitar", self.toggle_category)
        remove = button(bar, "Eliminar", self.delete_category)
        remove.setObjectName("Danger")
        bar.addStretch()
        button(bar, "Actualizar", self.refresh)
        layout.addLayout(bar)

        self.category_tree = QTreeWidget()
        self.category_tree.setHeaderLabels(["Nombre", "Tickets", "Estado"])
        self.category_tree.setColumnWidth(0, 320)
        self.category_tree.setColumnWidth(1, 90)
        self.category_tree.setAlternatingRowColors(True)
        self.category_tree.itemDoubleClicked.connect(lambda *_: self.rename_category())
        layout.addWidget(self.category_tree, 1)
        return widget

    def refresh_categories(self):
        first = not getattr(self, "_categories_ready", False)
        expanded = set()
        stack = [
            self.category_tree.topLevelItem(index)
            for index in range(self.category_tree.topLevelItemCount())
        ]
        while stack:
            item = stack.pop()
            if item is None:
                continue
            level, key, _ = item.data(0, Qt.UserRole)
            if item.isExpanded():
                expanded.add((level, key))
            stack.extend(item.child(i) for i in range(item.childCount()))

        counts = {
            field: self.counts("tickets", field)
            for field in ("principal", "tipo", "subtipo")
        }
        rows = {
            level: self.store.tickets.rows("categorias_" + level) for level in LEVELS
        }
        self.category_tree.clear()
        items = {}
        for principal in rows["principales"]:
            item = self.category_item(principal, "principales", counts["principal"])
            self.category_tree.addTopLevelItem(item)
            items[("principales", principal["id"])] = item
            for tipo in rows["tipo"]:
                if tipo["padre"] != principal["id"]:
                    continue
                child = self.category_item(tipo, "tipo", counts["tipo"])
                item.addChild(child)
                items[("tipo", tipo["id"])] = child
                for subtipo in rows["subtipo"]:
                    if subtipo["padre"] == tipo["id"]:
                        leaf = self.category_item(subtipo, "subtipo", counts["subtipo"])
                        child.addChild(leaf)
                        items[("subtipo", subtipo["id"])] = leaf
        for key, item in items.items():
            if key in expanded:
                item.setExpanded(True)
        if first:
            self.category_tree.expandAll()
            self._categories_ready = True

    def category_item(self, row, level, counts):
        item = QTreeWidgetItem(
            [
                row["nombre"],
                str(counts.get(row["id"], 0)),
                "Habilitada" if row["activo"] else "Deshabilitada",
            ]
        )
        item.setData(0, Qt.UserRole, (level, row["id"], bool(row["activo"])))
        item.setTextAlignment(1, Qt.AlignCenter)
        return item

    def current_category(self):
        item = self.category_tree.currentItem()
        if not item:
            raise ValueError("Seleccione una categoría.")
        level, key, _ = item.data(0, Qt.UserRole)
        rows = self.store.tickets.rows("categorias_" + level, id=key)
        if not rows:
            raise ValueError("La categoría ya no está disponible.")
        return level, rows[0]

    def new_category(self):
        level, ok = QInputDialog.getItem(
            self,
            "Nueva categoría",
            "Nivel",
            [LEVEL_TITLES[name] for name in LEVELS],
            0,
            False,
        )
        if not ok:
            return
        level = LEVELS[[LEVEL_TITLES[name] for name in LEVELS].index(level)]
        parent = None
        if level != LEVELS[0]:
            parent_level = LEVELS[LEVELS.index(level) - 1]
            suggested = None
            item = self.category_tree.currentItem()
            if item:
                current_level, current_key, _ = item.data(0, Qt.UserRole)
                if current_level == parent_level:
                    suggested = current_key
            rows = self.store.tickets.rows("categorias_" + parent_level)
            if not rows:
                raise ValueError("Cree primero una categoría del nivel anterior.")
            labels = [f"{row['id']} · {row['nombre']}" for row in rows]
            default = next(
                (i for i, row in enumerate(rows) if row["id"] == suggested), 0
            )
            label, ok = QInputDialog.getItem(
                self, "Nueva categoría", "Depende de", labels, default, False
            )
            if not ok:
                return
            parent = rows[labels.index(label)]["id"]
        name, ok = QInputDialog.getText(self, "Nueva categoría", "Nombre")
        if not ok or not name.strip():
            return
        self.execute(self.store.tickets.category, level, name, parent=parent)

    def rename_category(self):
        try:
            level, row = self.current_category()
        except ValueError as exc:
            show_error(self, exc)
            return
        name, ok = QInputDialog.getText(
            self, "Renombrar categoría", "Nombre", text=row["nombre"]
        )
        if ok and name.strip() and name.strip() != row["nombre"]:
            self.execute(
                self.store.tickets.category,
                level,
                name,
                key=row["id"],
                active=bool(row["activo"]),
            )

    def toggle_category(self):
        try:
            level, row = self.current_category()
        except ValueError as exc:
            show_error(self, exc)
            return
        action = "Deshabilitar" if row["activo"] else "Habilitar"
        if ask(
            self,
            action,
            f"¿{action} «{row['nombre']}» para nuevas altas?",
        ):
            self.execute(
                self.store.tickets.category,
                level,
                row["nombre"],
                key=row["id"],
                active=not row["activo"],
            )

    def delete_category(self):
        try:
            level, row = self.current_category()
        except ValueError as exc:
            show_error(self, exc)
            return
        if ask(
            self,
            "Eliminar categoría",
            f"¿Eliminar «{row['nombre']}»? Esta acción no se puede deshacer.",
        ):
            self.execute(self.store.tickets.delete_category, level, row["id"])

    # ------------------------------------------------------------ solicitantes
    def people_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)
        bar = QHBoxLayout()
        bar.setSpacing(8)
        button(bar, "Editar", self.edit_person)
        button(bar, "Habilitar / deshabilitar", self.toggle_person)
        button(bar, "Historial", self.person_history)
        remove = button(bar, "Eliminar", self.delete_person)
        remove.setObjectName("Danger")
        bar.addStretch()
        button(bar, "Actualizar", self.refresh)
        layout.addLayout(bar)
        self.people_table = self.table(
            ["Nombre", "Empresa", "USER", "Correo", "Tickets", "Estado"]
        )
        layout.addWidget(self.people_table, 1)
        return widget

    def refresh_people(self):
        counts = self.counts("tickets", "solicitante_id")
        rows = self.store.tickets.rows("solicitantes")
        self.fill(
            self.people_table,
            [
                (
                    (
                        row["nombre"],
                        row["empresa"] or "",
                        row["user"] or "",
                        row["email"] or "",
                        counts.get(row["id"], 0),
                        "Habilitado" if row["activo"] else "Deshabilitado",
                    ),
                    row["id"],
                )
                for row in rows
            ],
        )

    def current_person(self):
        key = self.selected(self.people_table, "solicitantes")
        rows = self.store.tickets.rows("solicitantes", id=key)
        if not rows:
            raise ValueError("El solicitante ya no está disponible.")
        return rows[0]

    def edit_person(self):
        try:
            row = self.current_person()
        except ValueError as exc:
            show_error(self, exc)
            return
        dialog = PersonDialog(dict(row), self)
        if dialog.exec() == QDialog.Accepted:
            self.execute(self.store.tickets.edit_person, row["id"], dialog.values())

    def toggle_person(self):
        try:
            row = self.current_person()
        except ValueError as exc:
            show_error(self, exc)
            return
        action = "Deshabilitar" if row["activo"] else "Habilitar"
        if ask(self, action, f"¿{action} a {row['nombre']}?"):
            self.execute(
                self.store.tickets.set_person_active, row["id"], not row["activo"]
            )

    def person_history(self):
        try:
            row = self.current_person()
        except ValueError as exc:
            show_error(self, exc)
            return
        records = self.store.tickets.rows("tickets", solicitante_id=row["id"])
        QMessageBox.information(
            self,
            "Historial de tickets",
            "\n".join(f"{ticket['codigo']} · {ticket['estado']}" for ticket in records)
            or "Sin tickets",
        )

    def delete_person(self):
        try:
            row = self.current_person()
        except ValueError as exc:
            show_error(self, exc)
            return
        if ask(
            self,
            "Eliminar solicitante",
            f"¿Eliminar a {row['nombre']}? Esta acción no se puede deshacer.",
        ):
            self.execute(self.store.tickets.delete_person, row["id"])

    # --------------------------------------------------------------- etiquetas
    def tags_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)
        bar = QHBoxLayout()
        bar.setSpacing(8)
        button(bar, "Renombrar", self.rename_tag)
        remove = button(bar, "Eliminar", self.delete_tag)
        remove.setObjectName("Danger")
        bar.addStretch()
        button(bar, "Actualizar", self.refresh)
        layout.addLayout(bar)
        self.tags_table = self.table(["Nombre", "Tickets"])
        layout.addWidget(self.tags_table, 1)
        return widget

    def refresh_tags(self):
        counts = self.counts("ticket_etiquetas", "etiqueta_id")
        rows = self.store.tickets.rows("etiquetas")
        self.fill(
            self.tags_table,
            [
                (
                    (row["nombre"], counts.get(row["id"], 0)),
                    row["id"],
                )
                for row in rows
            ],
        )

    def current_tag(self):
        key = self.selected(self.tags_table, "etiquetas")
        rows = self.store.tickets.rows("etiquetas", id=key)
        if not rows:
            raise ValueError("La etiqueta ya no está disponible.")
        return rows[0]

    def rename_tag(self):
        try:
            row = self.current_tag()
        except ValueError as exc:
            show_error(self, exc)
            return
        name, ok = QInputDialog.getText(
            self, "Renombrar etiqueta", "Nombre", text=row["nombre"]
        )
        if ok and name.strip() and name.strip() != row["nombre"]:
            self.execute(self.store.tickets.rename_tag, row["id"], name)

    def delete_tag(self):
        try:
            row = self.current_tag()
        except ValueError as exc:
            show_error(self, exc)
            return
        if ask(
            self,
            "Eliminar etiqueta",
            f"¿Eliminar «{row['nombre']}»? Esta acción no se puede deshacer.",
        ):
            self.execute(self.store.tickets.delete_tag, row["id"])

    # ------------------------------------------ plantillas y procedimientos
    def library_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)
        bar = QHBoxLayout()
        bar.setSpacing(8)
        new = button(bar, "+ Nuevo", self.new_library)
        new.setObjectName("Primary")
        button(bar, "Editar", self.edit_library)
        button(bar, "Habilitar / deshabilitar", self.toggle_library)
        remove = button(bar, "Eliminar", self.delete_library)
        remove.setObjectName("Danger")
        bar.addStretch()
        button(bar, "Actualizar", self.refresh)
        layout.addLayout(bar)
        self.library_table = self.table(["Tipo", "Título", "Categoría", "Estado"])
        layout.addWidget(self.library_table, 1)
        return widget

    def refresh_library(self):
        knowledge = self.store.knowledge
        rows = []
        for procedure in knowledge.procedures():
            rows.append(
                (
                    (
                        "Procedimiento",
                        procedure["titulo"],
                        procedure["categoria"] or "",
                        procedure["estado_validacion"],
                    ),
                    ("procedure", procedure["id"]),
                )
            )
        for template in knowledge.templates(active_only=False):
            rows.append(
                (
                    (
                        "Plantilla",
                        template["titulo"],
                        template["categoria"] or "",
                        "Habilitada" if template["activo"] else "Deshabilitada",
                    ),
                    ("template", template["id"]),
                )
            )
        self.fill(self.library_table, rows)

    def current_library(self):
        data = self.selected(self.library_table, "la biblioteca")
        kind, key = data
        rows = (
            self.store.knowledge.procedures()
            if kind == "procedure"
            else self.store.knowledge.templates(active_only=False)
        )
        for row in rows:
            if row["id"] == key:
                return kind, row
        raise ValueError("El registro ya no está disponible.")

    def new_library(self):
        kind, ok = QInputDialog.getItem(
            self,
            "Nuevo registro",
            "Tipo",
            ("Procedimiento", "Plantilla"),
            0,
            False,
        )
        if not ok:
            return
        if kind == "Procedimiento":
            dialog = ProcedureDialog(parent=self)
        else:
            dialog = TemplateDialog(parent=self)
        if dialog.exec() == QDialog.Accepted:
            function = (
                self.store.knowledge.save_procedure
                if kind == "Procedimiento"
                else self.store.knowledge.save_template
            )
            self.execute(function, dialog.values())

    def edit_library(self):
        try:
            kind, row = self.current_library()
        except ValueError as exc:
            show_error(self, exc)
            return
        if kind == "procedure":
            dialog = ProcedureDialog(dict(row), self)
            if dialog.exec() == QDialog.Accepted:
                self.execute(
                    self.store.knowledge.save_procedure, dialog.values(), row["id"]
                )
        else:
            dialog = TemplateDialog(dict(row), self)
            if dialog.exec() == QDialog.Accepted:
                values = {**dialog.values(), "activo": row["activo"]}
                self.execute(self.store.knowledge.save_template, values, row["id"])

    def toggle_library(self):
        try:
            kind, row = self.current_library()
        except ValueError as exc:
            show_error(self, exc)
            return
        if kind == "template":
            action = "Deshabilitar" if row["activo"] else "Habilitar"
            if ask(self, action, f"¿{action} la plantilla «{row['titulo']}»?"):
                self.execute(
                    self.store.knowledge.save_template,
                    {**dict(row), "activo": int(not row["activo"])},
                    row["id"],
                )
            return
        target = "Borrador" if row["estado_validacion"] == "Validado" else "Validado"
        if ask(
            self,
            "Validación",
            f"¿Marcar el procedimiento «{row['titulo']}» como {target}?",
        ):
            self.execute(
                self.store.knowledge.save_procedure,
                {**dict(row), "estado_validacion": target},
                row["id"],
            )

    def delete_library(self):
        try:
            kind, row = self.current_library()
        except ValueError as exc:
            show_error(self, exc)
            return
        if kind == "procedure":
            if ask(
                self,
                "Eliminar procedimiento",
                f"¿Retirar «{row['titulo']}» de la biblioteca?",
            ):
                self.execute(self.store.knowledge.delete_procedure, row["id"])
            return
        if ask(
            self,
            "Eliminar plantilla",
            f"¿Eliminar «{row['titulo']}» de forma permanente?",
        ):
            self.execute(self.store.knowledge.delete_template, row["id"])
