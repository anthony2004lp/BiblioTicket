from pathlib import Path
from threading import Event

from PySide6.QtCore import QEventLoop, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QPlainTextEdit,
    QProgressDialog,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)
from sqlalchemy.exc import SQLAlchemyError

from biblioticket.application.imports import Imports
from biblioticket.domain.ticket import LEVELS, PRIORITIES, STATES
from biblioticket.infrastructure.historical import IMAGES, safe_source

from .design import fit_dialog, make_card
from .tickets import Editor, ask, button, show_error
from .work import FileWork, perform


class Review(Editor):
    edit_attachments = False
    offer_templates = False

    def __init__(self, service, row, parent):
        self.row = row
        super().__init__(service, {**row.fields, "historico": 1}, parent)
        self.setWindowTitle("Revisar histórico · " + row.folder.name)
        self.resolved_date = self.fields["fecha_resolucion"]
        if row.person:
            self.person.select(row.person)

    def save(self):
        fields = self.values()
        if fields["estado"] == "Resuelto" and not ask(
            self, "Confirmar resolución", "¿Confirmar que la resolución se ejecutó?"
        ):
            return
        fields["fecha_resolucion"] = self.resolved_date.text().strip()
        self.person.clear_search()
        self.row.person = self.person.selected_data()
        self.row.clear_resolution = False
        self.row.fields.update(fields)
        self.row.confirmed = fields["estado"] == "Resuelto"
        self.accept()


class BatchWorker(FileWork):
    advanced = Signal(int)


class ImportDialog(QDialog):
    def __init__(self, store, parent=None):
        super().__init__(parent)
        self.service = Imports(store)
        self.rows = []
        self.setWindowTitle("Importación histórica")
        fit_dialog(self, 1080, 640)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        top = QHBoxLayout()
        header = QVBoxLayout()
        header.setSpacing(2)
        title = QLabel("Asistente de importación histórica")
        title.setObjectName("Title")
        header.addWidget(title)
        subtitle = QLabel(
            "Añada carpetas, revise los datos y marque los casos que desea importar."
        )
        subtitle.setObjectName("Subtitle")
        header.addWidget(subtitle)
        top.addLayout(header, 1)

        add_folder = button(top, "Añadir carpeta", lambda: self.invoke(lambda: self.pick(False)))
        add_folder.setObjectName("Secondary")
        add_root = button(top, "Añadir raíz", lambda: self.invoke(lambda: self.pick(True)))
        add_root.setObjectName("Primary")
        layout.addLayout(top)

        table_card, table_box = make_card("SectionCard", margins=(12, 12, 12, 12), spacing=8)
        self.grid = QTableWidget(0, 7)
        self.grid.setHorizontalHeaderLabels(
            [
                "Importar",
                "Código",
                "Solicitante",
                "Estado",
                "Clasificación",
                "Archivos",
                "Revisión",
            ]
        )
        self.grid.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.grid.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.grid.setAlternatingRowColors(True)
        self.grid.verticalHeader().setVisible(False)
        self.grid.verticalHeader().setDefaultSectionSize(34)
        self.grid.cellDoubleClicked.connect(lambda *_: self.invoke(self.edit))
        table_box.addWidget(self.grid, 1)
        layout.addWidget(table_card, 1)

        actions_card, actions_box = make_card("Card", margins=(12, 10, 12, 10), spacing=8)
        bar = QHBoxLayout()
        bar.setSpacing(8)
        for label, fn in (
            ("Elegir texto", self.choose),
            ("Revisar", self.edit),
            ("Nombre de evidencia", self.label_image),
            ("Asignar a marcados", self.bulk),
            ("Comparar y combinar", self.compare),
            ("Historial de lotes", self.history),
        ):
            button(bar, label, lambda _, f=fn: self.invoke(f))
        bar.addStretch()
        commit_btn = button(bar, "Importar marcados", lambda: self.invoke(self.commit))
        commit_btn.setObjectName("Primary")
        actions_box.addLayout(bar)
        layout.addWidget(actions_card)

    def invoke(self, fn):
        try:
            fn()
        except (ValueError, OSError, SQLAlchemyError) as exc:
            show_error(self, exc)

    def pick(self, root):
        directory = QFileDialog.getExistingDirectory(
            self, "Seleccione la raíz" if root else "Seleccione una carpeta de ticket"
        )
        if not directory:
            return
        source = safe_source(directory, self.service.store.root)
        paths = sorted(p for p in source.iterdir() if p.is_dir()) if root else [source]

        def scan():
            return [
                self.service.scan(p)
                for p in paths
                if p not in {r.folder for r in self.rows}
            ]

        for row in perform(self, scan):
            self.rows.append(row)
            self.grid.insertRow(len(self.rows) - 1)
            self.render(len(self.rows) - 1, not row.errors)

    def render(self, i, selected=None):
        row = self.rows[i]
        f = row.fields
        checkbox = self.grid.item(i, 0)
        if not checkbox:
            checkbox = QTableWidgetItem(row.folder.name)
            checkbox.setFlags(checkbox.flags() | Qt.ItemIsUserCheckable)
            self.grid.setItem(i, 0, checkbox)
        if selected is not None:
            checkbox.setCheckState(Qt.Checked if selected else Qt.Unchecked)
        labels = []
        for level, field in zip(LEVELS, ("principal", "tipo", "subtipo"), strict=True):
            cat = self.service.s.rows("categorias_" + level, id=f.get(field))
            if cat:
                labels.append(cat[0]["nombre"])
        values = (
            f.get("codigo", ""),
            f.get("nombre", ""),
            f.get("estado", ""),
            " / ".join(labels),
            "\n".join(row.files),
            "; ".join(row.errors + row.warnings),
        )
        for j, value in enumerate(values, 1):
            cell = QTableWidgetItem(str(value))
            cell.setToolTip(str(value))
            self.grid.setItem(i, j, cell)
        self.grid.resizeColumnsToContents()

    def index(self):
        i = self.grid.currentRow()
        if i < 0:
            raise ValueError("Seleccione una fila.")
        return i

    def marked(self):
        return [
            i
            for i in range(len(self.rows))
            if self.grid.item(i, 0).checkState() == Qt.Checked
        ]

    def choose(self):
        i = self.index()
        row = self.rows[i]
        name, ok = QInputDialog.getItem(
            self,
            "Documento fuente",
            "Interpretar este documento",
            row.candidates,
            0,
            False,
        )
        if ok:
            self.rows[i] = perform(self, self.service.scan, row.folder, name)
            self.render(i, not self.rows[i].errors)

    def edit(self):
        i = self.index()
        row = self.rows[i]
        if Review(self.service.s, row, self).exec() == QDialog.Accepted:
            row.update = False
            self.render(i)

    def bulk(self):
        indexes = self.marked()
        field, ok = QInputDialog.getItem(
            self,
            "Asignación masiva",
            "Campo",
            ["Clasificación", "Estado", "Prioridad"],
            0,
            False,
        )
        if not ok or not indexes:
            return
        values = {}
        if field == "Clasificación":
            parent = None
            for level, key in zip(
                LEVELS, ("principal", "tipo", "subtipo"), strict=True
            ):
                cats = [
                    c
                    for c in self.service.s.rows("categorias_" + level)
                    if c["activo"] and (not parent or c["padre"] == parent)
                ]
                if not cats:
                    raise ValueError("No hay categorías activas para este nivel.")
                labels = [c["nombre"] for c in cats]
                choice, ok = QInputDialog.getItem(
                    self, "Clasificación", key, labels, 0, False
                )
                if not ok:
                    return
                parent = values[key] = cats[labels.index(choice)]["id"]
        else:
            choices = (*STATES, "Por confirmar") if field == "Estado" else PRIORITIES
            val, ok = QInputDialog.getItem(
                self, "Asignación masiva", field, choices, 0, False
            )
            if (
                not ok
                or val == "Resuelto"
                and not ask(
                    self,
                    "Resolución",
                    "¿Confirmar que todos los casos marcados están resueltos?",
                )
            ):
                return
            values[field.lower()] = val
        for i in indexes:
            self.rows[i].fields.update(values)
            self.rows[i].update = False
            if "estado" in values:
                self.rows[i].confirmed = values["estado"] == "Resuelto"
            self.render(i)

    def label_image(self):
        row = self.rows[self.index()]
        images = [name for name in row.files if Path(name).suffix.lower() in IMAGES]
        if not images:
            raise ValueError("Este caso no contiene imágenes.")
        name, ok = QInputDialog.getItem(self, "Evidencias", "Archivo", images, 0, False)
        if ok:
            label, ok = QInputDialog.getText(
                self,
                "Evidencias",
                "Nombre visible",
                text=row.labels.get(name, Path(name).name),
            )
            if ok:
                row.labels[name] = label.strip()

    def compare(self):
        i = self.index()
        row = self.rows[i]
        code = "#" + row.fields.get("codigo", "").strip().removeprefix("#")
        matches = self.service.s.rows("tickets", codigo=code)
        if not matches:
            repeats = self.service.s.rows("items_importacion", huella=row.fingerprint)
            if repeats and ask(
                self,
                "Contenido coincidente",
                "Este contenido ya fue registrado con otro código. ¿Confirmar que es un caso distinto?",
            ):
                row.distinct = True
                self.render(i, True)
                return
            raise ValueError("No existe un ticket con ese código.")
        old = matches[0]
        with self.service.store.engine.connect() as c:
            event = self.service.last_event(c, old["id"])
        changes = [
            f"{k}: {old.get(k) or '—'} → {v}"
            for k, v in row.fields.items()
            if k in old and v and old[k] != v
        ]
        files = [
            f"{e['nombre_visible']} · {e['sha256']}"
            for e in self.service.s.rows(
                "evidencias", ticket_id=old["id"], eliminado_en=None
            )
        ]
        dialog = QDialog(self)
        dialog.setWindowTitle("Comparar con " + code)
        fit_dialog(dialog, 680, 460)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        view = QPlainTextEdit()
        view.setObjectName("MonoPreview")
        view.setReadOnly(True)
        view.setPlainText(
            "\n".join(
                changes
                + [
                    "",
                    "Evidencias existentes",
                    *files,
                    "",
                    "Archivos de origen",
                    *(f"{k} · {v}" for k, v in row.files.items()),
                ]
            )
        )
        layout.addWidget(view, 1)
        clear = QCheckBox("Borrar explícitamente la resolución existente")
        allow_clear = bool(
            old["resolucion"]
            and not row.fields.get("resolucion")
            and old["estado"] != "Resuelto"
        )
        if allow_clear:
            layout.addWidget(clear)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        ok_btn = buttons.button(QDialogButtonBox.Ok)
        ok_btn.setText("Autorizar combinación")
        ok_btn.setObjectName("Primary")
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() == QDialog.Accepted:
            row.update = True
            row.expected_history = event
            row.clear_resolution = allow_clear and clear.isChecked()
            if old["estado"] == "Resuelto" and row.fields["estado"] == "Por confirmar":
                row.confirmed = True
            row.warnings.append("Combinación autorizada")
            self.render(i, True)

    def commit(self):
        rows = [self.rows[i] for i in self.marked()]
        if not rows or not ask(
            self, "Confirmar importación", f"¿Importar {len(rows)} carpetas revisadas?"
        ):
            return
        cancel = Event()
        progress = QProgressDialog(
            "Importando carpetas…", "Cancelar entre casos", 0, len(rows), self
        )
        progress.setWindowTitle("Importación histórica")
        progress.setMinimumWidth(380)
        progress.setWindowModality(Qt.ApplicationModal)
        progress.canceled.connect(cancel.set)
        worker = BatchWorker(
            lambda: self.service.run(
                rows, cancel.is_set, lambda done, _: worker.advanced.emit(done)
            )
        )
        worker.advanced.connect(progress.setValue)
        loop = QEventLoop()
        worker.finished.connect(loop.quit)
        progress.show()
        worker.start()
        loop.exec()
        worker.wait()
        progress.close()
        if worker.error:
            raise worker.error
        self.report(worker.result)

    def history(self):
        batches = self.service.s.rows("lotes_importacion")
        if not batches:
            raise ValueError("Aún no hay lotes.")
        labels = [f"{b['id']} · {b['fecha']} · {b['estado']}" for b in batches]
        label, ok = QInputDialog.getItem(
            self, "Historial", "Lote", labels, len(labels) - 1, False
        )
        if ok:
            self.report(batches[labels.index(label)]["id"])

    def report(self, batch):
        entries = self.service.s.rows("items_importacion", lote_id=batch)
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Lote {batch}")
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        text = QPlainTextEdit()
        text.setObjectName("MonoPreview")
        text.setReadOnly(True)
        text.setPlainText(
            "\n".join(
                f"{r['codigo'] or r['origen']} · {r['resultado']} · {r['detalle'] or ''}"
                for r in entries
            )
        )
        layout.addWidget(text, 1)

        def retry():
            dialog.accept()
            for e in entries:
                if e["resultado"] == "Error":
                    row = perform(
                        self, self.service.scan, Path(e["origen"]), e["fuente"] or None
                    )
                    pos = next(
                        (i for i, r in enumerate(self.rows) if r.folder == row.folder),
                        len(self.rows),
                    )
                    if pos == len(self.rows):
                        self.rows.append(row)
                        self.grid.insertRow(pos)
                    else:
                        self.rows[pos] = row
                    self.render(pos, not row.errors)

        def undo():
            plan = self.service.undo_preview(batch)
            if plan and ask(
                dialog,
                "Reversión del lote",
                "\n".join(f"{code}: {state}" for _, code, state in plan)
                + "\n¿Revertir los casos compatibles?",
            ):
                dialog.accept()
                perform(self, self.service.undo, batch)
                self.report(batch)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        button(bar, "Volver a revisar fallidos", retry)
        undo_btn = button(bar, "Previsualizar reversión", lambda: self.invoke(undo))
        undo_btn.setObjectName("Danger")
        bar.addStretch()
        close_btn = button(bar, "Cerrar", dialog.accept)
        close_btn.setObjectName("Primary")
        layout.addLayout(bar)
        fit_dialog(dialog, 700, 420)
        dialog.exec()
