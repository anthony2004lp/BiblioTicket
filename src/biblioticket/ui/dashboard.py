"""Panel de inicio con indicadores conciliados y actividad reciente."""

from datetime import date, timedelta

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

from .design import ChoiceBox, make_card


class Card(QFrame):
    clicked = Signal()

    def __init__(self, title, tone="", parent=None):
        super().__init__(parent)
        self.setObjectName("KpiCard")
        self.setProperty("interactive", True)
        if tone:
            self.setProperty("tone", tone)
        self.setCursor(Qt.PointingHandCursor)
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
            "Indicadores calculados desde SQLite. La tasa excluye cancelados y "
            "clasificación pendiente; «N/D» indica denominador cero."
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

        grid = QGridLayout()
        grid.setSpacing(10)
        self.cards = {}
        tone_map = {
            "total": "indigo",
            "open": "accent",
            "Pendiente": "orange",
            "En proceso": "teal",
            "En espera": "violet",
            "Por corregir": "rose",
            "Por consultar": "cyan",
            "resolved": "success",
            "review": "warning",
            "rate": "success",
            "days": "indigo",
        }
        definitions = (
            ("total", "Total activo"),
            ("open", "Abiertos"),
            *((state, state) for state in OPEN_STATES),
            ("resolved", "Resueltos"),
            ("review", "Por revisar / clasificar"),
            ("rate", "Tasa de resolución"),
            ("days", "Días medios de resolución"),
        )
        for index, (key, label) in enumerate(definitions):
            card = Card(label, tone=tone_map.get(key, ""))
            self.cards[key] = card
            grid.addWidget(card, index // 4, index % 4)
        layout.addLayout(grid)
        targets = {
            "total": {},
            "open": {"states": OPEN_STATES},
            "resolved": {"states": ["Resuelto"]},
            "review": {"pending_review": True},
            "rate": {"states": (*OPEN_STATES, "Resuelto"), "pending_review": False},
            "days": {"states": ["Resuelto"], "valid_duration": True},
        }
        targets.update({state: {"states": [state]} for state in OPEN_STATES})
        for key, criteria in targets.items():
            self.cards[key].clicked.connect(lambda f=criteria: self.open_filtered(f))

        columns = QHBoxLayout()
        columns.setSpacing(12)
        layout.addLayout(columns, 1)

        principals_card, principals = make_card("SectionCard")
        principals_title = QLabel("Distribución por categoría principal")
        principals_title.setObjectName("SectionTitle")
        principals_title.setWordWrap(True)
        principals.addWidget(principals_title)
        self.principals = QListWidget()
        self.principals.setAlternatingRowColors(True)
        self.principals.itemDoubleClicked.connect(
            lambda item: self.open_filtered(item.data(Qt.UserRole))
        )
        principals.addWidget(self.principals, 1)
        columns.addWidget(principals_card, 1)

        recent_card, recent = make_card("SectionCard")
        recent_title = QLabel("Actividad reciente")
        recent_title.setObjectName("SectionTitle")
        recent.addWidget(recent_title)
        self.recent = QListWidget()
        self.recent.setAlternatingRowColors(True)
        self.recent.itemDoubleClicked.connect(self.open_recent)
        recent.addWidget(self.recent, 1)
        columns.addWidget(recent_card, 1)

        reminders_card, reminders = make_card("SectionCard")
        reminders_title = QLabel("Recordatorios vencidos")
        reminders_title.setObjectName("SectionTitle")
        reminders_title.setWordWrap(True)
        reminders.addWidget(reminders_title)
        self.reminders = QListWidget()
        self.reminders.setAlternatingRowColors(True)
        self.reminders.itemDoubleClicked.connect(self.open_reminder)
        reminders.addWidget(self.reminders, 1)
        columns.addWidget(reminders_card, 1)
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
        self.cards["review"].set(stats["review"])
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
