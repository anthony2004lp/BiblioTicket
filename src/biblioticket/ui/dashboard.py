"""Panel de inicio con indicadores conciliados y actividad reciente."""

from datetime import date, timedelta
from functools import partial

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from biblioticket.application.search import OPEN_STATES

from .design import ChoiceBox, WrappingRow, make_card
from .work import LatestRead


class Card(QFrame):
    clicked = Signal()

    def __init__(self, title, tone="", parent=None):
        super().__init__(parent)
        self.setObjectName("KpiCard")
        self.setProperty("interactive", True)
        if tone:
            self.setProperty("tone", tone)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(4)
        self.value = QLabel("—")
        self.value.setObjectName("Kpi")
        self.caption = QLabel(title)
        self.caption.setObjectName("KpiLabel")
        self.caption.setWordWrap(True)
        layout.addWidget(self.value)
        layout.addWidget(self.caption)
        self.setAccessibleName(title)

    def set(self, value, caption=None):
        self.value.setText(str(value))
        if caption:
            self.caption.setText(caption)
        self.setAccessibleName(f"{self.caption.text()}: {value}")

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space) and not event.isAutoRepeat():
            self.clicked.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class DashboardPage(QWidget):
    open_tickets = Signal(dict)

    def __init__(self, store, window):
        super().__init__()
        self.store = store
        self.reader = LatestRead(self)
        self.reader.ready.connect(self.render)
        self.reader.failed.connect(self.read_failed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        top_bar = QHBoxLayout()
        header_text = QVBoxLayout()
        header_text.setSpacing(2)
        title = QLabel("Inicio")
        title.setObjectName("Title")
        header_text.addWidget(title)
        subtitle = QLabel(
            "La tasa de resolución excluye cancelados y casos por clasificar. "
            "Si no hay casos que cumplan el criterio, se muestra «N/D»."
        )
        subtitle.setObjectName("Subtitle")
        subtitle.setWordWrap(True)
        header_text.addWidget(subtitle)
        top_bar.addLayout(header_text, 1)

        period_card, period_box = make_card("Card", margins=(12, 8, 12, 8), spacing=8)
        period = QHBoxLayout()
        period.setSpacing(8)
        period.addWidget(QLabel("Periodo"))
        self.period = ChoiceBox()
        self.period.addItems(["Todo", "Este mes", "Últimos 30 días", "Año actual"])
        self.period.currentIndexChanged.connect(self.refresh)
        period.addWidget(self.period)
        button = QPushButton("Actualizar")
        button.setObjectName("Secondary")
        button.clicked.connect(self.refresh)
        period.addWidget(button)
        period_box.addLayout(period)
        top_bar.addWidget(period_card)
        layout.addLayout(top_bar)

        self.feedback = QLabel()
        self.feedback.setObjectName("Subtitle")
        self.feedback.setWordWrap(True)
        self.feedback.hide()
        layout.addWidget(self.feedback)

        self.results = QWidget()
        results = QVBoxLayout(self.results)
        results.setContentsMargins(0, 0, 0, 0)
        results.setSpacing(12)
        layout.addWidget(self.results, 1)
        self.priority_grid = QGridLayout()
        self.activity_grid = QGridLayout()
        results.addLayout(self.priority_grid)
        results.addLayout(self.activity_grid)
        self.cards = {}
        self.cards["review"] = self.indicator(
            "Por revisar / clasificar", "warning", {"pending_review": True}
        )
        self.cards["urgent"] = self.indicator(
            "Urgentes sin resolver", "danger",
            {"states": (*OPEN_STATES, "Por confirmar"), "priorities": ["Urgente"]},
        )

        principals_card, principals = make_card("SectionCard")
        principals_title = QLabel("Distribución por categoría principal")
        principals_title.setObjectName("SectionTitle")
        principals_title.setWordWrap(True)
        principals.addWidget(principals_title)
        self.principals = QListWidget()
        self.principals.setAlternatingRowColors(True)
        self.principals.itemActivated.connect(
            lambda item: self.open_filtered(item.data(Qt.UserRole))
        )
        principals.addWidget(self.principals, 1)

        recent_card, recent = make_card("SectionCard")
        recent_title = QLabel("Actividad reciente")
        recent_title.setObjectName("SectionTitle")
        recent.addWidget(recent_title)
        self.recent = QListWidget()
        self.recent.setAlternatingRowColors(True)
        self.recent.itemActivated.connect(self.open_recent)
        recent.addWidget(self.recent, 1)

        reminders_card, reminders = make_card("SectionCard")
        reminders_title = QLabel("Recordatorios vencidos")
        reminders_title.setObjectName("SectionTitle")
        reminders_title.setWordWrap(True)
        reminders.addWidget(reminders_title)
        self.reminders = QListWidget()
        self.reminders.setAlternatingRowColors(True)
        self.reminders.itemActivated.connect(self.open_recent)
        reminders.addWidget(self.reminders, 1)
        self.activity = (reminders_card, recent_card)
        self.compact = None
        self.arrange()

        summary_card, summary = make_card("SectionCard")
        heading = QLabel("Estado de los tickets")
        heading.setObjectName("SectionTitle")
        summary.addWidget(heading)
        metrics = WrappingRow()
        for key, label, tone, criteria in (
            ("total", "Total activo", "indigo", {}),
            ("open", "Abiertos", "accent", {"states": OPEN_STATES}),
            ("resolved", "Resueltos", "success", {"states": ["Resuelto"]}),
            ("rate", "Tasa de resolución", "success",
             {"states": (*OPEN_STATES, "Resuelto"), "pending_review": False}),
            ("days", "Días medios de resolución", "indigo",
             {"states": ["Resuelto"], "valid_duration": True}),
        ):
            self.cards[key] = self.indicator(label, tone, criteria)
            metrics.addWidget(self.cards[key])
        summary.addLayout(metrics)
        states = WrappingRow()
        self.states = {}
        for state in (*OPEN_STATES, "Por confirmar", "Cancelado"):
            control = QPushButton(state)
            control.clicked.connect(lambda _, value=state: self.open_filtered({"states": [value]}))
            states.addWidget(control)
            self.states[state] = control
        summary.addLayout(states)
        results.addWidget(summary_card)
        results.addWidget(principals_card)

    def indicator(self, label, tone, criteria):
        card = Card(label, tone)
        card.clicked.connect(lambda: self.open_filtered(criteria))
        return card

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.arrange()

    def arrange(self):
        compact = self.width() < 760
        if compact == self.compact:
            return
        self.compact = compact
        for grid, widgets in (
            (self.priority_grid, (self.cards["review"], self.cards["urgent"])),
            (self.activity_grid, self.activity),
        ):
            for index, widget in enumerate(widgets):
                grid.removeWidget(widget)
                grid.addWidget(widget, index if compact else 0, 0 if compact else index)
            grid.setColumnStretch(0, 1)
            grid.setColumnStretch(1, 0 if compact else 1)

    def open_filtered(self, criteria):
        start, end = self.range()
        self.open_tickets.emit(dict(criteria, date_from=start, date_to=end))

    def range(self):
        today = date.today()
        name = self.period.currentText()
        if name == "Este mes":
            return today.replace(day=1).isoformat(), today.isoformat()
        if name == "Últimos 30 días":
            return (today - timedelta(days=29)).isoformat(), today.isoformat()
        if name == "Año actual":
            return today.replace(month=1, day=1).isoformat(), today.isoformat()
        return None, None

    def refresh(self):
        self.results.setEnabled(False)
        self.feedback.setText("Cargando indicadores…")
        self.feedback.show()
        self.reader.request(partial(self.load, *self.range()))

    def load(self, start, end):
        return (
            self.store.search.stats(start, end),
            self.store.search.categories("principales"),
            self.store.search.tickets(date_from=start, date_to=end, limit=8),
            self.store.reminders.overdue(),
        )

    def read_failed(self):
        self.feedback.setText("No se pudieron cargar los indicadores. Pulse Actualizar para reintentar.")

    def render(self, data):
        stats, categories, recent, reminders = data
        self.feedback.hide()
        self.results.setEnabled(True)
        self.cards["total"].set(stats["total"])
        for state, control in self.states.items():
            control.setText(f"{state} · {stats['counts'].get(state, 0)}")
        self.cards["open"].set(stats["open"])
        self.cards["resolved"].set(stats["resolved"])
        self.cards["review"].set(stats["review"])
        self.cards["urgent"].set(stats["urgent"])
        self.cards["rate"].set(
            "N/D"
            if stats["resolution_rate"] is None
            else f"{stats['resolution_rate'] * 100:.1f} %"
        )
        self.cards["days"].set(
            "N/D" if stats["average_days"] is None else f"{stats['average_days']:.1f}"
        )
        self.principals.clear()
        for principal in categories:
            name = principal["nombre"]
            self.principals.addItem(f"{name}: {stats['principals'].get(name, 0)}")
            self.principals.item(self.principals.count() - 1).setData(
                Qt.UserRole, {"principal": principal["id"]}
            )
            for (key, _, tipo, label), count in stats["breakdown"].items():
                if key == principal["id"]:
                    self.principals.addItem(f"    {label}: {count}")
                    self.principals.item(self.principals.count() - 1).setData(
                        Qt.UserRole,
                        {"principal": key, "tipo": tipo, "missing_type": tipo is None},
                    )
        if "Sin clasificar" in stats["principals"]:
            self.principals.addItem(
                f"Sin clasificar: {stats['principals']['Sin clasificar']}"
            )
            self.principals.item(self.principals.count() - 1).setData(
                Qt.UserRole, {"unclassified": True}
            )
        self.recent.clear()
        for row in recent:
            self.recent.addItem(
                f"{row['codigo']} · {row['estado']} · {row['asunto'] or row['nombre']}"
            )
            self.recent.item(self.recent.count() - 1).setData(Qt.UserRole, row["id"])
        if not self.recent.count():
            self.recent.addItem("Sin actividad todavía.")
        self.reminders.clear()
        for row in reminders:
            self.reminders.addItem(
                f"{row['fecha_objetivo']} · {row['codigo']} · {row['nota'] or 'Sin nota'}"
            )
            self.reminders.item(self.reminders.count() - 1).setData(
                Qt.UserRole, row["ticket_id"]
            )
        if not self.reminders.count():
            self.reminders.addItem("Sin recordatorios vencidos.")

    def open_recent(self, item):
        key = item.data(Qt.UserRole)
        if key:
            from .tickets_page import TicketDetail

            rows = self.store.tickets.rows("tickets", id=key)
            if rows:
                TicketDetail(self.store, rows[0], self).exec()

