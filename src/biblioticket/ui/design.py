"""Componentes visuales reutilizables, iconografía vectorial y transiciones."""

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QModelIndex,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QIcon,
    QPainter,
    QPalette,
    QPen,
    QPixmap,
    QPolygonF,
    QStandardItem,
    QStandardItemModel,
)
from PySide6.QtWidgets import (
    QComboBox,
    QCompleter,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QListView,
    QProxyStyle,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .theme import tokens


def fit_dialog(dialog, width, height):
    """Limita el tamaño inicial al área útil del monitor y a la ventana de origen."""
    available = dialog.screen().availableGeometry().size() - QSize(32, 64)
    parent = dialog.parentWidget()
    if parent and parent.window().isVisible():
        available = available.boundedTo(parent.window().size())
    dialog.resize(QSize(width, height).boundedTo(available))


class ChoiceBox(QComboBox):
    """Muestra opciones completas aunque el campo del formulario sea estrecho."""

    POPUP_WIDTH = 520

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(8)
        view = QListView()
        view.setUniformItemSizes(True)
        view.setTextElideMode(Qt.ElideRight)
        self.setView(view)

    def popup_limit(self):
        """Ancho máximo del desplegable, sin cubrir toda la pantalla."""
        available = self.screen().availableGeometry().width() - 8
        return min(available, max(self.width(), self.POPUP_WIDTH))

    def showPopup(self):
        view = self.view()
        metrics = self.fontMetrics()
        widths = [metrics.horizontalAdvance(self.itemText(i)) for i in range(self.count())]
        content = max(view.sizeHintForColumn(self.modelColumn()), max(widths, default=0))
        margin = 2 * view.frameWidth() + view.verticalScrollBar().sizeHint().width() + 12
        available = self.screen().availableGeometry().width() - 8
        limit = min(available, max(self.popup_limit(), content + margin))
        for index, width in enumerate(widths):
            if width + margin > limit and self.itemData(index, Qt.ToolTipRole) is None:
                self.setItemData(index, self.itemText(index), Qt.ToolTipRole)
        view.setMinimumWidth(min(max(self.width(), content + margin), limit))
        view.setMaximumWidth(limit)
        super().showPopup()

    def fit_completer(self):
        """Aplica el mismo límite al desplegable del autocompletado."""
        completer = self.completer()
        if completer is None:
            return
        popup = completer.popup()
        if popup is None:
            return
        limit = self.popup_limit()
        popup.setMinimumWidth(min(self.width(), limit))
        popup.setMaximumWidth(limit)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_completer()


class ApplicantDelegate(QStyledItemDelegate):
    NAME = Qt.UserRole + 1
    DETAILS = Qt.UserRole + 2

    def sizeHint(self, option, index):
        return QSize(1, option.fontMetrics.height() * 2 + 12)

    def paint(self, painter, option, index):
        styled = QStyleOptionViewItem(option)
        self.initStyleOption(styled, index)
        styled.text = ""
        styled.widget.style().drawControl(QStyle.CE_ItemViewItem, styled, painter, styled.widget)
        rect = styled.rect.adjusted(10, 5, -10, -5)
        selected = bool(styled.state & QStyle.State_Selected)
        painter.save()
        painter.setPen(styled.palette.color(QPalette.HighlightedText if selected else QPalette.Text))
        bold = QFont(styled.font)
        bold.setBold(True)
        painter.setFont(bold)
        metrics = QFontMetrics(bold)
        name = metrics.elidedText(index.data(self.NAME) or "", Qt.ElideRight, rect.width())
        painter.drawText(rect.left(), rect.top() + metrics.ascent(), name)
        painter.setFont(styled.font)
        if not selected:
            painter.setPen(styled.palette.color(QPalette.PlaceholderText))
        metrics = styled.fontMetrics
        details = metrics.elidedText(index.data(self.DETAILS) or "", Qt.ElideRight, rect.width())
        painter.drawText(rect.left(), rect.top() + metrics.height() + metrics.ascent(), details)
        painter.restore()


class ApplicantPicker(QWidget):
    """Busca solicitantes sin confundir el texto escrito con una selección."""

    selected = Signal()
    MAX_WIDTH = 420
    MAX_ROWS = 6

    def __init__(self, people, parent=None):
        super().__init__(parent)
        self._person = None
        self._names = {}
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar por nombre, usuario o correo")
        self.search.setAccessibleName("Catálogo de solicitantes")
        self.setFocusProxy(self.search)
        layout.addWidget(self.search, 1)
        self.browse = QToolButton()
        self.browse.setArrowType(Qt.DownArrow)
        self.browse.setAccessibleName("Mostrar solicitantes")
        self.browse.setToolTip(self.browse.accessibleName())
        self.browse.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self.browse.clicked.connect(self.show_all)
        layout.addWidget(self.browse)

        model = QStandardItemModel(self)
        for person in sorted(people, key=lambda p: ((p["nombre"] or "").casefold(), p["id"])):
            name = person["nombre"] or ""
            details = " · ".join(person[field] for field in ("user", "empresa", "email") if person[field])
            label = " · ".join(part for part in (name, details) if part)
            item = QStandardItem(label)
            item.setData(person["id"], Qt.UserRole)
            item.setData(name, ApplicantDelegate.NAME)
            item.setData(details or f"ID {person['id']}", ApplicantDelegate.DETAILS)
            item.setToolTip(f"{label} · ID {person['id']}")
            model.appendRow(item)
            self._names[person["id"]] = name

        self.popup = QListView()
        self.popup.setObjectName("ApplicantPopup")
        self.popup.setItemDelegate(ApplicantDelegate(self.popup))
        self.popup.setUniformItemSizes(True)
        self.popup.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.completer = QCompleter(model, self)
        self.completer.setCompletionRole(Qt.DisplayRole)
        self.completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.completer.setFilterMode(Qt.MatchContains)
        self.completer.setMaxVisibleItems(self.MAX_ROWS)
        self.completer.setPopup(self.popup)
        self.completer.setWidget(self.search)
        self.completer.activated[QModelIndex].connect(self.choose)
        self.search.textEdited.connect(self.suggest)
        self.search.installEventFilter(self)

    def eventFilter(self, watched, event):
        if watched is self.search and event.type() == QEvent.KeyPress:
            if event.key() in (Qt.Key_Return, Qt.Key_Enter):
                if self.popup.isVisible():
                    self.choose(self.popup.currentIndex())
                return True
            if event.key() == Qt.Key_Escape and self.popup.isVisible():
                self.clear_search()
                return True
        elif watched is self.search and event.type() == QEvent.FocusOut:
            QTimer.singleShot(0, self, self.restore_unfinished_search)
        return super().eventFilter(watched, event)

    def show_all(self):
        self.search.setFocus()
        self.suggest("")

    def suggest(self, text):
        self.completer.setCompletionPrefix(text.strip())
        model = self.completer.completionModel()
        if model.rowCount() == 0:
            self.popup.hide()
            return
        width = min(self.width(), self.MAX_WIDTH, self.screen().availableGeometry().width() - 8)
        self.popup.setPalette(self.search.palette())
        self.popup.setFixedWidth(width)
        self.completer.complete(QRect(0, 0, width, self.search.height()))
        self.popup.setCurrentIndex(model.index(0, 0) if model.rowCount() == 1 else QModelIndex())

    def choose(self, index):
        if index.isValid():
            self.select(index.data(Qt.UserRole))

    def select(self, key):
        self._person = key if key in self._names else None
        self.clear_search()
        if self._person is not None:
            self.selected.emit()

    def restore_unfinished_search(self):
        if not self.search.hasFocus() and not self.popup.isVisible():
            self.clear_search()

    def clear_search(self):
        self.popup.hide()
        self.search.setText(self._names.get(self._person, ""))

    def selected_data(self):
        if self.search.text() == self._names.get(self._person):
            return self._person
        return None


class WrappingRow(QLayout):
    """Distribuye controles en tantas filas como requiera el ancho disponible."""

    def __init__(self):
        super().__init__()
        self.items = []
        self.setContentsMargins(0, 0, 0, 0)
        self.setSpacing(8)

    def addItem(self, item):
        self.items.append(item)

    def count(self):
        return len(self.items)

    def itemAt(self, index):
        return self.items[index] if 0 <= index < len(self.items) else None

    def takeAt(self, index):
        return self.items.pop(index) if 0 <= index < len(self.items) else None

    def minimumSize(self):
        size = QSize(0, 0)
        for item in self.items:
            size = size.expandedTo(item.minimumSize())
        return size

    def sizeHint(self):
        return self.minimumSize()

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._arrange(QRect(0, 0, width, 0), False)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._arrange(rect, True)

    def _arrange(self, rect, place):
        x, y, height = rect.x(), rect.y(), 0
        gap = self.spacing()
        for item in self.items:
            size = item.sizeHint()
            if height and x + size.width() > rect.right() + 1:
                x = rect.x()
                y += height + gap
                height = 0
            if place:
                item.setGeometry(QRect(x, y, size.width(), size.height()))
            x += size.width() + gap
            height = max(height, size.height())
        return y + height - rect.y()


def repolish(widget):
    """Reaplica el estilo Qt tras cambiar propiedades dinámicas."""
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


def status_tone(state):
    """Mapea un estado de ticket a un tono semántico visual."""
    if state == "Resuelto":
        return "success"
    if state in ("Por corregir", "Por consultar", "Por confirmar"):
        return "warning"
    if state == "Cancelado":
        return "danger"
    if state in ("Pendiente", "En proceso", "En espera"):
        return "accent"
    return "neutral"


def priority_tone(priority):
    """Mapea una prioridad de ticket a un tono semántico visual."""
    if priority == "Urgente":
        return "danger"
    if priority == "Alta":
        return "warning"
    if priority == "Media":
        return "accent"
    return "neutral"


def tone_colors(tone, theme_name="Claro"):
    """Devuelve (fondo, texto) para un tono semántico según el tema."""
    t = tokens(theme_name)
    mapping = {
        "accent": (t["accent_soft"], t["badge_accent_fg"]),
        "success": (t["success_soft"], t["badge_success_fg"]),
        "warning": (t["warning_soft"], t["badge_warning_fg"]),
        "danger": (t["danger_soft"], t["badge_danger_fg"]),
        "indigo": (t["indigo_soft"], t["badge_indigo_fg"]),
        "teal": (t["teal_soft"], t["badge_teal_fg"]),
        "violet": (t["violet_soft"], t["badge_violet_fg"]),
        "orange": (t["orange_soft"], t["badge_orange_fg"]),
        "rose": (t["rose_soft"], t["badge_rose_fg"]),
        "cyan": (t["cyan_soft"], t["badge_cyan_fg"]),
    }
    return mapping.get(tone, (t["surface_alt"], t["muted"]))


def make_badge(text, tone="neutral"):
    """Crea una etiqueta tipo insignia con texto legible y tono semántico."""
    badge = QLabel(text)
    badge.setObjectName("Badge")
    badge.setProperty("tone", tone)
    badge.setAlignment(Qt.AlignCenter)
    return badge


def make_card(object_name="Card", margins=(14, 14, 14, 14), spacing=10):
    """Crea una tarjeta contenedora estándar con márgenes uniformes."""
    card = QFrame()
    card.setObjectName(object_name)
    layout = QVBoxLayout(card)
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)
    return card, layout


def nav_icon(route, color, size=18):
    """Dibuja un icono vectorial nítido (2x DPI) para navegación o acciones."""
    ratio = 2
    canvas = QPixmap(size * ratio, size * ratio)
    canvas.setDevicePixelRatio(ratio)
    canvas.fill(Qt.transparent)
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.Antialiasing)
    pen = QPen(QColor(color), 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    painter.setPen(pen)

    s = float(size)
    if route == "Inicio":
        painter.drawRoundedRect(QRectF(2.5, 2.5, 5.5, 5.5), 1.4, 1.4)
        painter.drawRoundedRect(QRectF(10.0, 2.5, 5.5, 5.5), 1.4, 1.4)
        painter.drawRoundedRect(QRectF(2.5, 10.0, 5.5, 5.5), 1.4, 1.4)
        painter.drawRoundedRect(QRectF(10.0, 10.0, 5.5, 5.5), 1.4, 1.4)
    elif route == "Tickets":
        painter.drawRoundedRect(QRectF(2.5, 3.0, 13.0, 12.0), 2.0, 2.0)
        painter.drawLine(QPointF(5.5, 7.0), QPointF(12.5, 7.0))
        painter.drawLine(QPointF(5.5, 10.5), QPointF(10.5, 10.5))
    elif route == "Importar":
        painter.drawLine(QPointF(9.0, 2.5), QPointF(9.0, 11.0))
        painter.drawLine(QPointF(5.8, 8.2), QPointF(9.0, 11.4))
        painter.drawLine(QPointF(12.2, 8.2), QPointF(9.0, 11.4))
        painter.drawLine(QPointF(3.0, 12.5), QPointF(3.0, 15.0))
        painter.drawLine(QPointF(3.0, 15.0), QPointF(15.0, 15.0))
        painter.drawLine(QPointF(15.0, 15.0), QPointF(15.0, 12.5))
    elif route == "Biblioteca":
        painter.drawRoundedRect(QRectF(3.0, 2.5, 12.0, 13.0), 1.8, 1.8)
        painter.drawLine(QPointF(6.5, 2.5), QPointF(6.5, 15.5))
        painter.drawLine(QPointF(9.0, 6.5), QPointF(12.5, 6.5))
        painter.drawLine(QPointF(9.0, 9.5), QPointF(12.5, 9.5))
    elif route == "Asistente IA":
        star = QPolygonF(
            [
                QPointF(9.0, 2.2),
                QPointF(10.7, 7.0),
                QPointF(15.5, 8.7),
                QPointF(10.7, 10.4),
                QPointF(9.0, 15.2),
                QPointF(7.3, 10.4),
                QPointF(2.5, 8.7),
                QPointF(7.3, 7.0),
            ]
        )
        painter.drawPolygon(star)
    elif route == "Recordatorios":
        painter.drawRoundedRect(QRectF(4.0, 4.0, 10.0, 9.0), 4.0, 4.0)
        painter.drawLine(QPointF(2.8, 13.0), QPointF(15.2, 13.0))
        painter.drawLine(QPointF(7.5, 15.2), QPointF(10.5, 15.2))
    elif route == "Reportes":
        painter.drawLine(QPointF(3.0, 15.0), QPointF(15.0, 15.0))
        painter.drawRoundedRect(QRectF(4.0, 9.5, 2.4, 5.5), 0.8, 0.8)
        painter.drawRoundedRect(QRectF(7.8, 6.0, 2.4, 9.0), 0.8, 0.8)
        painter.drawRoundedRect(QRectF(11.6, 3.2, 2.4, 11.8), 0.8, 0.8)
    elif route == "Administración":
        for y, x in ((5.0, 6.2), (9.0, 12.0), (13.0, 8.0)):
            painter.drawLine(QPointF(2.8, y), QPointF(15.2, y))
            painter.drawEllipse(QPointF(x, y), 1.9, 1.9)
    elif route == "Configuración":
        painter.drawEllipse(QPointF(s / 2, s / 2), 2.5, 2.5)
        painter.drawEllipse(QPointF(s / 2, s / 2), 5.6, 5.6)
    else:
        painter.drawEllipse(QPointF(s / 2, s / 2), 5.0, 5.0)
    painter.end()
    return QIcon(canvas)


class SidebarDelegate(QStyledItemDelegate):
    """Dibuja un indicador lateral en la ruta activa sin alterar el texto del ítem."""

    def __init__(self, accent_color="#2563EB", parent=None):
        super().__init__(parent)
        self.accent_color = accent_color

    def set_accent(self, color):
        self.accent_color = color

    def sizeHint(self, option, index):
        base = super().sizeHint(option, index)
        return QSize(base.width(), max(38, base.height()))

    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        if option.state & QStyle.State_Selected:
            painter.save()
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(self.accent_color))
            rect = option.rect
            bar = QRectF(rect.left() + 2, rect.top() + 8, 3.5, rect.height() - 16)
            painter.drawRoundedRect(bar, 1.75, 1.75)
            painter.restore()


def fade_to_page(stack, index):
    """Cambia de vista en QStackedWidget con una transición ligera de opacidad."""
    if index < 0 or index >= stack.count():
        return
    if stack.currentIndex() == index:
        return
    old_anim = getattr(stack, "_fade_anim", None)
    if old_anim is not None:
        old_anim.stop()
        stack.currentWidget().setGraphicsEffect(None)
        old_anim.deleteLater()
        stack._fade_anim = None
    stack.setCurrentIndex(index)
    widget = stack.currentWidget()
    if not widget or not stack.isVisible():
        return
    effect = QGraphicsOpacityEffect(widget)
    widget.setGraphicsEffect(effect)
    animation = QPropertyAnimation(effect, b"opacity", stack)
    animation.setDuration(140)
    animation.setStartValue(0.86)
    animation.setEndValue(1.0)
    animation.setEasingCurve(QEasingCurve.OutCubic)

    def cleanup():
        if widget.graphicsEffect() is effect:
            widget.setGraphicsEffect(None)
        stack._fade_anim = None
        animation.deleteLater()

    animation.finished.connect(cleanup)
    stack._fade_anim = animation
    animation.start()


class ModernStyle(QProxyStyle):
    """Dibuja indicadores de checkbox y flechas nítidas sin recursos externos."""

    def __init__(self, theme_name="Claro"):
        super().__init__("Fusion")
        self.theme_name = theme_name

    def set_theme(self, theme_name):
        self.theme_name = theme_name

    def drawPrimitive(self, element, option, painter, widget=None):
        t = tokens(self.theme_name)
        if element == QStyle.PE_IndicatorCheckBox:
            painter.save()
            painter.setRenderHint(QPainter.Antialiasing)
            rect = QRectF(option.rect).adjusted(0.8, 0.8, -0.8, -0.8)
            checked = bool(option.state & QStyle.State_On)
            enabled = bool(option.state & QStyle.State_Enabled)
            if not enabled:
                border = t["border"]
                fill = t["disabled_bg"]
            elif checked:
                border = t["accent"]
                fill = t["accent"]
            elif option.state & QStyle.State_MouseOver:
                border = t["accent"]
                fill = t["surface"]
            else:
                border = t["muted"]
                fill = t["surface"]
            painter.setPen(QPen(QColor(border), 1.5))
            painter.setBrush(QColor(fill))
            painter.drawRoundedRect(rect, 3.0, 3.0)
            if checked:
                tick = QColor(t["accent_text"] if enabled else t["disabled_text"])
                painter.setPen(QPen(tick, 1.9, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                cx = rect.center().x()
                cy = rect.center().y()
                painter.drawLine(QPointF(rect.left() + 2.8, cy + 0.2), QPointF(cx - 0.7, rect.bottom() - 2.8))
                painter.drawLine(QPointF(cx - 0.7, rect.bottom() - 2.8), QPointF(rect.right() - 2.8, rect.top() + 3.0))
            painter.restore()
            return
        if element in (
            QStyle.PE_IndicatorArrowDown,
            QStyle.PE_IndicatorSpinUp,
            QStyle.PE_IndicatorSpinDown,
        ):
            painter.save()
            painter.setRenderHint(QPainter.Antialiasing)
            enabled = bool(option.state & QStyle.State_Enabled)
            color = QColor(t["muted"] if enabled else t["disabled_text"])
            painter.setPen(QPen(color, 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            cx = option.rect.center().x()
            cy = option.rect.center().y()
            if element == QStyle.PE_IndicatorSpinUp:
                painter.drawLine(QPointF(cx - 3.2, cy + 1.5), QPointF(cx, cy - 1.8))
                painter.drawLine(QPointF(cx, cy - 1.8), QPointF(cx + 3.2, cy + 1.5))
            else:
                painter.drawLine(QPointF(cx - 3.4, cy - 1.5), QPointF(cx, cy + 2.0))
                painter.drawLine(QPointF(cx, cy + 2.0), QPointF(cx + 3.4, cy - 1.5))
            painter.restore()
            return
        super().drawPrimitive(element, option, painter, widget)

