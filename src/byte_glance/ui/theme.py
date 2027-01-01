"""Shared dark palettes for the overlay, dialogs, and charts."""

from dataclasses import dataclass

from PySide6.QtGui import QColor, QPalette


@dataclass(frozen=True, slots=True)
class Theme:
    name: str
    background: str
    surface: str
    control: str
    hover: str
    border: str
    text: str
    muted: str
    accent: str
    selection: str
    grid: str
    metric: str
    series: tuple[tuple[str, str], tuple[str, str], tuple[str, str]]

    def palette(self) -> QPalette:
        palette = QPalette()
        role = QPalette.ColorRole
        for key, color in (
            (role.Window, self.background),
            (role.WindowText, self.text),
            (role.Base, self.surface),
            (role.AlternateBase, self.control),
            (role.Text, self.text),
            (role.Button, self.control),
            (role.ButtonText, self.text),
            (role.Highlight, self.selection),
            (role.HighlightedText, self.text),
            (role.ToolTipBase, self.surface),
            (role.ToolTipText, self.text),
            (role.Link, self.accent),
            (role.Accent, self.accent),
        ):
            palette.setColor(key, QColor(color))
        for key in (role.WindowText, role.Text, role.ButtonText):
            palette.setColor(QPalette.ColorGroup.Disabled, key, QColor(self.muted))
        return palette


DARK = Theme(
    name="Midnight",
    background="#101826",
    surface="#182437",
    control="#223149",
    hover="#2d4059",
    border="#516782",
    text="#f2f6fc",
    muted="#bac9dc",
    accent="#83c8ff",
    selection="#304e70",
    grid="#3b5068",
    metric="#86e9d3",
    series=(("#80caff", "#ffc878"), ("#7ce8b3", "#d4b1ff"), ("#9dafff", "#ffa9c5")),
)
GRAPHITE = Theme(
    name="Graphite",
    background="#171a1f",
    surface="#20252c",
    control="#2a313b",
    hover="#374350",
    border="#657484",
    text="#f5f7fa",
    muted="#bec8d1",
    accent="#8ed7f7",
    selection="#334e60",
    grid="#455463",
    metric="#b7ecff",
    series=(("#94dcf8", "#ffcb89"), ("#a4e2bd", "#d8bcff"), ("#aebdff", "#ffaabc")),
)
DUSK = Theme(
    name="Dusk",
    background="#211a2a",
    surface="#2a2135",
    control="#382d46",
    hover="#483959",
    border="#796789",
    text="#fbf5ff",
    muted="#d6c9e0",
    accent="#d8b5ff",
    selection="#543d6c",
    grid="#4f3f60",
    metric="#e1c4ff",
    series=(("#b8d7ff", "#ffd196"), ("#90e6cc", "#ddb8ff"), ("#babaff", "#ffaec8")),
)
THEMES = {"dark": DARK, "graphite": GRAPHITE, "dusk": DUSK}


def blend(first: QColor, second: QColor, amount: float) -> QColor:
    return QColor.fromRgbF(
        first.redF() + (second.redF() - first.redF()) * amount,
        first.greenF() + (second.greenF() - first.greenF()) * amount,
        first.blueF() + (second.blueF() - first.blueF()) * amount,
    )


def _luminance(color: QColor) -> float:
    def linear(value: float) -> float:
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4

    return sum(
        weight * linear(value)
        for weight, value in zip((0.2126, 0.7152, 0.0722), color.getRgbF()[:3])
    )


def contrast_ratio(first: QColor, second: QColor) -> float:
    darker, lighter = sorted((_luminance(first), _luminance(second)))
    return (lighter + 0.05) / (darker + 0.05)


def readable_color(color: QColor, background: QColor, fallback: QColor) -> str:
    if contrast_ratio(color, background) >= 4.5:
        return color.name()
    # Move only as far toward the theme foreground as readability requires.
    low, high = 0.0, 1.0
    for _ in range(10):
        middle = (low + high) / 2
        candidate = blend(color, fallback, middle)
        # Check the same rounded RGB value that Qt will receive in the style.
        if contrast_ratio(QColor(candidate.name()), background) >= 4.5:
            high = middle
        else:
            low = middle
    return blend(color, fallback, high).name()


def dialog_style(theme: Theme) -> str:
    return f"""
        QDialog {{ background: {theme.background}; color: {theme.text}; }}
        QScrollArea#timelineScroll, QWidget#timelinePage, QWidget#timelineViewport {{
            background: {theme.background};
        }}
        QScrollBar:vertical {{
            background: {theme.background};
            width: 12px;
            margin: 0;
        }}
        QScrollBar::handle:vertical {{
            background: {theme.border};
            border: 2px solid {theme.background};
            border-radius: 5px;
            min-height: 22px;
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
        QLabel {{ color: {theme.text}; }}
        QLabel#historyTitle {{ font-size: 25px; font-weight: 700; }}
        QLabel#muted {{ color: {theme.muted}; }}
        QLabel#cardTitle {{ font-size: 14px; font-weight: 650; }}
        QFrame#historyCard {{
            background: {theme.surface};
            border: 1px solid {theme.grid};
            border-radius: 12px;
        }}
        QPushButton, QComboBox, QSpinBox {{
            background: {theme.control};
            color: {theme.text};
            border: 1px solid {theme.border};
            border-radius: 7px;
            padding: 5px 10px;
        }}
        QComboBox {{ padding-right: 22px; }}
        QComboBox::drop-down {{ width: 20px; }}
        QComboBox QAbstractItemView {{
            background: {theme.surface};
            color: {theme.text};
            selection-background-color: {theme.selection};
            selection-color: {theme.text};
        }}
        QPushButton:disabled {{ color: {theme.muted}; }}
        QPushButton:hover:enabled, QComboBox:hover:enabled {{ background: {theme.hover}; }}
        QPushButton:focus, QComboBox:focus, QSpinBox:focus {{
            border-color: {theme.accent};
        }}
        QTabWidget::pane {{ border: 0; }}
        QTabBar::tab {{
            background: {theme.surface};
            color: {theme.muted};
            padding: 8px 14px;
            border-bottom: 2px solid transparent;
        }}
        QTabBar::tab:selected {{
            color: {theme.text};
            border-bottom-color: {theme.accent};
        }}
        QTableView {{
            color: {theme.text};
            background: {theme.surface};
            alternate-background-color: {theme.control};
            border: 1px solid {theme.border};
            selection-background-color: {theme.selection};
            selection-color: {theme.text};
        }}
        QHeaderView::section {{
            background: {theme.control};
            color: {theme.text};
            padding: 6px;
            border: none;
        }}
        {menu_style(theme)}
    """


def menu_style(theme: Theme) -> str:
    return f"""
        QMenu {{
            background: {theme.surface};
            color: {theme.text};
            border: 1px solid {theme.border};
            padding: 4px;
        }}
        QMenu::item:selected {{ background: {theme.selection}; color: {theme.text}; }}
        QMenu::item:disabled {{ color: {theme.muted}; }}
    """
