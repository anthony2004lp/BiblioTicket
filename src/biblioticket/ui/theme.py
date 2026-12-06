"""Tokens visuales y hoja de estilo clara/oscura."""

TOKENS = {
    "claro": {
        "bg": "#f4f6f9",
        "surface": "#ffffff",
        "surface_alt": "#eef2f7",
        "text": "#17222e",
        "muted": "#5b6b7c",
        "border": "#d5dde7",
        "accent": "#1f6feb",
        "accent_text": "#ffffff",
        "danger": "#b42318",
        "success": "#067647",
        "warning": "#b54708",
    },
    "oscuro": {
        "bg": "#151a20",
        "surface": "#1e252e",
        "surface_alt": "#26303b",
        "text": "#eef2f7",
        "muted": "#a7b4c2",
        "border": "#35414e",
        "accent": "#5b9cf8",
        "accent_text": "#0b1220",
        "danger": "#ff8a80",
        "success": "#6ee7a8",
        "warning": "#f5c26b",
    },
}


def stylesheet(name):
    t = TOKENS.get(name.casefold(), TOKENS["claro"])
    return f"""
    QWidget {{ background: {t['bg']}; color: {t['text']};
        font-family: 'Segoe UI'; font-size: 10pt; }}
    QMainWindow, QDialog {{ background: {t['bg']}; }}
    QFrame#Card, QGroupBox {{ background: {t['surface']};
        border: 1px solid {t['border']}; border-radius: 8px; }}
    QGroupBox {{ margin-top: 10px; padding: 10px; font-weight: 600; }}
    QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; }}
    QLabel#Title {{ font-size: 18pt; font-weight: 700; }}
    QLabel#Subtitle {{ color: {t['muted']}; }}
    QLabel#Kpi {{ font-size: 20pt; font-weight: 700; }}
    QLabel#KpiLabel {{ color: {t['muted']}; font-size: 9pt; }}
    QPushButton {{ background: {t['surface']}; border: 1px solid {t['border']};
        border-radius: 6px; padding: 6px 12px; }}
    QPushButton:hover {{ background: {t['surface_alt']}; }}
    QPushButton:focus {{ border: 2px solid {t['accent']}; }}
    QPushButton#Primary {{ background: {t['accent']}; color: {t['accent_text']};
        border: 1px solid {t['accent']}; font-weight: 600; }}
    QPushButton#Primary:hover {{ background: {t['accent']}; }}
    QPushButton:disabled {{ color: {t['muted']}; }}
    QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QDateEdit, QSpinBox {{
        background: {t['surface']}; border: 1px solid {t['border']};
        border-radius: 6px; padding: 5px 7px; selection-background-color: {t['accent']}; }}
    QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus,
    QDateEdit:focus, QSpinBox:focus {{ border: 2px solid {t['accent']}; }}
    QListWidget, QTableWidget, QTreeWidget, QTextBrowser {{
        background: {t['surface']}; border: 1px solid {t['border']};
        border-radius: 6px; alternate-background-color: {t['surface_alt']}; }}
    QListWidget::item, QTableWidget::item {{ padding: 4px; }}
    QListWidget::item:selected, QTableWidget::item:selected {{
        background: {t['accent']}; color: {t['accent_text']}; }}
    QHeaderView::section {{ background: {t['surface_alt']}; color: {t['text']};
        border: 0; border-bottom: 1px solid {t['border']}; padding: 6px; font-weight: 600; }}
    QListWidget#Sidebar {{ background: {t['surface']}; border: 0;
        border-right: 1px solid {t['border']}; border-radius: 0; padding: 8px; }}
    QListWidget#Sidebar::item {{ padding: 10px 12px; border-radius: 6px; margin: 1px 0; }}
    QListWidget#Sidebar::item:selected {{ background: {t['accent']};
        color: {t['accent_text']}; }}
    QStatusBar {{ background: {t['surface']}; border-top: 1px solid {t['border']};
        color: {t['muted']}; }}
    QTabWidget::pane {{ border: 1px solid {t['border']}; border-radius: 6px; }}
    QTabBar::tab {{ padding: 7px 14px; background: transparent; }}
    QTabBar::tab:selected {{ border-bottom: 2px solid {t['accent']}; font-weight: 600; }}
    QToolTip {{ background: {t['surface']}; color: {t['text']};
        border: 1px solid {t['border']}; }}
    QCheckBox, QRadioButton {{ spacing: 6px; }}
    QScrollArea {{ border: 0; }}
    """
