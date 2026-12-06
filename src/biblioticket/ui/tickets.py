from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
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

from .work import perform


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


class Editor(QDialog):
    def __init__(self, service, record, parent):
        super().__init__(parent)
        self.service = service
        self.record = record or {}
        self.fields = {}
        self.setWindowTitle("Editar ticket" if record else "Nuevo ticket")
        self.resize(650, 640)
        box = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        panel = QWidget()
        form = QFormLayout(panel)
        scroll.setWidget(panel)
        box.addWidget(scroll)
        self.person = QComboBox()
        self.person.setEditable(True)
        self.person.setInsertPolicy(QComboBox.NoInsert)
        self.person.addItem("Nuevo solicitante", None)
        for p in service.rows("solicitantes"):
            self.person.addItem(
                " · ".join(str(p[k]) for k in PERSON if p[k]) + f" ({p['id']})", p["id"]
            )
        self.person.completer().setFilterMode(Qt.MatchContains)
        form.addRow("Catálogo de solicitantes", self.person)
        for field in FIELDS:
            if field in ("principal", "tipo", "subtipo", "estado", "prioridad"):
                widget = QComboBox()
                if field in ("principal", "tipo", "subtipo"):
                    widget.setEditable(True)
                    widget.setInsertPolicy(QComboBox.NoInsert)
                    widget.completer().setFilterMode(Qt.MatchContains)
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
                widget.setFixedHeight(75)
                widget.setPlainText(self.record.get(field) or "")
            else:
                widget = QLineEdit(self.record.get(field) or "")
            self.fields[field] = widget
            form.addRow(field.replace("_", " ").capitalize(), widget)
        if self.record.get("historico"):
            closure = QLineEdit(self.record.get("fecha_resolucion") or "")
            closure.setPlaceholderText("AAAA-MM-DD · desconocida")
            self.fields["fecha_resolucion"] = closure
            form.addRow("Fecha histórica de resolución", closure)
        self.fields["fecha_registro"].setPlaceholderText(
            "AAAA-MM-DD · desconocida"
            if self.record.get("historico")
            else "AAAA-MM-DD · hoy por defecto"
        )
        self.person.setCurrentIndex(
            max(0, self.person.findData(self.record.get("solicitante_id")))
        )
        self.person.currentIndexChanged.connect(self.fill_person)
        self.populate(0, True)
        for i, field in enumerate(("principal", "tipo")):
            self.fields[field].currentIndexChanged.connect(
                lambda _, index=i: self.populate(index + 1)
            )
        button(form, "Crear categoría…", self.new_category)
        controls = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        controls.accepted.connect(self.save)
        controls.rejected.connect(self.reject)
        box.addWidget(controls)
        self.initial = self.values()
        QShortcut(QKeySequence.Save, self, activated=self.save)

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
        rows = self.service.rows("solicitantes", id=self.person.currentData())
        for field in PERSON:
            self.fields[field].setText((rows[0][field] or "") if rows else "")

    def values(self):
        result = {}
        for f, w in self.fields.items():
            if isinstance(w, QComboBox):
                result[f] = (
                    w.currentText() if f in ("estado", "prioridad") else w.currentData()
                )
            else:
                result[f] = w.toPlainText() if isinstance(w, QTextEdit) else w.text()
        return result

    def reject(self):
        if self.values() == self.initial or ask(
            self, "Descartar cambios", "¿Descartar los cambios sin guardar?"
        ):
            super().reject()

    def save(self):
        for field in ("principal", "tipo", "subtipo"):
            selector = self.fields[field]
            if selector.currentText() != selector.itemText(selector.currentIndex()):
                show_error(self, ValueError("Seleccione una categoría del catálogo."))
                return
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
            saved = perform(
                self,
                self.service.save,
                v,
                self.record.get("id"),
                person=self.person.currentData() or 0,
                version=self.record.get("version"),
                reason=reason,
                confirmed=confirmed,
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
        self.resize(840, 540)
        layout = QVBoxLayout(self)
        QShortcut(QKeySequence.New, self, activated=lambda: self.action(self.new))
        self.trash = QCheckBox("Mostrar papelera")
        layout.addWidget(self.trash)
        self.list = QListWidget()
        layout.addWidget(self.list)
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
            layout.addLayout(row)
            for label, fn in actions:
                button(row, label, lambda _, f=fn: self.action(f))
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
        for field in ("solicitud", "resolucion"):
            button(
                layout,
                "Copiar " + field,
                lambda _, f=field: QApplication.clipboard().setText(t[f] or ""),
            )
        history = QListWidget()
        for h in self.s.rows("historial_tickets", ticket_id=t["id"]):
            history.addItem(f"{h['fecha']} · {h['accion']} {h['detalle']}")
        layout.addWidget(history)
        dialog.resize(720, 540)
        dialog.exec()

    def catalogs(self):
        edit_catalogs(self, self.s)

    def evidences(self):
        t = self.selected()
        if t["eliminado_en"]:
            raise ValueError("Restaure primero el ticket.")
        EvidenceDialog(self.s, t, self).exec()


class EvidenceDialog(QDialog):
    def __init__(self, service, t, parent):
        super().__init__(parent)
        self.s = service
        self.t = t
        self.setWindowTitle("Evidencias")
        self.setAcceptDrops(True)
        QShortcut(QKeySequence.Paste, self, activated=lambda: self.action(self.paste))
        layout = QVBoxLayout(self)
        self.list = QListWidget()
        layout.addWidget(self.list)
        for label, fn in (
            ("Seleccionar imagen…", self.choose),
            ("Límite de tamaño…", self.limit),
            ("Pegar imagen", self.paste),
            ("Abrir vista previa", self.preview),
            ("Abrir archivo local", self.open_local),
            ("Renombrar", lambda: self.change(False)),
            ("Retirar", lambda: self.change(True)),
        ):
            button(layout, label, lambda _, f=fn: self.action(f))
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
            self, "Imagen", "", "Imágenes (*.png *.jpg *.jpeg *.webp)"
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
            raise ValueError("Seleccione una imagen.")
        return self.rows[self.list.currentRow()]

    def change(self, remove):
        r = self.current()
        if remove:
            if not ask(self, "Retirar evidencia", "¿Retirar esta imagen del ticket?"):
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
        path = self.s.evidence_path(self.t["codigo"], e["archivo"])
        if digest(path.read_bytes()) != e["sha256"]:
            raise ValueError("El archivo ha cambiado. Revise el respaldo.")
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            raise ValueError("Windows no pudo abrir la imagen.")

    def preview(self):
        e = self.current()
        pix = QPixmap(str(self.s.evidence_path(self.t["codigo"], e["archivo"])))
        dialog = QDialog(self)
        layout = QVBoxLayout(dialog)
        area = QScrollArea()
        label = QLabel()
        label.setPixmap(pix)
        area.setWidget(label)
        layout.addWidget(area)
        for factor in (0.5, 1, 2):

            def zoom(_, scale=factor):
                label.setPixmap(
                    pix.scaled(
                        pix.size() * scale, Qt.KeepAspectRatio, Qt.SmoothTransformation
                    )
                )
                label.adjustSize()

            button(layout, f"{factor * 100:g} %", zoom)
        dialog.resize(640, 480)
        dialog.exec()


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
