"""Asistente IA local: consulta bajo demanda, progreso, cancelación y fuentes."""

from PySide6.QtCore import Qt, QThread, Signal, Slot
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from biblioticket.infrastructure.ai.ollama import AIUnavailable

from .design import ChoiceBox, WrappingRow, make_badge, make_card, repolish
from .tickets import button


class AIWorker(QThread):
    done = Signal(object)
    failed = Signal(str)
    advanced = Signal(int, int)

    def __init__(self, operation, parent=None):
        super().__init__(parent)
        self.operation = operation

    def run(self):
        try:
            self.done.emit(self.operation(lambda: self.isInterruptionRequested()))
        except InterruptedError:
            self.failed.emit("Operación cancelada.")
        except (AIUnavailable, ValueError) as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001 - informar al usuario sin traza
            self.failed.emit(
                f"No se pudo completar la consulta de IA. Detalle: {type(exc).__name__}"
            )


class AssistantPage(QWidget):
    def __init__(self, store, window):
        super().__init__()
        self.store = store
        self.main_window = window
        self.worker = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        top = QHBoxLayout()
        header = QVBoxLayout()
        header.setSpacing(2)
        title = QLabel("Asistente IA")
        title.setObjectName("Title")
        header.addWidget(title)
        self.status = QLabel()
        self.status.setObjectName("Subtitle")
        self.status.setWordWrap(True)
        header.addWidget(self.status)
        top.addLayout(header, 1)
        self.ai_badge = make_badge("IA: sin comprobar", "neutral")
        top.addWidget(self.ai_badge, 0, Qt.AlignTop)
        layout.addLayout(top)

        prompt_card, prompt_box = make_card("SectionCard")
        context = QHBoxLayout()
        context.setSpacing(10)
        context.addWidget(QLabel("Ticket de contexto"))
        self.ticket = ChoiceBox()
        context.addWidget(self.ticket, 2)
        context.addWidget(QLabel("Modelo"))
        self.model = QLineEdit(store.assistant.settings()["model"])
        self.model.setReadOnly(True)
        self.model.setMaximumWidth(220)
        context.addWidget(self.model, 1)
        prompt_box.addLayout(context)

        self.query = QPlainTextEdit()
        self.query.setPlaceholderText(
            "Escriba una pregunta general o consulte un ticket por tema o código."
        )
        self.query.setFixedHeight(110)
        prompt_box.addWidget(self.query)

        actions = WrappingRow()
        actions.setSpacing(8)
        self.ask_button = QPushButton("Consultar IA")
        self.ask_button.setObjectName("Primary")
        self.ask_button.clicked.connect(self.ask)
        actions.addWidget(self.ask_button)
        suggest_btn = button(actions, "Sugerir clasificación", self.suggest)
        suggest_btn.setObjectName("Secondary")
        button(actions, "Buscar históricos", self.history)
        button(actions, "Indexar biblioteca (embeddings)", self.index)
        button(actions, "Comprobar servicio", self.check)
        self.cancel_button = QPushButton("Cancelar")
        self.cancel_button.setObjectName("Danger")
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(self.cancel)
        actions.addWidget(self.cancel_button)
        prompt_box.addLayout(actions)

        self.progress = QLabel()
        self.progress.setObjectName("Subtitle")
        prompt_box.addWidget(self.progress)
        layout.addWidget(prompt_card)

        answer_card, answer_box = make_card("SectionCard")
        answer_title = QLabel("Respuesta del asistente")
        answer_title.setObjectName("SectionTitle")
        answer_box.addWidget(answer_title)
        self.answer = QTextBrowser()
        self.answer.setPlaceholderText(
            "La respuesta aparecerá aquí. La IA nunca modifica tickets ni ejecuta acciones."
        )
        answer_box.addWidget(self.answer, 1)
        layout.addWidget(answer_card, 2)

        sources_card, sources_box = make_card("SectionCard")
        sources_title = QLabel("Fuentes utilizadas")
        sources_title.setObjectName("SectionTitle")
        sources_box.addWidget(sources_title)
        self.sources = QListWidget()
        self.sources.setAlternatingRowColors(True)
        self.sources.itemDoubleClicked.connect(self.open_source)
        sources_box.addWidget(self.sources, 1)
        layout.addWidget(sources_card, 1)

        self.status.setText("IA local bajo demanda. Puede comprobar el servicio.")
        self.refresh()

    def refresh(self):
        selected = self.ticket.currentData()
        self.ticket.clear()
        self.ticket.addItem("Sin ticket (consulta libre)", None)
        self.ticket.addItem("Pregunta general (solo Qwen)", "general")
        for row in self.store.search.rows(
            "SELECT id,codigo,asunto,nombre FROM tickets WHERE eliminado_en IS NULL ORDER BY actualizado_en DESC"
        ):
            self.ticket.addItem(
                f"{row['codigo']} · {row['asunto'] or row['nombre'] or ''}", row["id"]
            )
        self.ticket.setCurrentIndex(max(0, self.ticket.findData(selected)))
        self.model.setText(self.store.assistant.settings()["model"])

    def notify(self, message):
        self.progress.setText(message)

    def check(self):
        self.start(
            lambda cancel: self.store.assistant.status(),
            self.service_result,
            "Comprobando Ollama…",
        )

    def service_result(self, result):
        available, message = result
        self.available = available
        self.main_window.status_ai.setText(
            "IA: disponible" if available else "IA: no disponible"
        )
        self.ai_badge.setText("IA: disponible" if available else "IA: no disponible")
        self.ai_badge.setProperty("tone", "success" if available else "warning")
        repolish(self.ai_badge)
        self.notify(message)
        self.status.setText(
            ("IA disponible. " if available else "IA no disponible. ")
            + message
            + " Las demás funciones siguen operativas."
        )

    def configuration_changed(self):
        self.model.setText(self.store.assistant.settings()["model"])
        self.available = False
        self.status.setText(
            "Configuración guardada. Compruebe Ollama para actualizar su estado."
        )
        self.ai_badge.setText("IA: sin comprobar")
        self.ai_badge.setProperty("tone", "neutral")
        repolish(self.ai_badge)
        self.main_window.status_ai.setText("IA: sin comprobar")
        self.ask_button.setEnabled(True)

    def ask(self):
        query = self.query.toPlainText().strip()
        if not query:
            self.notify("Escriba una consulta.")
            return
        ticket = None
        key = self.ticket.currentData()
        if key and key != "general":
            rows = self.store.tickets.rows("tickets", id=key)
            ticket = rows[0] if rows else None
        self.start(
            lambda cancel: self.store.assistant.ask(
                query, ticket, cancel, general_only=key == "general"
            ),
            self.show_result,
            "Preparando respuesta…",
        )

    def history(self):
        query = self.query.toPlainText().strip()
        self.main_window.show_tickets({"text_value": query})

    def suggest(self):
        query = self.query.toPlainText().strip()
        key = self.ticket.currentData()
        rows = (
            self.store.tickets.rows("tickets", id=key)
            if key and key != "general"
            else []
        )
        if not query and not rows:
            self.notify("Seleccione un ticket o escriba la solicitud.")
            return
        self.sources.clear()
        self.start(
            lambda cancel: self.store.assistant.suggest(
                query, rows[0] if rows else None, cancel
            ),
            self.show_suggestion,
            "Preparando sugerencia…",
        )

    def show_suggestion(self, result):
        self.answer.setPlainText(result)
        self.notify("Sugerencia para revisión. Puede copiarla al formulario.")

    def index(self):
        self.start(
            lambda cancel: self.store.assistant.index(
                cancel, self.worker.advanced.emit
            ),
            lambda result: self.notify(
                f"Indexación finalizada: {result} documentos procesados."
            ),
            "Indexando la biblioteca validada…",
        )

    def start(self, operation, success, message):
        if self.worker and self.worker.isRunning():
            self.notify("Ya hay una operación de IA en curso.")
            return
        self.ask_button.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self.progress.setText(message)
        self.worker = AIWorker(operation, self)
        self.cancel_requested = False
        self.success = success
        self.worker.advanced.connect(self.index_progress)
        self.worker.done.connect(self.deliver)
        self.worker.done.connect(self.finished)
        self.worker.failed.connect(self.failed)
        self.worker.failed.connect(self.finished)
        self.worker.start()

    @Slot(int, int)
    def index_progress(self, done, total):
        if not self.cancel_requested:
            self.notify(f"Indexados {done} de {total} documentos.")

    @Slot(object)
    def deliver(self, value):
        if self.cancel_button.isEnabled() and not self.cancel_requested:
            self.success(value)
        else:
            self.notify("Operación cancelada.")

    def finished(self, _=None):
        self.ask_button.setEnabled(True)
        self.cancel_button.setEnabled(False)

    def failed(self, message):
        self.progress.setText(message)
        if "cancelada" in message.lower():
            return
        self.answer.setPlainText(
            message
            + "\n\nPuede seguir usando tickets, biblioteca, importación y respaldos "
            "sin el servicio de IA."
        )
        self.sources.clear()

    def cancel(self):
        if self.worker and self.worker.isRunning():
            self.cancel_requested = True
            self.worker.requestInterruption()
            self.notify(
                "Cancelación solicitada. La interfaz sigue disponible; la liberación "
                "del modelo puede tardar unos segundos."
            )

    def show_result(self, result):
        self.answer.setPlainText(result["answer"])
        self.sources.clear()
        for document in result["sources"]:
            self.sources.addItem(
                f"{document['codigo']} · {document['categoria']} · {document['titulo']}"
            )
            self.sources.item(self.sources.count() - 1).setToolTip(
                document["texto"][:600]
            )
            self.sources.item(self.sources.count() - 1).setData(
                Qt.UserRole, (document["fuente_tipo"], document["fuente_id"])
            )
        if result["insufficient"]:
            self.notify("Sin fuentes suficientes para responder.")
        elif result["sources"]:
            self.notify(f"Fuentes citadas: {len(result['sources'])}.")
        else:
            self.notify("Respuesta general de Qwen.")

    def open_source(self, item):
        kind, key = item.data(Qt.UserRole)
        if kind == "procedimiento":
            for row in self.store.knowledge.procedures(validated_only=True):
                if row["id"] == key:
                    self.main_window.library.preview(row["contenido"])
                    return
            self.notify("La fuente ya no está disponible.")
            return
        rows = self.store.tickets.rows("tickets", id=key)
        if rows:
            from .tickets_page import TicketDetail

            TicketDetail(self.store, rows[0], self).exec()
