"""Biblioteca validada, procedimientos y plantillas."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy.exc import SQLAlchemyError

from .design import ChoiceBox, fit_dialog, make_card
from .tickets import ask, button, show_error
from .work import perform


class ProcedureDialog(QDialog):
    def __init__(self, values=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Procedimiento")
        fit_dialog(self, 660, 540)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)
        card, card_box = make_card("SectionCard")
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        form.setSpacing(10)
        self.title = QLineEdit((values or {}).get("titulo", ""))
        self.category = QLineEdit((values or {}).get("categoria", "") or "")
        self.state = ChoiceBox()
        self.state.addItems(["Borrador", "Validado"])
        self.state.setCurrentText((values or {}).get("estado_validacion", "Borrador"))
        self.content = QPlainTextEdit((values or {}).get("contenido", ""))
        form.addRow("Título", self.title)
        form.addRow("Categoría", self.category)
        form.addRow("Validación", self.state)
        form.addRow("Contenido", self.content)
        card_box.addLayout(form)
        layout.addWidget(card, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        save_btn = buttons.button(QDialogButtonBox.Save)
        if save_btn:
            save_btn.setObjectName("Primary")
            save_btn.setText("Guardar")
        cancel_btn = buttons.button(QDialogButtonBox.Cancel)
        if cancel_btn:
            cancel_btn.setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def values(self):
        return {
            "titulo": self.title.text(),
            "categoria": self.category.text(),
            "estado_validacion": self.state.currentText(),
            "contenido": self.content.toPlainText(),
        }


class TemplateDialog(QDialog):
    def __init__(self, values=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Plantilla")
        fit_dialog(self, 620, 480)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)
        card, card_box = make_card("SectionCard")
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        form.setSpacing(10)
        self.title = QLineEdit((values or {}).get("titulo", ""))
        self.category = QLineEdit((values or {}).get("categoria", "") or "")
        self.content = QPlainTextEdit((values or {}).get("contenido", ""))
        form.addRow("Título", self.title)
        form.addRow("Categoría", self.category)
        form.addRow("Contenido", self.content)
        card_box.addLayout(form)
        layout.addWidget(card, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        save_btn = buttons.button(QDialogButtonBox.Save)
        if save_btn:
            save_btn.setObjectName("Primary")
            save_btn.setText("Guardar")
        cancel_btn = buttons.button(QDialogButtonBox.Cancel)
        if cancel_btn:
            cancel_btn.setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def values(self):
        return {
            "titulo": self.title.text(),
            "categoria": self.category.text(),
            "contenido": self.content.toPlainText(),
            "activo": 1,
        }


class LibraryPage(QWidget):
    def __init__(self, store, window):
        super().__init__()
        self.store = store
        self.main_window = window
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        top = QHBoxLayout()
        header = QVBoxLayout()
        header.setSpacing(2)
        title = QLabel("Biblioteca")
        title.setObjectName("Title")
        header.addWidget(title)
        subtitle = QLabel(
            "Solo las fuentes revisadas y validadas se usan como antecedente. "
            "Retirar, reabrir o editar invalida la fuente."
        )
        subtitle.setObjectName("Subtitle")
        subtitle.setWordWrap(True)
        header.addWidget(subtitle)
        top.addLayout(header, 1)

        proc_btn = button(top, "+ Nuevo procedimiento", self.new_procedure)
        proc_btn.setObjectName("Secondary")
        tmpl_btn = button(top, "+ Nueva plantilla", self.new_template)
        tmpl_btn.setObjectName("Secondary")
        layout.addLayout(top)

        filter_card, filter_box = make_card("FilterCard", margins=(14, 12, 14, 12), spacing=8)
        search = QHBoxLayout()
        search.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar en conocimiento validado…")
        self.search.setClearButtonEnabled(True)
        self.search.returnPressed.connect(self.refresh)
        search.addWidget(self.search, 2)
        self.category = ChoiceBox()
        self.tag = QLineEdit()
        self.tag.setPlaceholderText("Etiqueta de ticket")
        self.tag.setClearButtonEnabled(True)
        search.addWidget(self.category, 1)
        search.addWidget(self.tag, 1)
        search_btn = button(search, "Buscar", self.refresh)
        search_btn.setObjectName("Primary")
        button(search, "Actualizar", self.refresh)
        self.category.currentIndexChanged.connect(self.refresh)
        self.tag.returnPressed.connect(self.refresh)
        filter_box.addLayout(search)
        layout.addWidget(filter_card)

        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        self.tickets = self.list_tab("Tickets validados", self.revoke)
        self.procedures = self.list_tab("Procedimientos", self.procedure_action)
        self.templates = self.list_tab("Plantillas", self.template_action)
        self.favorites = self.list_tab("Favoritos", self.favorite_action)
        self.refresh()

    def list_tab(self, title, action):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)
        listing = QListWidget()
        listing.setAlternatingRowColors(True)
        listing.itemDoubleClicked.connect(lambda _: self.open_current(widget))
        layout.addWidget(listing, 1)
        bar = QHBoxLayout()
        bar.setSpacing(8)
        open_btn = button(bar, "Abrir", lambda: self.open_current(widget))
        open_btn.setObjectName("Secondary")
        copy_btn = button(bar, "Copiar", lambda: self.copy_current(widget))
        action_btn = button(bar, "Acción", lambda: action(widget))
        bar.addStretch()
        layout.addLayout(bar)
        for control in (open_btn, copy_btn, action_btn):
            control.setEnabled(False)
            listing.currentItemChanged.connect(
                lambda item, _, b=control: b.setEnabled(
                    bool(item and item.data(Qt.UserRole))
                )
            )
        widget.listing = listing
        widget.title = title
        self.tabs.addTab(widget, title)
        return widget

    def current(self, widget):
        item = widget.listing.currentItem()
        if not item:
            raise ValueError("Seleccione una fila.")
        return item.data(Qt.UserRole)

    def refresh(self):
        text = self.search.text().strip()
        selected = self.category.currentData()
        self.category.blockSignals(True)
        self.category.clear()
        self.category.addItem("Todas las principales", None)
        for row in self.store.search.categories("principales"):
            self.category.addItem(row["nombre"], row["id"])
        self.category.setCurrentIndex(max(0, self.category.findData(selected)))
        self.category.blockSignals(False)
        selected = self.category.currentData()
        tag = self.tag.text().strip()
        eligible = None
        if selected or tag:
            eligible = {
                r["id"]
                for r in self.store.search.tickets(
                    principal=selected, tag=tag, limit=-1
                )
            }
        data = self.store.knowledge.library(text)
        self.tickets.listing.clear()
        for row in data["tickets"]:
            if eligible is not None and row["fuente_id"] not in eligible:
                continue
            self.tickets.listing.addItem(
                f"{row['codigo']} · {row['categoria']} · {row['titulo']}"
            )
            self.tickets.listing.item(self.tickets.listing.count() - 1).setData(
                Qt.UserRole, ("ticket", row["fuente_id"], row["texto"])
            )
        if not self.tickets.listing.count():
            self.tickets.listing.addItem("Sin tickets validados.")
        self.procedures.listing.clear()
        for row in self.store.knowledge.procedures(validated_only=False):
            if (
                selected
                and self.category.currentText().casefold()
                != (row["categoria"] or "").casefold()
            ):
                continue
            if (
                text.casefold()
                not in " ".join(
                    str(row[k] or "") for k in ("titulo", "contenido", "categoria")
                ).casefold()
            ):
                continue
            suffix = "" if row["estado_validacion"] == "Validado" else " (borrador)"
            self.procedures.listing.addItem(row["titulo"] + suffix)
            self.procedures.listing.item(self.procedures.listing.count() - 1).setData(
                Qt.UserRole, ("procedure", row["id"], row["contenido"])
            )
        if not self.procedures.listing.count():
            self.procedures.listing.addItem("Sin procedimientos.")
        self.templates.listing.clear()
        for row in self.store.knowledge.templates():
            if (
                selected
                and self.category.currentText().casefold()
                != (row["categoria"] or "").casefold()
            ):
                continue
            if (
                text.casefold()
                not in " ".join(
                    str(row[k] or "") for k in ("titulo", "contenido", "categoria")
                ).casefold()
            ):
                continue
            self.templates.listing.addItem(row["titulo"])
            self.templates.listing.item(self.templates.listing.count() - 1).setData(
                Qt.UserRole, ("template", row["id"], row["contenido"])
            )
        if not self.templates.listing.count():
            self.templates.listing.addItem("Sin plantillas.")
        self.favorites.listing.clear()
        for key in self.store.knowledge.favorites():
            rows = self.store.tickets.rows("tickets", id=key)
            if eligible is not None and key not in eligible:
                continue
            if (
                rows
                and text
                and text.casefold()
                not in " ".join(
                    str(rows[0][k] or "")
                    for k in ("codigo", "asunto", "solicitud", "nombre")
                ).casefold()
            ):
                continue
            if rows and not rows[0]["eliminado_en"]:
                self.favorites.listing.addItem(
                    f"{rows[0]['codigo']} · {rows[0]['asunto'] or rows[0]['nombre']}"
                )
                self.favorites.listing.item(self.favorites.listing.count() - 1).setData(
                    Qt.UserRole, ("ticket", key, rows[0]["solicitud"])
                )
        if not self.favorites.listing.count():
            self.favorites.listing.addItem("Sin favoritos.")

    def open_current(self, widget):
        kind, key, text = self.current(widget)
        if kind == "ticket":
            from .tickets_page import TicketDetail

            rows = self.store.tickets.rows("tickets", id=key)
            if rows:
                TicketDetail(self.store, rows[0], self).exec()
        else:
            self.preview(text)

    def preview(self, text):
        dialog = QDialog(self)
        dialog.setWindowTitle("Contenido")
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        view = QPlainTextEdit()
        view.setReadOnly(True)
        view.setPlainText(text or "")
        layout.addWidget(view, 1)
        bar = QHBoxLayout()
        bar.addStretch()
        close_btn = button(bar, "Cerrar", dialog.accept)
        close_btn.setObjectName("Primary")
        layout.addLayout(bar)
        fit_dialog(dialog, 700, 500)
        dialog.exec()

    def copy_current(self, widget):
        _, _, text = self.current(widget)
        QApplication.clipboard().setText(text or "")
        self.main_window.notify("Contenido copiado al portapapeles.")

    def revoke(self, widget):
        kind, key, _ = self.current(widget)
        if kind != "ticket":
            return
        if ask(self, "Biblioteca", "¿Retirar esta fuente de la biblioteca?"):
            perform(self, self.store.knowledge.revoke, key)
            self.refresh()

    def procedure_action(self, widget):
        kind, key, _ = self.current(widget)
        if kind != "procedure":
            return
        rows = [r for r in self.store.knowledge.procedures() if r["id"] == key]
        if not rows:
            return
        row = rows[0]
        choice, ok = QInputDialog.getItem(
            self,
            "Procedimiento",
            "Acción",
            ("Editar", "Validar", "Volver a borrador", "Eliminar"),
            0,
            False,
        )
        if not ok:
            return
        try:
            if choice == "Editar":
                dialog = ProcedureDialog(row, self)
                if dialog.exec() == QDialog.Accepted:
                    perform(
                        self, self.store.knowledge.save_procedure, dialog.values(), key
                    )
            elif choice in ("Validar", "Volver a borrador"):
                values = dict(row)
                values["estado_validacion"] = (
                    "Validado" if choice == "Validar" else "Borrador"
                )
                perform(self, self.store.knowledge.save_procedure, values, key)
            elif choice == "Eliminar" and ask(
                self, "Eliminar", "¿Retirar este procedimiento de la biblioteca?"
            ):
                perform(self, self.store.knowledge.delete_procedure, key)
        except (ValueError, OSError, SQLAlchemyError) as exc:
            show_error(self, exc)
        self.refresh()

    def template_action(self, widget):
        kind, key, _ = self.current(widget)
        if kind != "template":
            return
        rows = [r for r in self.store.knowledge.templates() if r["id"] == key]
        if not rows:
            return
        choice, ok = QInputDialog.getItem(
            self, "Plantilla", "Acción", ("Editar", "Desactivar"), 0, False
        )
        if not ok:
            return
        try:
            values = dict(rows[0])
            if choice == "Editar":
                dialog = TemplateDialog(values, self)
                if dialog.exec() == QDialog.Accepted:
                    perform(
                        self, self.store.knowledge.save_template, dialog.values(), key
                    )
            else:
                values["activo"] = 0
                perform(self, self.store.knowledge.save_template, values, key)
        except (ValueError, OSError, SQLAlchemyError) as exc:
            show_error(self, exc)
        self.refresh()

    def favorite_action(self, widget):
        kind, key, _ = self.current(widget)
        if kind == "ticket":
            perform(self, self.store.knowledge.toggle_favorite, key)
            self.refresh()

    def new_procedure(self):
        dialog = ProcedureDialog(parent=self)
        if dialog.exec() == QDialog.Accepted:
            perform(self, self.store.knowledge.save_procedure, dialog.values())
            self.refresh()

    def new_template(self):
        dialog = TemplateDialog(parent=self)
        if dialog.exec() == QDialog.Accepted:
            perform(self, self.store.knowledge.save_template, dialog.values())
            self.refresh()
