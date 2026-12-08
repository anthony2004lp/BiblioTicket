from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy.exc import SQLAlchemyError

from biblioticket.application.tickets import PendingFilesError
from biblioticket.domain.ticket import (
    FIELDS,
    LEVELS,
    PERSON,
    PRIORITIES,
    STATES,
    TEXT,
)
from biblioticket.infrastructure.filesystem import checked
from biblioticket.infrastructure.ticket_files import digest
from biblioticket.infrastructure.word_documents import DOCX_MIME, document_text
from biblioticket.infrastructure.workbooks import XLSX_MIME, open_evidence_workbook

from .design import ApplicantPicker, ChoiceBox, fit_dialog
from .work import perform

EVIDENCE_FILTER = "Evidencias (*.docx *.xlsx *.png *.jpg *.jpeg *.webp)"


def ask(parent, title, message):
    return QMessageBox.question(parent, title, message) == QMessageBox.Yes


def button(layout, label, fn):
    b = QPushButton(label)
    b.clicked.connect(fn)
    layout.addWidget(b)
    return b


def show_error(parent, exc):
    message = (
        str(exc)
        if isinstance(exc, ValueError)
        else (
            "Error de disco. Revise el espacio, los permisos y las operaciones pendientes."
            if isinstance(exc, OSError)
            else "Operación rechazada. Revise el código único y la clasificación."
        )
    )
    QMessageBox.warning(parent, "BiblioTicket", message)


class TicketTemplateDialog(QDialog):
    def __init__(self, templates, parent):
        super().__init__(parent)
        self.setWindowTitle("Usar plantilla")
        fit_dialog(self, 640, 440)
        layout = QVBoxLayout(self)
        fields = QFormLayout()
        self.templates = ChoiceBox()
        for template in sorted(templates, key=lambda row: (row["titulo"].casefold(), row["id"])):
            label = template["titulo"]
            if template["categoria"]:
                label += f" · {template['categoria']}"
            self.templates.addItem(label, template["contenido"])
        fields.addRow("&Plantilla", self.templates)
        self.target = ChoiceBox()
        for key, label in (
            ("solicitud", "Solicitud"),
            ("diagnostico", "Diagnóstico"),
            ("resolucion", "Resolución"),
        ):
            self.target.addItem(label, key)
        fields.addRow("&Aplicar en", self.target)
        layout.addLayout(fields)

        self.preview = QPlainTextEdit()
        self.preview.setAccessibleName("Vista previa de la plantilla")
        self.preview.setReadOnly(True)
        self.templates.currentIndexChanged.connect(self.show_preview)
        self.show_preview()
        layout.addWidget(self.preview, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Aplicar plantilla")
        buttons.button(QDialogButtonBox.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def show_preview(self):
        self.preview.setPlainText(self.templates.currentData() or "")


class Editor(QDialog):
    edit_attachments = True
    offer_templates = True

    def __init__(self, service, record, parent):
        super().__init__(parent)
        self.service = service
        self.record = record or {}
        self.fields = {}
        self.setWindowTitle("Editar ticket" if record else "Nuevo ticket")
        fit_dialog(self, 920, 620)
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 16, 16, 16)
        box.setSpacing(12)

        tabs = QTabWidget()
        self.tabs = tabs
        box.addWidget(tabs, 1)
        forms = []
        for title in ("Solicitante", "Clasificación", "Solicitud", "Resolución"):
            page = QWidget()
            form = QFormLayout(page)
            form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
            form.setSpacing(8)
            tabs.addTab(page, title)
            forms.append(form)
        person_form, class_form, request_form, closure_form = forms

        self.person = ApplicantPicker(service.rows("solicitantes"))
        person_form.addRow("Catálogo de solicitantes", self.person)
        catalog_hint = QLabel(
            "Elija con clic o con las flechas y Enter. Para un solicitante nuevo, "
            "complete los campos manualmente."
        )
        catalog_hint.setObjectName("Subtitle")
        catalog_hint.setWordWrap(True)
        person_form.addRow("", catalog_hint)

        for field in ("codigo", *(f for f in FIELDS if f != "codigo")):
            if field in ("principal", "tipo", "subtipo", "estado", "prioridad"):
                widget = ChoiceBox()
                if field in ("estado", "prioridad"):
                    widget.addItems(STATES if field == "estado" else PRIORITIES)
                    if field == "estado" and self.record.get("historico"):
                        widget.addItem("Por confirmar")
                    widget.setCurrentText(
                        self.record.get(
                            field, "Pendiente" if field == "estado" else "Media"
                        )
                    )
            elif field in TEXT and field not in ("asunto", "palabras_clave"):
                widget = QTextEdit()
                widget.setAcceptRichText(False)
                widget.setMinimumHeight(44)
                widget.setPlainText(self.record.get(field) or "")
            else:
                widget = QLineEdit(self.record.get(field) or "")
            self.fields[field] = widget

            label_text = field.replace("_", " ").capitalize()
            if field in ("codigo", *PERSON):
                person_form.addRow(label_text, widget)
            elif field in (
                "principal",
                "tipo",
                "subtipo",
                "estado",
                "prioridad",
                "fecha_registro",
            ):
                class_form.addRow(label_text, widget)
            else:
                form = request_form if field in ("asunto", "solicitud", "palabras_clave") else closure_form
                form.addRow(label_text, widget)

        if self.record.get("historico"):
            closure = QLineEdit(self.record.get("fecha_resolucion") or "")
            closure.setPlaceholderText("AAAA-MM-DD · desconocida")
            self.fields["fecha_resolucion"] = closure
            class_form.addRow("Fecha histórica de resolución", closure)
        self.fields["fecha_registro"].setPlaceholderText(
            "AAAA-MM-DD · desconocida"
            if self.record.get("historico")
            else "AAAA-MM-DD · ahora por defecto"
        )
        self.person.select(self.record.get("solicitante_id"))
        self.person.selected.connect(self.fill_person)
        self.populate(0, True)
        for i, field in enumerate(("principal", "tipo")):
            self.fields[field].currentIndexChanged.connect(
                lambda _, index=i: self.populate(index + 1)
            )
        cat_btn = QPushButton("Crear categoría…")
        cat_btn.setObjectName("Secondary")
        cat_btn.clicked.connect(self.new_category)
        class_form.addRow("", cat_btn)

        if self.edit_attachments:
            panel = QWidget()
            evidence_layout = QVBoxLayout(panel)
            evidence_hint = QLabel(
                "Adjunte DOCX, XLSX o imágenes PNG/JPG/WEBP. Para cambiar una "
                "evidencia existente, selecciónela y use «Reemplazar…»."
            )
            evidence_hint.setObjectName("Subtitle")
            evidence_hint.setWordWrap(True)
            evidence_layout.addWidget(evidence_hint)
            self.files = QListWidget()
            evidence_layout.addWidget(self.files)
            if self.record.get("id"):
                for e in service.rows("evidencias", ticket_id=self.record["id"], eliminado_en=None):
                    item = QListWidgetItem(e["nombre_visible"], self.files)
                    item.setData(Qt.UserRole, e["id"])
                    item.setData(Qt.UserRole + 1, e["nombre_visible"])
            actions = QHBoxLayout()
            button(actions, "Adjuntar archivos…", self.choose_files)
            replace = button(actions, "Reemplazar…", lambda: self.choose_files(True))
            undo = button(actions, "Deshacer cambio", self.undo_file)
            def update_buttons():
                item = self.files.currentItem()
                replace.setEnabled(item is not None)
                undo.setEnabled(bool(item and item.data(Qt.UserRole + 2)))
            self.files.itemSelectionChanged.connect(update_buttons)
            self.files.itemChanged.connect(update_buttons)
            update_buttons()
            evidence_layout.addLayout(actions)
            tabs.addTab(panel, "Evidencias")

        controls = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        save_btn = controls.button(QDialogButtonBox.Save)
        if save_btn:
            save_btn.setObjectName("Primary")
            save_btn.setText("Guardar")
        cancel_btn = controls.button(QDialogButtonBox.Cancel)
        if cancel_btn:
            cancel_btn.setText("Cancelar")
        controls.accepted.connect(self.save)
        controls.rejected.connect(self.reject)
        footer = QHBoxLayout()
        if self.offer_templates:
            button(footer, "Usar plantilla…", self.use_template)
        footer.addWidget(controls, 1)
        box.addLayout(footer)
        self.initial = self.values()
        QShortcut(QKeySequence.Save, self, activated=self.save)

    def use_template(self):
        try:
            templates = self.service.store.knowledge.templates()
        except SQLAlchemyError as exc:
            show_error(self, exc)
            return
        if not templates:
            show_error(self, ValueError("Cree una plantilla en Biblioteca para usarla aquí."))
            return
        dialog = TicketTemplateDialog(templates, self)
        if dialog.exec() != QDialog.Accepted:
            return
        field = self.fields[dialog.target.currentData()]
        content = dialog.templates.currentData()
        current = field.toPlainText()
        if current == content:
            return
        label = dialog.target.currentText()
        if current and not ask(self, "Reemplazar texto", f"¿Reemplazar el texto de «{label}» por la plantilla?"):
            return
        self.tabs.setCurrentWidget(field.parentWidget())
        field.setFocus()
        field.selectAll()
        field.insertPlainText(content)

    def choose_files(self, replace=False):
        if replace:
            path, _ = QFileDialog.getOpenFileName(self, "Reemplazar evidencia", "", EVIDENCE_FILTER)
            paths = [path] if path else []
        else:
            paths, _ = QFileDialog.getOpenFileNames(self, "Adjuntar evidencias", "", EVIDENCE_FILTER)
        for path in paths:
            item = self.files.currentItem() if replace else QListWidgetItem(self.files)
            original = item.data(Qt.UserRole + 1)
            name = Path(path).name
            item.setText(f"{original} → {name}" if original else f"{name} (por adjuntar)")
            item.setData(Qt.UserRole + 2, path)
            self.files.setCurrentItem(item)

    def undo_file(self):
        item = self.files.currentItem()
        if item.data(Qt.UserRole) is None:
            self.files.takeItem(self.files.row(item))
        else:
            item.setText(item.data(Qt.UserRole + 1))
            item.setData(Qt.UserRole + 2, None)

    def attachments(self):
        if not self.edit_attachments:
            return []
        items = (self.files.item(i) for i in range(self.files.count()))
        return [(item.data(Qt.UserRole), item.data(Qt.UserRole + 2)) for item in items
                if item.data(Qt.UserRole + 2)]

    def populate(self, start, initial=False):
        fields = ("principal", "tipo", "subtipo")
        for i in range(start, 3):
            field = fields[i]
            widget = self.fields[field]
            widget.blockSignals(True)
            widget.clear()
            widget.addItem("Seleccione…", None)
            for cat in self.service.rows("categorias_" + LEVELS[i]):
                if (
                    not i or cat["padre"] == self.fields[fields[i - 1]].currentData()
                ) and (
                    cat["activo"] or initial and self.record.get(field) == cat["id"]
                ):
                    widget.addItem(cat["nombre"], cat["id"])
            if initial and self.record.get(field):
                widget.setCurrentIndex(widget.findData(self.record[field]))
            widget.blockSignals(False)

    def new_category(self):
        level, ok = QInputDialog.getItem(
            self, "Crear categoría", "Nivel", LEVELS, 0, False
        )
        if not ok:
            return
        i = LEVELS.index(level)
        fields = ("principal", "tipo", "subtipo")
        parent = self.fields[fields[i - 1]].currentData() if i else None
        name, ok = QInputDialog.getText(self, "Crear categoría", "Nombre")
        if ok:
            try:
                key = self.service.category(level, name, parent)
                self.populate(i)
                self.fields[fields[i]].setCurrentIndex(
                    self.fields[fields[i]].findData(key)
                )
            except (ValueError, SQLAlchemyError) as exc:
                show_error(self, exc)

    def fill_person(self):
        person = self.person.selected_data()
        rows = self.service.rows("solicitantes", id=person) if person else []
        for field in PERSON:
            self.fields[field].setText((rows[0][field] or "") if rows else "")

    def values(self):
        result = {}
        for f, w in self.fields.items():
            if isinstance(w, ChoiceBox):
                result[f] = (
                    w.currentText() if f in ("estado", "prioridad") else w.currentData()
                )
            else:
                result[f] = w.toPlainText() if isinstance(w, QTextEdit) else w.text()
        return result

    def reject(self):
        if (self.values() == self.initial and not self.attachments()) or ask(
            self, "Descartar cambios", "¿Descartar los cambios sin guardar?"
        ):
            super().reject()

    def save(self):
        v = self.values()
        reason = ""
        confirmed = False
        if v["estado"] != self.record.get("estado"):
            if v["estado"] == "Resuelto":
                confirmed = ask(
                    self, "Resolver", "¿Confirmar la resolución del ticket?"
                )
                if not confirmed:
                    return
            if v["estado"] == "Cancelado" or self.record.get("estado") in (
                "Resuelto",
                "Cancelado",
            ):
                reason, ok = QInputDialog.getText(self, "Cambio de estado", "Motivo")
                if not ok:
                    return
        try:
            self.person.clear_search()
            saved = perform(
                self,
                self.service.save,
                v,
                self.record.get("id"),
                person=self.person.selected_data() or 0,
                version=self.record.get("version"),
                reason=reason,
                confirmed=confirmed,
                attachments=self.attachments(),
            )
        except PendingFilesError as exc:
            show_error(self, exc)
            self.accept()
            return
        except (ValueError, OSError, SQLAlchemyError) as exc:
            show_error(self, exc)
            return
        if confirmed and ask(
            self,
            "Validar para biblioteca",
            "¿Revisó la ausencia de datos sensibles y desea validar la solución para reutilizarla?",
        ):
            try:
                perform(self, self.service.store.knowledge.validate, saved)
            except (ValueError, OSError, SQLAlchemyError) as exc:
                show_error(self, exc)
        self.accept()


class TicketDesk(QDialog):
    def __init__(self, service, parent):
        super().__init__(parent)
        self.s = service
        self.setWindowTitle("Tickets")
        fit_dialog(self, 860, 560)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        QShortcut(QKeySequence.New, self, activated=lambda: self.action(self.new))

        top = QHBoxLayout()
        title = QLabel("Tickets")
        title.setObjectName("Title")
        top.addWidget(title)
        top.addStretch()
        self.trash = QCheckBox("Mostrar papelera")
        top.addWidget(self.trash)
        layout.addLayout(top)

        self.list = QListWidget()
        self.list.setAlternatingRowColors(True)
        layout.addWidget(self.list, 1)
        self.trash.toggled.connect(self.refresh)
        for actions in (
            (
                ("Nuevo", self.new),
                ("Editar", self.edit),
                ("Detalle e historial", self.detail),
                ("Papelera / restaurar", self.remove),
            ),
            (
                ("Evidencias", self.evidences),
                ("Sincronizar Markdown", self.sync),
                ("Catálogos", self.catalogs),
            ),
        ):
            row = QHBoxLayout()
            row.setSpacing(8)
            layout.addLayout(row)
            for label, fn in actions:
                btn = button(row, label, lambda _, f=fn: self.action(f))
                if label == "Nuevo":
                    btn.setObjectName("Primary")
                elif label == "Papelera / restaurar":
                    btn.setObjectName("Danger")
        self.refresh()

    def action(self, fn):
        try:
            fn()
        except (ValueError, OSError, SQLAlchemyError) as exc:
            show_error(self, exc)
        self.refresh()

    def refresh(self):
        index = self.list.currentRow()
        self.list.clear()
        pending = set(self.s.pending())
        for t in self.s.rows("tickets"):
            if bool(t["eliminado_en"]) == self.trash.isChecked():
                item = QListWidgetItem(
                    f"{t['codigo']}   {t['nombre']}   {t['estado']}   {t['prioridad']}   {t['asunto'] or ''}"
                    + (" · Histórico por revisar" if t["revision_pendiente"] else "")
                    + (" · Sincronización pendiente" if t["id"] in pending else "")
                )
                item.setData(Qt.UserRole, t["id"])
                self.list.addItem(item)
        self.list.setCurrentRow(min(max(index, 0), self.list.count() - 1))

    def selected(self):
        if not self.list.currentItem():
            raise ValueError("Seleccione un ticket.")
        return self.s.rows("tickets", id=self.list.currentItem().data(Qt.UserRole))[0]

    def new(self):
        Editor(self.s, None, self).exec()

    def edit(self):
        t = self.selected()
        if t["eliminado_en"]:
            raise ValueError("Restaure primero el ticket.")
        if t["id"] in self.s.pending():
            raise ValueError("Complete la sincronización pendiente antes de editar.")
        Editor(self.s, t, self).exec()

    def remove(self):
        t = self.selected()
        action = "Restaurar" if t["eliminado_en"] else "Enviar a papelera"
        if ask(self, action, f"¿{action} {t['codigo']}?"):
            perform(self, self.s.trash, t["id"], not t["eliminado_en"])

    def sync(self):
        t = self.selected()
        try:
            perform(self, self.s.sync, t["id"])
        except ValueError as exc:
            if "Markdown modificado" in str(exc) and ask(
                self,
                "Cambio externo",
                "¿Conservar una copia externa y regenerar desde la base?",
            ):
                perform(self, self.s.sync, t["id"], preserve=True)
            else:
                raise

    def detail(self):
        t = self.selected()
        path = checked(self.s.folder(t["codigo"]) / "ticket.md")
        dialog = QDialog(self)
        dialog.setWindowTitle(t["codigo"])
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        text = QTextEdit()
        text.setReadOnly(True)
        if path.exists() and digest(path.read_bytes()) != t["md_hash"]:
            QMessageBox.warning(
                self,
                "Markdown externo",
                "El archivo ha cambiado. Use Sincronizar Markdown para conservar una copia y regenerarlo.",
            )
        text.setPlainText(
            path.read_text(encoding="utf8") if path.exists() else "Markdown pendiente"
        )
        layout.addWidget(text)
        copy_bar = QHBoxLayout()
        for field in ("solicitud", "resolucion"):
            btn = button(
                copy_bar,
                "Copiar " + field,
                lambda _, f=field: QApplication.clipboard().setText(t[f] or ""),
            )
            btn.setObjectName("Secondary")
        copy_bar.addStretch()
        layout.addLayout(copy_bar)
        history = QListWidget()
        history.setAlternatingRowColors(True)
        for h in self.s.rows("historial_tickets", ticket_id=t["id"]):
            history.addItem(f"{h['fecha']} · {h['accion']} {h['detalle']}")
        layout.addWidget(history)
        fit_dialog(dialog, 740, 560)
        dialog.exec()

    def catalogs(self):
        edit_catalogs(self, self.s)

    def evidences(self):
        t = self.selected()
        if t["eliminado_en"]:
            raise ValueError("Restaure primero el ticket.")
        EvidenceDialog(self.s, t, self).exec()


class EvidenceDialog(QDialog):
    def __init__(self, service, t, parent, *, read_only=False):
        super().__init__(parent)
        self.s = service
        self.t = t
        self.setWindowTitle(f"Evidencias · {t['codigo']}")
        fit_dialog(self, 620, 440)
        self.setAcceptDrops(not read_only)
        if not read_only:
            QShortcut(QKeySequence.Paste, self, activated=lambda: self.action(self.paste))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        drop_zone = QFrame()
        drop_zone.setObjectName("DropZone")
        dz_layout = QVBoxLayout(drop_zone)
        dz_layout.setContentsMargins(12, 10, 12, 10)
        dz_label = QLabel(
            "Arrastre un DOCX, XLSX o una imagen PNG/JPG/WEBP. Use Ctrl+V para pegar una imagen."
        )
        dz_label.setObjectName("Subtitle")
        dz_label.setAlignment(Qt.AlignCenter)
        dz_label.setWordWrap(True)
        dz_layout.addWidget(dz_label)
        layout.addWidget(drop_zone)
        drop_zone.setVisible(not read_only)

        body = QHBoxLayout()
        body.setSpacing(12)
        self.list = QListWidget()
        self.list.setAlternatingRowColors(True)
        self.list.itemDoubleClicked.connect(lambda _: self.action(self.preview))
        body.addWidget(self.list, 1)

        side = QVBoxLayout()
        side.setSpacing(8)
        for label, fn in (
            ("Adjuntar archivo…", self.choose),
            ("Pegar imagen", self.paste),
            ("Abrir vista previa", self.preview),
            ("Abrir archivo local", self.open_local),
            ("Renombrar", lambda: self.change(False)),
            ("Límite de tamaño…", self.limit),
            ("Retirar", lambda: self.change(True)),
        ):
            if read_only and fn not in (self.preview, self.open_local):
                continue
            btn = button(side, label, lambda _, f=fn: self.action(f))
            if label == "Adjuntar archivo…":
                btn.setObjectName("Primary")
            elif label == "Pegar imagen":
                btn.setObjectName("Secondary")
            elif label == "Retirar":
                btn.setObjectName("Danger")
        side.addStretch()
        body.addLayout(side)
        layout.addLayout(body, 1)
        self.refresh()

    def refresh(self):
        self.rows = self.s.rows("evidencias", ticket_id=self.t["id"], eliminado_en=None)
        self.list.clear()
        self.list.addItems([r["nombre_visible"] for r in self.rows])
        self.list.setCurrentRow(0)

    def action(self, fn):
        try:
            fn()
        except (OSError, ValueError, SQLAlchemyError) as exc:
            show_error(self, exc)
        self.refresh()

    def limit(self):
        mb, ok = QInputDialog.getInt(
            self,
            "Evidencias",
            "Límite por imagen (MB)",
            self.s.image_limit() // 1024**2,
            1,
            100,
        )
        if ok:
            self.s.set_image_limit(mb)

    def file(self, path):
        perform(self, self.attach_file, path)

    def attach_file(self, path):
        with checked(Path(path)).open("rb") as stream:
            self.s.attach(
                self.t["id"], Path(path).name, stream.read(self.s.image_limit() + 1)
            )

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Adjuntar evidencia", "", EVIDENCE_FILTER
        )
        if path:
            self.file(path)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        for url in event.mimeData().urls():
            if url.isLocalFile():
                self.action(lambda u=url: self.file(u.toLocalFile()))

    def paste(self):
        image = QApplication.clipboard().image()
        if image.isNull():
            raise ValueError("Copie una imagen al portapapeles.")
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.WriteOnly)
        image.save(buffer, "PNG")
        perform(self, self.s.attach, self.t["id"], "captura.png", bytes(data))

    def current(self):
        if self.list.currentRow() < 0:
            raise ValueError("Seleccione una evidencia.")
        return self.rows[self.list.currentRow()]

    def change(self, remove):
        r = self.current()
        if remove:
            if not ask(self, "Retirar evidencia", "¿Retirar esta evidencia del ticket?"):
                return
            name = None
        else:
            name, ok = QInputDialog.getText(
                self, "Evidencia", "Nombre visible", text=r["nombre_visible"]
            )
            if not ok:
                return
        perform(self, self.s.change_evidence, self.t["id"], r["id"], name)

    def open_local(self):
        e = self.current()
        if e["mime"] == XLSX_MIME:
            self.preview()
            return
        path = self.s.evidence_path(self.t["codigo"], e["archivo"])
        if digest(path.read_bytes()) != e["sha256"]:
            raise ValueError("El archivo ha cambiado. Revise el respaldo.")
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            raise ValueError("Windows no pudo abrir la evidencia.")

    def preview(self):
        e = self.current()
        data = self.s.evidence_path(self.t["codigo"], e["archivo"]).read_bytes()
        if digest(data) != e["sha256"]:
            raise ValueError("El archivo ha cambiado. Revise el respaldo.")
        if e["mime"] == XLSX_MIME:
            self.preview_workbook(e["nombre_visible"], data)
            return
        if e["mime"] == DOCX_MIME:
            dialog = QDialog(self)
            dialog.setWindowTitle(e["nombre_visible"])
            layout = QVBoxLayout(dialog)
            view = QTextEdit()
            view.setReadOnly(True)
            view.setPlainText(document_text(data) or "El documento no contiene texto en el cuerpo.")
            layout.addWidget(view)
            button(layout, "Cerrar", dialog.accept)
            fit_dialog(dialog, 740, 520)
            dialog.exec()
            return
        pix = QPixmap()
        if not pix.loadFromData(data):
            raise ValueError("No se pudo mostrar esta imagen.")
        dialog = QDialog(self)
        dialog.setWindowTitle(e["nombre_visible"])
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)
        area = QScrollArea()
        label = QLabel()
        label.setPixmap(pix)
        area.setWidget(label)
        layout.addWidget(area, 1)
        zoom_bar = QHBoxLayout()
        for factor in (0.5, 1, 2):

            def zoom(_, scale=factor):
                label.setPixmap(
                    pix.scaled(
                        pix.size() * scale, Qt.KeepAspectRatio, Qt.SmoothTransformation
                    )
                )
                label.adjustSize()

            button(zoom_bar, f"{factor * 100:g} %", zoom)
        zoom_bar.addStretch()
        button(zoom_bar, "Cerrar", dialog.accept)
        layout.addLayout(zoom_bar)
        fit_dialog(dialog, 680, 520)
        dialog.exec()

    def preview_workbook(self, title, data):
        from openpyxl.utils import get_column_letter
        from PySide6.QtWidgets import QAbstractItemView, QTableWidget, QTableWidgetItem

        book = open_evidence_workbook(data)
        try:
            dialog = QDialog(self)
            dialog.setWindowTitle(title)
            layout = QVBoxLayout(dialog)
            layout.addWidget(QLabel("Vista previa · primeras 100 filas y 20 columnas de cada hoja"))
            sheets = ChoiceBox()
            sheets.addItems([sheet.title for sheet in book.worksheets])
            layout.addWidget(sheets)
            table = QTableWidget()
            table.setEditTriggers(QAbstractItemView.NoEditTriggers)
            layout.addWidget(table)

            def show_sheet(name):
                sheet = book[name]
                columns = min(sheet.max_column or 20, 20)
                table.clearContents()
                table.setRowCount(0)
                table.setColumnCount(columns)
                table.setHorizontalHeaderLabels([get_column_letter(i + 1) for i in range(columns)])
                for row, values in enumerate(sheet.iter_rows(
                    max_row=min(sheet.max_row or 100, 100), max_col=columns, values_only=True
                )):
                    table.insertRow(row)
                    for col, value in enumerate(values):
                        if value is not None:
                            table.setItem(row, col, QTableWidgetItem(str(value)))

            sheets.currentTextChanged.connect(show_sheet)
            show_sheet(sheets.currentText())
            button(layout, "Cerrar", dialog.accept)
            fit_dialog(dialog, 840, 520)
            dialog.exec()
        finally:
            book.close()


def edit_catalogs(self, service):
    level, ok = QInputDialog.getItem(
        self, "Catálogos", "Catálogo", (*LEVELS, "solicitantes"), 0, False
    )
    if not ok:
        return
    table = "categorias_" + level if level != "solicitantes" else level
    rows = service.rows(table)
    labels = [f"{r['id']} · {r['nombre']}" for r in rows]
    label, ok = QInputDialog.getItem(self, "Catálogos", "Registro", labels, 0, True)
    if not ok or label not in labels:
        return
    r = rows[labels.index(label)]
    if level == "solicitantes":
        action, ok = QInputDialog.getItem(
            self,
            "Solicitante",
            "Acción",
            ("Editar", "Historial de tickets"),
            0,
            False,
        )
        if not ok:
            return
        if action == "Historial de tickets":
            records = service.rows("tickets", solicitante_id=r["id"])
            QMessageBox.information(
                self,
                "Historial de tickets",
                "\n".join(t["codigo"] + " · " + t["estado"] for t in records)
                or "Sin tickets",
            )
            return
        values = {}
        for f in PERSON:
            values[f], ok = QInputDialog.getText(
                self, "Editar solicitante", f, text=r[f] or ""
            )
            if not ok:
                return
        service.edit_person(r["id"], values)
        return
    field = {"principales": "principal"}.get(level, level)
    count = len(service.rows("tickets", **{field: r["id"]}))
    name, ok = QInputDialog.getText(
        self, "Editar categoría", f"Nombre · {count} tickets", text=r["nombre"]
    )
    if ok:
        active = ask(
            self, "Disponibilidad", "¿Habilitar esta categoría para nuevas altas?"
        )
        perform(self, service.category, level, name, key=r["id"], active=active)
