"""Recordatorios, reportes y configuración/administración."""

import shutil
from datetime import date
from functools import partial

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDateEdit,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy.exc import SQLAlchemyError

from biblioticket.application.reports import criteria_details, export
from biblioticket.domain.ticket import STATES

from .design import ChoiceBox, WrappingRow, make_card, tone_colors
from .tickets import ask, button, show_error
from .work import LatestRead, perform


class RemindersPage(QWidget):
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
        title = QLabel("Recordatorios")
        title.setObjectName("Title")
        header.addWidget(title)
        subtitle = QLabel(
            "Avisos locales mientras BiblioTicket está abierto. No se envían "
            "notificaciones con la aplicación cerrada."
        )
        subtitle.setObjectName("Subtitle")
        subtitle.setWordWrap(True)
        header.addWidget(subtitle)
        top.addLayout(header, 1)
        new_btn = button(top, "+ Nuevo recordatorio", lambda: self.action(self.new))
        new_btn.setObjectName("Primary")
        layout.addLayout(top)

        bar_card, bar_box = make_card("FilterCard", margins=(14, 10, 14, 10), spacing=8)
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.done_filter = QCheckBox("Incluir atendidos")
        self.done_filter.toggled.connect(self.refresh)
        bar.addWidget(self.done_filter)
        bar.addStretch()
        self.selection_actions = []
        for label, fn in (
            ("Marcar atendido", self.done),
            ("Abrir ticket", self.open),
            ("Eliminar", self.remove),
        ):
            btn = button(bar, label, lambda _, fn=fn: self.action(fn))
            if label == "Marcar atendido":
                btn.setObjectName("Secondary")
            elif label == "Eliminar":
                btn.setObjectName("Danger")
            self.selection_actions.append(btn)
        button(bar, "Actualizar", self.refresh)
        bar_box.addLayout(bar)
        layout.addWidget(bar_card)

        table_card, table_box = make_card("SectionCard", margins=(12, 12, 12, 12), spacing=8)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["Fecha objetivo", "Ticket", "Asunto", "Nota", "Estado"]
        )
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.itemSelectionChanged.connect(self.selection_changed)
        self.table.doubleClicked.connect(lambda _: self.action(self.open))
        table_box.addWidget(self.table, 1)
        layout.addWidget(table_card, 1)
        self.refresh()

    def refresh(self):
        rows = self.store.reminders.rows(include_done=self.done_filter.isChecked())
        selector = getattr(self.main_window, "theme_selector", None)
        theme_name = selector.currentText() if selector else "Claro"
        self.table.setRowCount(0)
        for row in rows:
            position = self.table.rowCount()
            self.table.insertRow(position)
            values = (
                row["fecha_objetivo"],
                row["codigo"],
                row["asunto"] or row["nombre"],
                row["nota"],
                row["estado"],
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value or ""))
                item.setData(Qt.UserRole, row["id"])
                if column == 4:
                    item.setTextAlignment(Qt.AlignCenter)
                    tone = "success" if row["estado"] == "Atendido" else "warning"
                    bg, fg = tone_colors(tone, theme_name)
                    item.setBackground(QBrush(QColor(bg)))
                    item.setForeground(QBrush(QColor(fg)))
                self.table.setItem(position, column, item)
        self.table.resizeColumnsToContents()
        self.selection_changed()

    def selection_changed(self):
        for control in self.selection_actions:
            control.setEnabled(bool(self.table.selectedItems()))

    def action(self, fn):
        try:
            fn()
        except (ValueError, OSError, SQLAlchemyError) as exc:
            show_error(self, exc)

    def current(self):
        row = self.table.currentRow()
        if row < 0:
            raise ValueError("Seleccione un recordatorio.")
        return self.table.item(row, 0).data(Qt.UserRole)

    def new(self):
        tickets = self.store.search.tickets(limit=-1)
        if not tickets:
            show_error(
                self, ValueError("Cree un ticket antes de añadir recordatorios.")
            )
            return
        labels = [
            f"{row['codigo']} · {row['asunto'] or row['nombre']}" for row in tickets
        ]
        label, ok = QInputDialog.getItem(
            self, "Recordatorio", "Ticket", labels, 0, False
        )
        if not ok:
            return
        target, ok = QInputDialog.getText(
            self,
            "Recordatorio",
            "Fecha objetivo (AAAA-MM-DD)",
            text=QDate.currentDate().addDays(3).toString("yyyy-MM-dd"),
        )
        if not ok:
            return
        note, ok = QInputDialog.getText(self, "Recordatorio", "Nota")
        if ok:
            perform(
                self,
                self.store.reminders.add,
                tickets[labels.index(label)]["id"],
                target,
                note,
            )
            self.refresh()

    def done(self):
        perform(self, self.store.reminders.done, self.current())
        self.refresh()

    def remove(self):
        key = self.current()
        if ask(self, "Recordatorio", "¿Eliminar este recordatorio?"):
            perform(self, self.store.reminders.remove, key)
            self.refresh()

    def open(self):
        key = self.current()
        rows = self.store.tickets.rows("recordatorios", id=key)
        if not rows:
            return
        tickets = self.store.tickets.rows("tickets", id=rows[0]["ticket_id"])
        if tickets:
            from .tickets_page import TicketDetail

            TicketDetail(self.store, tickets[0], self).exec()


class ReportsPage(QWidget):
    def __init__(self, store, window):
        super().__init__()
        self.store = store
        self.main_window = window
        self.ticket_filters = None
        self.reader = LatestRead(self)
        self.reader.ready.connect(self.render_preview)
        self.reader.failed.connect(self.preview_failed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        top = QHBoxLayout()
        header = QVBoxLayout()
        header.setSpacing(2)
        title = QLabel("Reportes")
        title.setObjectName("Title")
        header.addWidget(title)
        subtitle = QLabel(
            "Excel con los filtros aplicados, hoja de criterios y texto escapado "
            "para que no se interprete como fórmula."
        )
        subtitle.setObjectName("Subtitle")
        subtitle.setWordWrap(True)
        header.addWidget(subtitle)
        top.addLayout(header, 1)
        preview_btn = button(top, "Vista previa", self.preview)
        preview_btn.setObjectName("Secondary")
        export_btn = button(top, "Exportar Excel…", self.save)
        export_btn.setObjectName("Primary")
        layout.addLayout(top)

        self.filter_card, filter_box = make_card("FilterCard", margins=(14, 12, 14, 12), spacing=8)
        filters = WrappingRow()
        filters.setSpacing(8)
        self.by_date = QCheckBox("Filtrar por fecha")
        self.date_from = QDateEdit(QDate.currentDate().addMonths(-1))
        self.date_to = QDateEdit(QDate.currentDate())
        for edit in (self.date_from, self.date_to):
            edit.setCalendarPopup(True)
            edit.setDisplayFormat("yyyy-MM-dd")
            edit.setEnabled(False)
        self.by_date.toggled.connect(self.date_from.setEnabled)
        self.by_date.toggled.connect(self.date_to.setEnabled)
        self.state = ChoiceBox()
        self.state.addItem("Todos los estados", None)
        for value in STATES:
            self.state.addItem(value, value)
        self.principal = ChoiceBox()
        self.principal.addItem("Todas las principales", None)
        for row in store.search.categories("principales"):
            self.principal.addItem(row["nombre"], row["id"])
        for widget in (
            self.by_date,
            QLabel("Desde"),
            self.date_from,
            QLabel("Hasta"),
            self.date_to,
            self.state,
            self.principal,
        ):
            filters.addWidget(widget)
        filter_box.addLayout(filters)
        layout.addWidget(self.filter_card)

        self.ticket_context, context = make_card("FilterCard", margins=(14, 12, 14, 12))
        context_row = WrappingRow()
        context_row.addWidget(QLabel("Filtros de la lista de Tickets"))
        button(context_row, "Usar filtros de Reportes", self.reset_ticket_filters)
        context.addLayout(context_row)
        self.ticket_context.hide()
        layout.addWidget(self.ticket_context)

        summary_card, summary_box = make_card("SectionCard")
        summary_title = QLabel("Resumen del reporte")
        summary_title.setObjectName("SectionTitle")
        summary_box.addWidget(summary_title)
        self.summary = QPlainTextEdit()
        self.summary.setObjectName("MonoPreview")
        self.summary.setReadOnly(True)
        self.summary.setPlainText("Pulse Vista previa para cargar el resumen.")
        summary_box.addWidget(self.summary, 1)
        layout.addWidget(summary_card, 1)

        for control in (self.state, self.principal):
            control.currentIndexChanged.connect(self.preview)
        self.by_date.toggled.connect(self.preview)
        self.date_from.dateChanged.connect(self.preview)
        self.date_to.dateChanged.connect(self.preview)

    def filters(self):
        if self.ticket_filters is not None:
            return self.ticket_filters.copy()
        return {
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
            "states": [self.state.currentData()] if self.state.currentData() else [],
            "principal": self.principal.currentData(),
        }

    def use_ticket_filters(self, criteria):
        self.ticket_filters = criteria.copy()
        self.filter_card.hide()
        self.ticket_context.show()

    def reset_ticket_filters(self):
        self.ticket_filters = None
        self.ticket_context.hide()
        self.filter_card.show()
        self.refresh()

    def refresh(self):
        selected = self.principal.currentData()
        self.principal.blockSignals(True)
        self.principal.clear()
        self.principal.addItem("Todas las principales", None)
        for row in self.store.search.categories("principales"):
            self.principal.addItem(row["nombre"], row["id"])
        self.principal.setCurrentIndex(max(0, self.principal.findData(selected)))
        self.principal.blockSignals(False)
        self.preview()

    def preview(self):
        self.summary.setPlainText("Calculando el resumen…")
        self.reader.request(partial(
            self.read_preview, self.filters(), self.ticket_filters is not None
        ))

    def read_preview(self, criteria, show_criteria):
        details = criteria_details(self.store, criteria) if show_criteria else []
        stats = self.store.search.stats(**{
            name: value for name, value in criteria.items()
            if name not in ("order", "descending")
        })
        return details, stats

    def preview_failed(self):
        self.summary.setPlainText("No se pudo calcular el resumen. Pulse Vista previa para reintentar.")

    def render_preview(self, result):
        details, stats = result
        lines = [f"{label}: {value}" for label, value in details]
        if lines:
            lines.append("")
        lines += [
            f"Filas para exportar: {stats['row_count']}",
            f"Total activo: {stats['total']}",
            f"Abiertos: {stats['open']}",
            f"Resueltos: {stats['resolved']}",
            f"Cancelados: {stats['cancelled']}",
            f"Urgentes sin resolver: {stats['urgent']}",
            f"Por revisar: {stats['review']}",
            "Tasa de resolución: "
            + (
                "N/D"
                if stats["resolution_rate"] is None
                else f"{stats['resolution_rate'] * 100:.1f} %"
            ),
            "Días medios: "
            + (
                "N/D"
                if stats["average_days"] is None
                else f"{stats['average_days']:.1f}"
            ),
            "Registros sin fecha: " + str(stats["undated"]),
            "",
            "Por categoría principal:",
        ]
        lines.extend(
            f"  {name}: {count}" for name, count in sorted(stats["principals"].items())
        )
        self.summary.setPlainText("\n".join(lines))

    def save(self):
        filters = self.filters()
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar reporte",
            f"BiblioTicket-{date.today().isoformat()}.xlsx",
            "Excel (*.xlsx)",
        )
        if not path:
            return
        try:
            result = perform(self, export, self.store, path, filters)
        except (ValueError, OSError, SQLAlchemyError) as exc:
            show_error(self, exc)
            return
        self.main_window.notify(f"Reporte exportado: {result}")


class SettingsPage(QWidget):
    def __init__(self, store, window):
        super().__init__()
        self.store = store
        self.main_window = window
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        title = QLabel("Configuración")
        title.setObjectName("Title")
        layout.addWidget(title)
        subtitle = QLabel(
            "Preferencias de apariencia, almacenamiento local, IA opcional, respaldos y diagnóstico."
        )
        subtitle.setObjectName("Subtitle")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        appearance = QGroupBox("Apariencia")
        form = QFormLayout(appearance)
        form.setSpacing(10)
        self.theme = ChoiceBox()
        self.theme.addItems(["Claro", "Oscuro"])
        self.theme.setCurrentText(window.prefs.value("tema", "Claro"))
        self.theme.currentTextChanged.connect(window.set_theme)
        form.addRow("Tema", self.theme)
        layout.addWidget(appearance)

        storage = QGroupBox("Almacén")
        form = QFormLayout(storage)
        form.setSpacing(10)
        self.path = QLabel(str(store.root / "database/biblioticket.db"))
        self.path.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.path.setWordWrap(True)
        form.addRow("Base de datos", self.path)
        row = QHBoxLayout()
        row.setSpacing(8)
        button(row, "Abrir carpeta", self.open_folder)
        relocate_btn = button(row, "Cambiar ubicación…", self.relocate)
        relocate_btn.setObjectName("Secondary")
        row.addStretch()
        form.addRow("", self.wrap(row))
        self.image_limit = QSpinBox()
        self.image_limit.setRange(1, 100)
        self.image_limit.setSuffix(" MB")
        self.image_limit.setValue(store.tickets.image_limit() // 1024**2)
        limit_row = QHBoxLayout()
        limit_row.setSpacing(8)
        limit_row.addWidget(self.image_limit)
        limit_btn = button(limit_row, "Guardar límite", self.save_image_limit)
        limit_btn.setObjectName("Secondary")
        limit_row.addStretch()
        form.addRow("Límite por imagen", self.wrap(limit_row))
        layout.addWidget(storage)

        ai = QGroupBox("Inteligencia artificial local (Ollama)")
        form = QFormLayout(ai)
        form.setSpacing(10)
        self.endpoint = QLineEdit(
            store.setting("ia_endpoint", "http://127.0.0.1:11434")
        )
        self.model = QLineEdit(store.setting("ia_modelo", "qwen3:4b"))
        self.embed = QLineEdit(store.assistant.settings()["embed"])
        self.context = QSpinBox()
        self.context.setRange(1024, 32768)
        self.context.setValue(int(store.setting("ia_contexto", "4096")))
        self.timeout = QSpinBox()
        self.timeout.setRange(5, 600)
        self.timeout.setSuffix(" s")
        self.timeout.setValue(int(store.setting("ia_timeout", "120")))
        form.addRow("Endpoint loopback", self.endpoint)
        form.addRow("Modelo generativo", self.model)
        form.addRow("Modelo de embeddings (opcional)", self.embed)
        form.addRow("Contexto (tokens)", self.context)
        form.addRow("Tiempo máximo", self.timeout)
        row = QHBoxLayout()
        row.setSpacing(8)
        save_ai_btn = button(row, "Guardar IA", self.save_ai)
        save_ai_btn.setObjectName("Primary")
        button(row, "Comprobar servicio", self.check_ai)
        row.addStretch()
        form.addRow("", self.wrap(row))
        layout.addWidget(ai)

        backups = QGroupBox("Respaldos")
        form = QFormLayout(backups)
        form.setSpacing(10)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.destination = QLineEdit(window.prefs.value("backup", ""))
        self.destination.setPlaceholderText("Carpeta fuera del almacén")
        row.addWidget(self.destination, 1)
        button(row, "Elegir…", self.choose_destination)
        form.addRow("Destino", self.wrap(row))
        self.daily = QCheckBox("Respaldo automático diario al iniciar")
        self.daily.setChecked(store.setting("respaldo_diario", "1") == "1")
        self.daily.toggled.connect(
            lambda checked: store.set_setting(
                "respaldo_diario", "1" if checked else "0"
            )
        )
        form.addRow("", self.daily)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.keep_days = QSpinBox()
        self.keep_days.setRange(1, 60)
        self.keep_days.setValue(int(store.setting("respaldo_dias", "7")))
        self.keep_weeks = QSpinBox()
        self.keep_weeks.setRange(1, 52)
        self.keep_weeks.setValue(int(store.setting("respaldo_semanas", "4")))
        self.keep_days.valueChanged.connect(
            lambda value: store.set_setting("respaldo_dias", value)
        )
        self.keep_weeks.valueChanged.connect(
            lambda value: store.set_setting("respaldo_semanas", value)
        )
        row.addWidget(QLabel("Diarios"))
        row.addWidget(self.keep_days)
        row.addWidget(QLabel("Semanales"))
        row.addWidget(self.keep_weeks)
        row.addStretch()
        form.addRow("Retención", self.wrap(row))
        row = QHBoxLayout()
        row.setSpacing(8)
        backup_btn = button(row, "Crear respaldo ahora", self.backup_now)
        backup_btn.setObjectName("Primary")
        restore_btn = button(row, "Restaurar desde ZIP…", self.restore)
        restore_btn.setObjectName("Secondary")
        button(row, "Abrir destino", self.open_destination)
        row.addStretch()
        form.addRow("", self.wrap(row))
        layout.addWidget(backups)

        diagnostics = QGroupBox("Diagnóstico")
        self.diagnostics = QPlainTextEdit()
        self.diagnostics.setObjectName("MonoPreview")
        self.diagnostics.setReadOnly(True)
        self.diagnostics.setFixedHeight(140)
        button_row = QHBoxLayout()
        diag_btn = button(button_row, "Actualizar diagnóstico", self.refresh_diagnostics)
        diag_btn.setObjectName("Secondary")
        button_row.addStretch()
        box = QVBoxLayout(diagnostics)
        box.setSpacing(8)
        box.addWidget(self.diagnostics)
        box.addLayout(button_row)
        layout.addWidget(diagnostics)
        layout.addStretch()
        self.refresh_diagnostics()

    def wrap(self, layout):
        widget = QWidget()
        widget.setObjectName("FormRow")
        layout.setContentsMargins(0, 0, 0, 0)
        widget.setLayout(layout)
        return widget

    def open_folder(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.store.root))):
            raise ValueError("Windows no pudo abrir la carpeta.")

    def relocate(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from biblioticket.infrastructure.backups import backup, restore
        from biblioticket.infrastructure.filesystem import checked

        destination = QFileDialog.getExistingDirectory(
            self, "Carpeta vacía para el almacén"
        )
        if (
            self.main_window.worker
            and self.main_window.worker.isRunning()
            or (
                self.main_window.assistant_page.worker
                and self.main_window.assistant_page.worker.isRunning()
            )
        ):
            show_error(
                self, ValueError("Espere a que finalicen las operaciones en curso.")
            )
            return
        if not destination or not ask(
            self,
            "Cambiar ubicación",
            "¿Copiar y verificar el almacén y cerrar BiblioTicket? El próximo inicio usará la copia.",
        ):
            return

        def copy():
            target = checked(Path(destination))
            if target.is_relative_to(self.store.root) or any(target.iterdir()):
                raise ValueError("Elija una carpeta vacía fuera del almacén.")
            with (
                self.store.mutation_lock,
                TemporaryDirectory(dir=target.parent) as temp,
            ):
                result = restore(backup(self.store, temp), target)
                from biblioticket.application.store import Store

                verified = Store(result, require_existing=True)
                verified.close()
                return result

        try:
            target = perform(self, copy)
            self.main_window.prefs.setValue("almacen", str(target))
            self.main_window.prefs.sync()
            if self.main_window.prefs.status() != self.main_window.prefs.Status.NoError:
                raise OSError("Preferencias inaccesibles")
        except (OSError, ValueError) as exc:
            show_error(self, exc)
            return
        self.main_window.close()

    def save_image_limit(self):
        try:
            self.store.tickets.set_image_limit(self.image_limit.value())
            self.main_window.notify("Límite de imagen actualizado.")
        except (ValueError, SQLAlchemyError) as exc:
            show_error(self, exc)

    def save_ai(self):
        from biblioticket.infrastructure.ai.ollama import validate_endpoint

        try:
            endpoint = validate_endpoint(self.endpoint.text())
        except ValueError as exc:
            show_error(self, exc)
            return
        self.store.set_setting("ia_endpoint", endpoint)
        self.store.set_setting("ia_modelo", self.model.text().strip())
        self.store.set_setting("ia_embeddings", self.embed.text().strip())
        self.store.set_setting("ia_semantica", int(bool(self.embed.text().strip())))
        self.store.set_setting("ia_contexto", self.context.value())
        self.store.set_setting("ia_timeout", self.timeout.value())
        self.main_window.notify("Configuración de IA guardada.")
        if self.main_window.assistant_page:
            self.main_window.assistant_page.refresh()

    def check_ai(self):
        available, message = perform(self, self.store.assistant.status)
        QMessageBox.information(
            self,
            "Estado de la IA",
            ("Disponible. " if available else "No disponible. ") + message,
        )

    def choose_destination(self):
        path = QFileDialog.getExistingDirectory(
            self, "Destino de respaldos", self.destination.text()
        )
        if path:
            self.destination.setText(path)
            self.main_window.prefs.setValue("backup", path)
            self.main_window.prefs.sync()

    def backup_now(self):
        path = self.destination.text().strip()
        if not path:
            show_error(self, ValueError("Seleccione una carpeta de respaldo."))
            return
        self.main_window.prefs.setValue("backup", path)
        self.main_window.start_backup(path)
        self.refresh_diagnostics()

    def restore(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Restaurar respaldo", "", "ZIP (*.zip)"
        )
        if not path:
            return
        destination = QFileDialog.getExistingDirectory(
            self, "Carpeta nueva para restaurar"
        )
        if not destination:
            return
        if not ask(
            self,
            "Restaurar",
            "Se extraerá y verificará el respaldo en la carpeta elegida. "
            "El almacén activo no se modifica. ¿Continuar?",
        ):
            return
        from biblioticket.infrastructure.backups import restore as restore_archive

        try:
            result = perform(self, restore_archive, path, destination)
        except (ValueError, OSError, SQLAlchemyError) as exc:
            show_error(self, exc)
            return
        QMessageBox.information(
            self,
            "Respaldo restaurado",
            f"Restaurado y verificado en:\n{result}\n\n"
            "Para usarlo, cierre BiblioTicket y vuelva a iniciar con "
            "«python -m biblioticket --seleccionar» eligiendo esa carpeta.",
        )
        self.main_window.notify("Respaldo restaurado y verificado en una carpeta nueva.")

    def open_destination(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        path = self.destination.text().strip()
        if not path:
            raise ValueError("Seleccione una carpeta de respaldo.")
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def refresh_diagnostics(self):
        try:
            data = self.store.search.diagnostics()
            free = shutil.disk_usage(self.store.root).free // 1024**3
            available, ai = self.store.assistant.status()
            lines = [
                f"Revisión de esquema: {data['revision']}",
                f"Integridad SQLite: {data['integrity']}",
                f"Referencias inválidas: {data['foreign_keys']}",
                f"Tickets: {data['tickets']} · índice FTS: {data['fts']}",
                f"Operaciones pendientes: {data['pending']}",
                f"Espacio libre en el volumen: {free} GB",
                f"IA: {'disponible' if available else 'no disponible'} · {ai}",
            ]
            with self.store.engine.connect() as c:
                last = c.exec_driver_sql(
                    "SELECT ruta,fecha,estado FROM respaldos ORDER BY id DESC LIMIT 3"
                ).all()
            if last:
                lines.append("Últimos respaldos registrados:")
                lines.extend(f"  {row[1]} · {row[2]} · {row[0]}" for row in last)
            else:
                lines.append("Sin respaldos registrados en esta instalación.")
            self.diagnostics.setPlainText("\n".join(lines))
        except (SQLAlchemyError, OSError) as exc:
            self.diagnostics.setPlainText(f"Diagnóstico no disponible: {exc}")
