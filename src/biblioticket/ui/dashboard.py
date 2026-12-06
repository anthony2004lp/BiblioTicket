"""Panel de inicio con indicadores conciliados y actividad reciente."""

from datetime import date, timedelta

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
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


class Card(QFrame):
    clicked = Signal()

    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.setCursor(Qt.PointingHandCursor)
        layout = QVBoxLayout(self)
        self.value = QLabel("—")
        self.value.setObjectName("Kpi")
        self.caption = QLabel(title)
        self.caption.setObjectName("KpiLabel")
        layout.addWidget(self.value)
        layout.addWidget(self.caption)

    def set(self, value, caption=None):
        self.value.setText(str(value))
        if caption:
            self.caption.setText(caption)

    def mouseReleaseEvent(self, event):
        self.clicked.emit()
        super().mouseReleaseEvent(event)


class DashboardPage(QWidget):
    open_tickets = Signal(dict)

    def __init__(self, store, window):
        super().__init__()
        self.store = store
        self.window = window
        layout = QVBoxLayout(self)
        title = QLabel("Inicio")
        title.setObjectName("Title")
        layout.addWidget(title)
        subtitle = QLabel(
            "Indicadores calculados desde SQLite. La tasa excluye cancelados y "
            "clasificación pendiente; «N/D» indica denominador cero."
        )
        subtitle.setObjectName("Subtitle")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        period = QHBoxLayout()
        period.addWidget(QLabel("Periodo"))
        self.period = QComboBox()
        self.period.addItems(["Todo", "Este mes", "Últimos 30 días", "Año actual"])
        self.period.currentIndexChanged.connect(self.refresh)
        period.addWidget(self.period)
        period.addStretch()
        button = QPushButton("Actualizar")
        button.clicked.connect(self.refresh)
        period.addWidget(button)
        layout.addLayout(period)

        grid = QGridLayout()
        self.cards = {}
        definitions = (
            ("total", "Total activo"),
            ("open", "Abiertos"),
            *((state, state) for state in OPEN_STATES),
            ("resolved", "Resueltos"),
            ("urgent", "Urgente sin resolver"),
            ("review", "Por revisar / clasificar"),
            ("cancelled", "Cancelados"),
            ("rate", "Tasa de resolución"),
            ("days", "Días medios de resolución"),
        )
        for index, (key, label) in enumerate(definitions):
            card = Card(label)
            self.cards[key] = card
            grid.addWidget(card, index // 4, index % 4)
        layout.addLayout(grid)
        targets = {
            "total": {},
            "open": {"states": OPEN_STATES},
            "resolved": {"states": ["Resuelto"]},
            "cancelled": {"states": ["Cancelado"]},
            "review": {"pending_review": True},
            "urgent": {
                "states": (*OPEN_STATES, "Por confirmar"),
                "priorities": ["Urgente"],
            },
            "rate": {"states": (*OPEN_STATES, "Resuelto"), "pending_review": False},
            "days": {"states": ["Resuelto"], "valid_duration": True},
        }
        targets.update({state: {"states": [state]} for state in OPEN_STATES})
        for key, criteria in targets.items():
            self.cards[key].clicked.connect(lambda f=criteria: self.open_filtered(f))

        columns = QHBoxLayout()
        layout.addLayout(columns, 1)
        principals = QVBoxLayout()
        principals.addWidget(QLabel("Distribución por categoría principal"))
        self.principals = QListWidget()
        self.principals.itemDoubleClicked.connect(
            lambda item: self.open_filtered(item.data(Qt.UserRole))
        )
        principals.addWidget(self.principals)
        columns.addLayout(principals, 1)
        recent = QVBoxLayout()
        recent.addWidget(QLabel("Actividad reciente"))
        self.recent = QListWidget()
        self.recent.itemDoubleClicked.connect(self.open_recent)
        recent.addWidget(self.recent)
        columns.addLayout(recent, 1)
        reminders = QVBoxLayout()
        reminders.addWidget(QLabel("Recordatorios vencidos"))
        self.reminders = QListWidget()
        self.reminders.itemDoubleClicked.connect(self.open_reminder)
        reminders.addWidget(self.reminders)
        columns.addLayout(reminders, 1)
        self.refresh()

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
        start, end = self.range()
        stats = self.store.search.stats(start, end)
        self.cards["total"].set(stats["total"])
        for state in OPEN_STATES:
            self.cards[state].set(stats["counts"][state])
        self.cards["open"].set(stats["open"])
        self.cards["resolved"].set(stats["resolved"])
        self.cards["urgent"].set(stats["urgent"])
        self.cards["review"].set(stats["review"])
        self.cards["cancelled"].set(stats["cancelled"])
        self.cards["rate"].set(
            "N/D"
            if stats["resolution_rate"] is None
            else f"{stats['resolution_rate'] * 100:.1f} %"
        )
        self.cards["days"].set(
            "N/D" if stats["average_days"] is None else f"{stats['average_days']:.1f}"
        )
        self.principals.clear()
        for principal in self.store.search.categories("principales"):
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
        for row in self.store.search.tickets(date_from=start, date_to=end, limit=8):
            self.recent.addItem(
                f"{row['codigo']} · {row['estado']} · {row['asunto'] or row['nombre']}"
            )
            self.recent.item(self.recent.count() - 1).setData(Qt.UserRole, row["id"])
        if not self.recent.count():
            self.recent.addItem("Sin actividad todavía.")
        self.reminders.clear()
        for row in self.store.reminders.overdue():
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

    def open_reminder(self, item):
        key = item.data(Qt.UserRole)
        if key:
            self.open_recent(item)
