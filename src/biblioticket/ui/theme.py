"""Tokens visuales centralizados y hoja de estilo clara/oscura."""

TYPOGRAPHY = {
    "family": "'Segoe UI', 'Segoe UI Variable', sans-serif",
    "mono": "'Consolas', 'Cascadia Mono', monospace",
    "size_body": "10pt",
    "size_small": "9pt",
    "size_section": "11pt",
    "size_subtitle": "9.5pt",
    "size_title": "18pt",
    "size_kpi": "20pt",
}

SPACING = {
    "xs": 4,
    "sm": 8,
    "md": 12,
    "lg": 16,
    "xl": 24,
}

RADII = {
    "sm": 6,
    "md": 8,
    "lg": 12,
}

TOKENS = {
    "claro": {
        "bg": "#F8FAFC",
        "surface": "#FFFFFF",
        "surface_alt": "#F1F5F9",
        "surface_subtle": "#EFF6FF",
        "text": "#0F172A",
        "muted": "#64748B",
        "border": "#E2E8F0",
        "border_strong": "#CBD5E1",
        "accent": "#2563EB",
        "accent_hover": "#1D4ED8",
        "accent_pressed": "#1E40AF",
        "accent_soft": "#DBEAFE",
        "accent_text": "#FFFFFF",
        "badge_accent_fg": "#1D4ED8",
        "success": "#16A34A",
        "success_soft": "#DCFCE7",
        "badge_success_fg": "#16A34A",
        "warning": "#D97706",
        "warning_soft": "#FEF3C7",
        "badge_warning_fg": "#B45309",
        "danger": "#DC2626",
        "danger_soft": "#FEE2E2",
        "badge_danger_fg": "#DC2626",
        "indigo": "#4F46E5",
        "indigo_soft": "#E0E7FF",
        "badge_indigo_fg": "#4338CA",
        "teal": "#0D9488",
        "teal_soft": "#CCFBF1",
        "badge_teal_fg": "#0F766E",
        "violet": "#7C3AED",
        "violet_soft": "#EDE9FE",
        "badge_violet_fg": "#6D28D9",
        "orange": "#EA580C",
        "orange_soft": "#FFEDD5",
        "badge_orange_fg": "#C2410C",
        "rose": "#E11D48",
        "rose_soft": "#FFE4E6",
        "badge_rose_fg": "#BE123C",
        "cyan": "#0891B2",
        "cyan_soft": "#CFFAFE",
        "badge_cyan_fg": "#0E7490",
        "disabled_bg": "#F1F5F9",
        "disabled_text": "#94A3B8",
        "scrollbar": "#CBD5E1",
        "scrollbar_hover": "#94A3B8",
    },
    "oscuro": {
        "bg": "#0F172A",
        "surface": "#1E293B",
        "surface_alt": "#263449",
        "surface_subtle": "#1E3A5F",
        "text": "#F8FAFC",
        "muted": "#94A3B8",
        "border": "#334155",
        "border_strong": "#475569",
        "accent": "#3B82F6",
        "accent_hover": "#2563EB",
        "accent_pressed": "#1D4ED8",
        "accent_soft": "#1E3A8A",
        "accent_text": "#FFFFFF",
        "badge_accent_fg": "#93C5FD",
        "success": "#22C55E",
        "success_soft": "#14532D",
        "badge_success_fg": "#86EFAC",
        "warning": "#F59E0B",
        "warning_soft": "#78350F",
        "badge_warning_fg": "#FCD34D",
        "danger": "#EF4444",
        "danger_soft": "#7F1D1D",
        "badge_danger_fg": "#FCA5A5",
        "indigo": "#818CF8",
        "indigo_soft": "#312E81",
        "badge_indigo_fg": "#A5B4FC",
        "teal": "#2DD4BF",
        "teal_soft": "#134E4A",
        "badge_teal_fg": "#5EEAD4",
        "violet": "#A78BFA",
        "violet_soft": "#4C1D95",
        "badge_violet_fg": "#C4B5FD",
        "orange": "#FB923C",
        "orange_soft": "#7C2D12",
        "badge_orange_fg": "#FDBA74",
        "rose": "#FB7185",
        "rose_soft": "#881337",
        "badge_rose_fg": "#FDA4AF",
        "cyan": "#22D3EE",
        "cyan_soft": "#164E63",
        "badge_cyan_fg": "#67E8F9",
        "disabled_bg": "#1E293B",
        "disabled_text": "#64748B",
        "scrollbar": "#475569",
        "scrollbar_hover": "#64748B",
    },
}


def tokens(name="Claro"):
    """Devuelve el diccionario de tokens para el tema solicitado."""
    return TOKENS.get((name or "claro").casefold(), TOKENS["claro"])


def stylesheet(name="Claro"):
    """Genera la hoja QSS centralizada a partir de los tokens del tema."""
    t = tokens(name)
    f = TYPOGRAPHY
    r = RADII
    return f"""
    QWidget {{
        background: {t['bg']};
        color: {t['text']};
        font-family: {f['family']};
        font-size: {f['size_body']};
    }}
    QMainWindow, QDialog {{
        background: {t['bg']};
    }}
    QLabel, QCheckBox, QRadioButton, QWidget#FormRow {{
        background: transparent;
    }}
    QScrollArea, QScrollArea > QWidget > QWidget {{
        background: transparent;
        border: 0;
    }}

    /* Contenedores y tarjetas */
    QFrame#Card, QFrame#SectionCard, QFrame#FilterCard, QGroupBox {{
        background: {t['surface']};
        border: 1px solid {t['border']};
        border-radius: {r['md']}px;
    }}
    QFrame#KpiCard {{
        background: {t['surface']};
        border: 1px solid {t['border']};
        border-radius: {r['md']}px;
    }}
    QFrame#KpiCard[interactive="true"]:hover {{
        background: {t['surface_subtle']};
    }}
    QFrame#KpiCard[tone="accent"] {{
        border-top: 3px solid {t['accent']};
    }}
    QFrame#KpiCard[tone="success"] {{
        border-top: 3px solid {t['success']};
    }}
    QFrame#KpiCard[tone="warning"] {{
        border-top: 3px solid {t['warning']};
    }}
    QFrame#KpiCard[tone="danger"] {{
        border-top: 3px solid {t['danger']};
    }}
    QFrame#KpiCard[tone="indigo"] {{
        border-top: 3px solid {t['indigo']};
    }}
    QFrame#KpiCard[tone="teal"] {{
        border-top: 3px solid {t['teal']};
    }}
    QFrame#KpiCard[tone="violet"] {{
        border-top: 3px solid {t['violet']};
    }}
    QFrame#KpiCard[tone="orange"] {{
        border-top: 3px solid {t['orange']};
    }}
    QFrame#KpiCard[tone="rose"] {{
        border-top: 3px solid {t['rose']};
    }}
    QFrame#KpiCard[tone="cyan"] {{
        border-top: 3px solid {t['cyan']};
    }}
    QFrame#KpiCard[interactive="true"]:focus {{
        border-color: {t['accent']};
        background: {t['surface_subtle']};
    }}
    QFrame#KpiCard[tone="accent"] QLabel#Kpi {{
        color: {t['accent']};
    }}
    QFrame#KpiCard[tone="success"] QLabel#Kpi {{
        color: {t['success']};
    }}
    QFrame#KpiCard[tone="warning"] QLabel#Kpi {{
        color: {t['warning']};
    }}
    QFrame#KpiCard[tone="danger"] QLabel#Kpi {{
        color: {t['danger']};
    }}
    QFrame#KpiCard[tone="indigo"] QLabel#Kpi {{
        color: {t['indigo']};
    }}
    QFrame#KpiCard[tone="teal"] QLabel#Kpi {{
        color: {t['teal']};
    }}
    QFrame#KpiCard[tone="violet"] QLabel#Kpi {{
        color: {t['violet']};
    }}
    QFrame#KpiCard[tone="orange"] QLabel#Kpi {{
        color: {t['orange']};
    }}
    QFrame#KpiCard[tone="rose"] QLabel#Kpi {{
        color: {t['rose']};
    }}
    QFrame#KpiCard[tone="cyan"] QLabel#Kpi {{
        color: {t['cyan']};
    }}
    QFrame#DropZone {{
        background: {t['surface_alt']};
        border: 1px dashed {t['border_strong']};
        border-radius: {r['md']}px;
    }}
    QGroupBox {{
        margin-top: 12px;
        padding: 14px 12px 12px 12px;
        font-weight: 600;
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        left: 12px;
        padding: 0 6px;
        color: {t['text']};
    }}

    /* Shell de navegación y cabecera */
    QFrame#SidebarPanel {{
        background: {t['surface']};
        border-right: 1px solid {t['border']};
    }}
    QFrame#TopHeader {{
        background: {t['surface']};
        border-bottom: 1px solid {t['border']};
    }}
    QFrame#Divider {{
        background: {t['border']};
        max-height: 1px;
        min-height: 1px;
    }}
    QLabel#BrandTitle {{
        font-size: 14pt;
        font-weight: 700;
        color: {t['text']};
    }}
    QLabel#BrandSubtitle {{
        font-size: 8.5pt;
        color: {t['muted']};
    }}
    QListWidget#Sidebar {{
        background: {t['surface']};
        border: 0;
        border-radius: 0;
        padding: 8px 10px;
        outline: 0;
    }}
    QListWidget#Sidebar::item {{
        padding: 9px 12px;
        border-radius: {r['sm']}px;
        margin: 2px 0;
        color: {t['muted']};
        font-weight: 500;
    }}
    QListWidget#Sidebar::item:hover {{
        background: {t['surface_alt']};
        color: {t['text']};
    }}
    QListWidget#Sidebar::item:selected {{
        background: {t['accent_soft']};
        color: {t['badge_accent_fg']};
        font-weight: 600;
    }}

    /* Tipografía y etiquetas */
    QLabel#Title {{
        font-size: {f['size_title']};
        font-weight: 700;
        color: {t['text']};
    }}
    QLabel#SectionTitle {{
        font-size: {f['size_section']};
        font-weight: 600;
        color: {t['text']};
    }}
    QLabel#Subtitle {{
        color: {t['muted']};
        font-size: {f['size_subtitle']};
    }}
    QLabel#Kpi {{
        font-size: {f['size_kpi']};
        font-weight: 700;
        color: {t['text']};
    }}
    QLabel#KpiLabel {{
        color: {t['muted']};
        font-size: {f['size_small']};
        font-weight: 500;
    }}
    QLabel#Badge {{
        background: {t['surface_alt']};
        color: {t['muted']};
        border: 1px solid {t['border']};
        border-radius: 10px;
        padding: 3px 10px;
        font-size: {f['size_small']};
        font-weight: 600;
    }}
    QLabel#Badge[tone="accent"] {{
        background: {t['accent_soft']};
        color: {t['badge_accent_fg']};
        border-color: {t['accent_soft']};
    }}
    QLabel#Badge[tone="success"] {{
        background: {t['success_soft']};
        color: {t['badge_success_fg']};
        border-color: {t['success_soft']};
    }}
    QLabel#Badge[tone="warning"] {{
        background: {t['warning_soft']};
        color: {t['badge_warning_fg']};
        border-color: {t['warning_soft']};
    }}
    QLabel#Badge[tone="danger"] {{
        background: {t['danger_soft']};
        color: {t['badge_danger_fg']};
        border-color: {t['danger_soft']};
    }}

    /* Botones */
    QPushButton {{
        background: {t['surface']};
        color: {t['text']};
        border: 1px solid {t['border']};
        border-radius: {r['sm']}px;
        padding: 6px 13px;
        font-weight: 500;
    }}
    QPushButton:hover {{
        background: {t['surface_alt']};
        border-color: {t['border_strong']};
    }}
    QPushButton:pressed {{
        background: {t['border']};
    }}
    QPushButton:focus {{
        border: 2px solid {t['accent']};
        padding: 5px 12px;
    }}
    QPushButton:disabled {{
        background: {t['disabled_bg']};
        color: {t['disabled_text']};
        border-color: {t['border']};
    }}
    QPushButton#Primary {{
        background: {t['accent']};
        color: {t['accent_text']};
        border: 1px solid {t['accent']};
        font-weight: 600;
    }}
    QPushButton#Primary:hover {{
        background: {t['accent_hover']};
        border-color: {t['accent_hover']};
    }}
    QPushButton#Primary:pressed {{
        background: {t['accent_pressed']};
        border-color: {t['accent_pressed']};
    }}
    QPushButton#Primary:disabled {{
        background: {t['disabled_bg']};
        color: {t['disabled_text']};
        border-color: {t['border']};
    }}
    QPushButton#Secondary {{
        background: {t['surface_subtle']};
        color: {t['accent']};
        border: 1px solid {t['accent_soft']};
        font-weight: 600;
    }}
    QPushButton#Secondary:hover {{
        background: {t['accent_soft']};
        border-color: {t['accent']};
    }}
    QPushButton#Danger {{
        background: {t['danger_soft']};
        color: {t['danger']};
        border: 1px solid {t['danger_soft']};
        font-weight: 600;
    }}
    QPushButton#Danger:hover {{
        background: {t['danger']};
        color: {t['accent_text']};
        border-color: {t['danger']};
    }}
    QPushButton#Danger:disabled {{
        background: {t['disabled_bg']};
        color: {t['disabled_text']};
        border-color: {t['border']};
    }}

    /* Entradas de texto y selectores */
    QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QDateEdit, QSpinBox {{
        background: {t['surface']};
        color: {t['text']};
        border: 1px solid {t['border']};
        border-radius: {r['sm']}px;
        padding: 6px 8px;
        selection-background-color: {t['accent']};
        selection-color: {t['accent_text']};
    }}
    QLineEdit:hover, QPlainTextEdit:hover, QTextEdit:hover,
    QComboBox:hover, QDateEdit:hover, QSpinBox:hover {{
        border-color: {t['border_strong']};
    }}
    QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus,
    QComboBox:focus, QDateEdit:focus, QSpinBox:focus {{
        border: 2px solid {t['accent']};
        padding: 5px 7px;
    }}
    QLineEdit:disabled, QPlainTextEdit:disabled, QTextEdit:disabled,
    QComboBox:disabled, QDateEdit:disabled, QSpinBox:disabled {{
        background: {t['disabled_bg']};
        color: {t['disabled_text']};
    }}
    QLineEdit:read-only, QPlainTextEdit:read-only {{
        background: {t['surface_alt']};
    }}
    QPlainTextEdit#MonoPreview {{
        font-family: {f['mono']};
        font-size: 9.5pt;
    }}
    QComboBox {{
        combobox-popup: 0;
    }}
    QComboBox QAbstractItemView, QListView#ApplicantPopup {{
        background: {t['surface']};
        color: {t['text']};
        border: 1px solid {t['border']};
        selection-background-color: {t['accent_soft']};
        selection-color: {t['text']};
        outline: 0;
    }}
    QComboBox QAbstractItemView::item {{
        padding: 3px 6px;
    }}

    /* Listas, tablas y navegadores de texto */
    QListWidget, QTableWidget, QTreeWidget, QTextBrowser {{
        background: {t['surface']};
        color: {t['text']};
        border: 1px solid {t['border']};
        border-radius: {r['sm']}px;
        alternate-background-color: {t['surface_alt']};
        gridline-color: {t['border']};
        outline: 0;
    }}
    QListWidget::item, QTableWidget::item {{
        padding: 6px 8px;
    }}
    QListWidget::item:hover, QTableWidget::item:hover {{
        background: {t['surface_alt']};
    }}
    QListWidget::item:selected, QTableWidget::item:selected {{
        background: {t['accent_soft']};
        color: {t['text']};
    }}
    QHeaderView::section {{
        background: {t['surface_alt']};
        color: {t['muted']};
        border: 0;
        border-bottom: 1px solid {t['border']};
        border-right: 1px solid {t['border']};
        padding: 7px 8px;
        font-size: {f['size_small']};
        font-weight: 600;
    }}
    QHeaderView::section:last {{
        border-right: 0;
    }}

    /* Pestañas */
    QTabWidget::pane {{
        background: {t['surface']};
        border: 1px solid {t['border']};
        border-radius: {r['md']}px;
        top: -1px;
    }}
    QTabBar::tab {{
        padding: 8px 16px;
        background: transparent;
        color: {t['muted']};
        border-bottom: 2px solid transparent;
        font-weight: 500;
    }}
    QTabBar::tab:hover {{
        color: {t['text']};
    }}
    QTabBar::tab:selected {{
        color: {t['accent']};
        border-bottom: 2px solid {t['accent']};
        font-weight: 600;
    }}

    /* Barra de estado y progreso */
    QStatusBar {{
        background: {t['surface']};
        border-top: 1px solid {t['border']};
        color: {t['muted']};
        padding: 2px 8px;
    }}
    QStatusBar::item {{
        border: 0;
    }}
    QProgressBar {{
        background: {t['surface_alt']};
        border: 1px solid {t['border']};
        border-radius: 5px;
        text-align: center;
        min-height: 10px;
    }}
    QProgressBar::chunk {{
        background: {t['accent']};
        border-radius: 4px;
    }}

    /* Scrollbars compactos */
    QScrollBar:vertical {{
        background: transparent;
        width: 10px;
        margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: {t['scrollbar']};
        border-radius: 4px;
        min-height: 24px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {t['scrollbar_hover']};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
        height: 0;
        background: transparent;
    }}
    QScrollBar:horizontal {{
        background: transparent;
        height: 10px;
        margin: 2px;
    }}
    QScrollBar::handle:horizontal {{
        background: {t['scrollbar']};
        border-radius: 4px;
        min-width: 24px;
    }}
    QScrollBar::handle:horizontal:hover {{
        background: {t['scrollbar_hover']};
    }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
    QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
        width: 0;
        background: transparent;
    }}

    QToolTip {{
        background: {t['surface']};
        color: {t['text']};
        border: 1px solid {t['border_strong']};
        padding: 4px 8px;
        border-radius: 4px;
    }}
    QCheckBox, QRadioButton {{
        spacing: 6px;
    }}
    """
