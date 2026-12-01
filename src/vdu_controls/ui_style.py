# SPDX-FileCopyrightText: 2021-2026 Contributors to vdu_controls <https://github.com/digitaltrails/vdu_controls>
# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared look for the control panel: one accent, calibrated slider tracks, tabular value fields.

Colors derive from the active palette, so light and dark themes both work. Widgets that
use these styles re-apply them when the palette changes (a desktop theme switch).
"""
from __future__ import annotations

from vdu_controls.icon_utils import create_icon_from_svg_bytes
from vdu_controls.qt_imports import (
    QApplication,
    QColor,
    QEvent,
    QFont,
    QFontMetrics,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPainter,
    QPalette,
    QPen,
    QPushButton,
    QSlider,
    QSpinBox,
    Qt,
    QVBoxLayout,
    QWidget,
    pyqtSignal,
)
from vdu_controls.widgets import (
    ClickableSlider,
    LineEditAll,
    ThemedSvgButton,
    ThemedSvgWidget,
)

ACCENT_ON_DARK = '#f2a73b'   # Warm daylight amber
ACCENT_ON_LIGHT = '#a85f00'  # Same hue, dark enough for 4.5:1 on a light window

SLIDER_BRIGHTNESS = 'brightness'
SLIDER_TEMPERATURE = 'temperature'
SLIDER_AMBIENT = 'ambient'
SLIDER_NEUTRAL = 'neutral'

VCP_SLIDER_KIND = {0x10: SLIDER_BRIGHTNESS, 0x0C: SLIDER_TEMPERATURE}
VCP_ROW_LABEL = {0x0C: 'color temperature'}  # Shorter than the DDC name 'color temperature request'


def _palette() -> QPalette:
    return QApplication.palette()


def is_dark() -> bool:
    palette = _palette()
    return palette.color(QPalette.ColorRole.WindowText).lightness() > palette.color(QPalette.ColorRole.Window).lightness()


def accent() -> QColor:
    return QColor(ACCENT_ON_DARK if is_dark() else ACCENT_ON_LIGHT)


def text_color(alpha: float = 1.0) -> QColor:
    color = QColor(_palette().color(QPalette.ColorRole.WindowText))
    color.setAlphaF(alpha)
    return color


def rgba(color: QColor, alpha: float | None = None) -> str:
    a = color.alphaF() if alpha is None else alpha
    return f"rgba({color.red()},{color.green()},{color.blue()},{a:.3f})"


def secondary_text() -> str:
    return rgba(text_color(), 0.72)


def muted_text() -> str:
    return rgba(text_color(), 0.52)


def scaled_font(scale: float = 1.0, weight: QFont.Weight = QFont.Weight.Normal, tabular: bool = False) -> QFont:
    font = QFont(QApplication.font())
    if font.pointSizeF() > 0:
        font.setPointSizeF(font.pointSizeF() * scale)
    else:
        font.setPixelSize(round(font.pixelSize() * scale))
    font.setWeight(weight)
    if tabular and hasattr(QFont, 'Tag') and hasattr(font, 'setFeature'):  # Qt 6.7+: tabular figures
        try:
            font.setFeature(QFont.Tag('tnum'), 1)
        except (TypeError, ValueError):
            pass
    return font


def value_font() -> QFont:
    return scaled_font(1.22, QFont.Weight.Medium, tabular=True)


def _track_fill(kind: str, rtl: bool = False) -> tuple[str, str]:
    """Return (sub-page, add-page) backgrounds for a horizontal slider of this kind.

    The gradients run from the minimum to the maximum, so they run right to left in a right-to-left layout.
    """
    empty = rgba(text_color(), 0.14)
    ramp = "x1:1, y1:0, x2:0, y2:0" if rtl else "x1:0, y1:0, x2:1, y2:0"
    if kind == SLIDER_BRIGHTNESS:
        amber = accent()
        return (f"qlineargradient({ramp}, stop:0 {rgba(amber, 0.30)}, stop:1 {rgba(amber, 1.0)})", empty)
    if kind == SLIDER_TEMPERATURE:  # Low request values are warm, high values are cool
        scale = f"qlineargradient({ramp}, stop:0 #ff9d4d, stop:0.5 #fff1dc, stop:1 #9cc4ff)"
        return scale, scale
    if kind == SLIDER_AMBIENT:  # 1 lux (night) to 100,000 lux (direct sun)
        scale = f"qlineargradient({ramp}, stop:0 #2f3a5a, stop:0.45 #8a7f98, stop:1 #ffd27a)"
        return scale, scale
    return rgba(text_color(), 0.62), empty


def slider_qss(kind: str, rtl: bool = False) -> str:
    sub_page, add_page = _track_fill(kind, rtl)
    ring = rgba(accent(), 1.0)
    edge = 'rgba(0,0,0,0.45)' if is_dark() else 'rgba(0,0,0,0.30)'
    return (
        "QSlider::groove:horizontal { height: 6px; border-radius: 3px; background: transparent; }"
        f"QSlider::sub-page:horizontal {{ height: 6px; border-radius: 3px; background: {sub_page}; }}"
        f"QSlider::add-page:horizontal {{ height: 6px; border-radius: 3px; background: {add_page}; }}"
        "QSlider::handle:horizontal { width: 16px; height: 16px; margin: -5px 0; border-radius: 8px;"
        f" background: #ffffff; border: 1px solid {edge}; }}"
        f"QSlider::handle:horizontal:hover {{ border: 2px solid {ring}; }}"
        f"QSlider::handle:horizontal:focus {{ border: 2px solid {ring}; }}"
        "QSlider::handle:horizontal:disabled { background: #9a9a9a; }"
        "QSlider::sub-page:horizontal:disabled, QSlider::add-page:horizontal:disabled"
        f" {{ background: {rgba(text_color(), 0.10)}; }}"
    )


def value_qss() -> str:
    """An always-visible but quiet input field, so it reads as something you can type into."""
    return (
        f"QSpinBox {{ border: 1px solid {rgba(text_color(), 0.14)}; border-radius: 6px; padding: 1px 6px;"
        f" background: {rgba(text_color(), 0.05)}; selection-background-color: {rgba(accent(), 1.0)};"
        f" selection-color: {'#1a1a1a' if is_dark() else '#ffffff'}; }}"
        f"QSpinBox:hover {{ border-color: {rgba(text_color(), 0.28)}; background: {rgba(text_color(), 0.08)}; }}"
        f"QSpinBox:focus {{ border: 1px solid {rgba(accent(), 1.0)}; background: {rgba(text_color(), 0.03)}; }}"
    )


def hairline_qss() -> str:
    return f"QFrame {{ border: none; background: {rgba(text_color(), 0.10)}; max-height: 1px; min-height: 1px; }}"


class _ThemeFollower:
    """A widget whose style sheet is computed from the palette.

    Qt sends no PaletteChange to a widget that has its own style sheet, so a theme switch alone does not
    reach it: the main window calls reapply_theme() from its own PaletteChange handler.
    """

    def _style_sheet(self) -> str:
        raise NotImplementedError

    def apply_theme(self) -> None:
        widget: QWidget = self  # type: ignore[assignment]
        qss = self._style_sheet()
        if widget.styleSheet() != qss:  # Guard against PaletteChange -> setStyleSheet -> PaletteChange loops
            widget.setStyleSheet(qss)

    def changeEvent(self, event: QEvent | None) -> None:  # Qt override
        super().changeEvent(event)  # type: ignore[misc]
        if event is not None and event.type() in (QEvent.Type.PaletteChange, QEvent.Type.LayoutDirectionChange):
            self.apply_theme()


def reapply_theme() -> None:
    """Re-apply the computed style of every theme-following widget, after the desktop theme changed."""
    for widget in QApplication.allWidgets():
        if isinstance(widget, _ThemeFollower):
            widget.apply_theme()


def sentence_case(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


class RowLabel(_ThemeFollower, QLabel):
    """The left column of a control row, in the secondary text color."""

    def __init__(self, text: str = '') -> None:
        super().__init__(text)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.apply_theme()

    def natural_width(self) -> int:
        return QFontMetrics(self.font()).horizontalAdvance(self.text()) + 4

    def _style_sheet(self) -> str:
        return f"QLabel {{ color: {secondary_text()}; }}"


class RowLink(RowLabel):
    """A row label that also opens something (for example the light meter)."""
    clicked = pyqtSignal()

    def __init__(self, text: str = '') -> None:
        super().__init__(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, event) -> None:  # Qt override
        super().mouseReleaseEvent(event)
        if event is not None and event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()

    def _style_sheet(self) -> str:
        return (f"QLabel {{ color: {secondary_text()}; }}"
                f"QLabel:hover {{ color: {rgba(text_color(), 1.0)}; text-decoration: underline; }}")


def zone_button_qss() -> str:
    return (
        "QPushButton { border: none; border-radius: 6px; padding: 2px; background: transparent; }"
        f"QPushButton:hover {{ background: {rgba(text_color(), 0.08)}; }}"
        f"QPushButton:checked {{ background: {rgba(accent(), 0.22)}; }}"
    )


class ZoneButton(_ThemeFollower, ThemedSvgButton):
    """A light-level button over its range of the ambient track. The current level is checked (highlighted)."""

    def __init__(self, icon_source: bytes, **kwargs) -> None:
        super().__init__(icon_source, **kwargs)
        self.setCheckable(True)
        self.setAutoDefault(False)
        self.apply_theme()

    def _style_sheet(self) -> str:
        return zone_button_qss()

    def apply_theme(self) -> None:
        super().apply_theme()
        if hasattr(self, 'icon_source'):  # The icon follows the theme too, and gets no PaletteChange either
            self.setIcon(create_icon_from_svg_bytes(self.icon_source))


class Hairline(_ThemeFollower, QFrame):
    def __init__(self) -> None:
        super().__init__()
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setFixedHeight(1)
        self.apply_theme()

    def _style_sheet(self) -> str:
        return hairline_qss()


class NamePlate(_ThemeFollower, QPushButton):
    """A monitor's heading: maker and model, with the number and serial underneath. Click opens its settings."""

    def __init__(self, icon_source: bytes, name: str, detail: str, clicked=None) -> None:
        super().__init__()
        self.setFlat(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(10)
        icon_size = round(QFontMetrics(QApplication.font()).height() * 1.5)
        self.svg_icon = ThemedSvgWidget(icon_source, icon_size, icon_size, parent=self)
        layout.addWidget(self.svg_icon, alignment=Qt.AlignmentFlag.AlignVCenter)
        text_box = QVBoxLayout()
        text_box.setSpacing(0)
        self.name_label = QLabel(name)
        self.name_label.setFont(scaled_font(1.12, QFont.Weight.DemiBold))
        self.detail_label = QLabel(detail)
        self.detail_label.setFont(scaled_font(0.86))
        for label in (self.name_label, self.detail_label):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            text_box.addWidget(label)
        layout.addLayout(text_box, stretch=1)
        if clicked is not None:
            self.clicked.connect(clicked)
        self.apply_theme()
        self.setMinimumHeight(layout.sizeHint().height())

    def update_text(self, main_text: str | None = None, sub_text: str | None = None) -> None:
        if main_text is not None:
            self.name_label.setText(main_text)
        if sub_text is not None:
            self.detail_label.setText(sub_text)

    def _style_sheet(self) -> str:
        return (
            "QPushButton { border: none; border-radius: 8px; background: transparent; text-align: left; }"
            f"QPushButton:hover {{ background: {rgba(text_color(), 0.06)}; }}"
            f"QPushButton:focus {{ border: 1px solid {rgba(accent(), 1.0)}; }}"
            f"QLabel {{ background: transparent; }}"
            f"QLabel#detail {{ color: {muted_text()}; }}"
        )

    def apply_theme(self) -> None:
        if hasattr(self, 'detail_label'):  # A palette change can arrive while the constructor runs
            self.detail_label.setObjectName('detail')
            super().apply_theme()
            self.svg_icon.load_from_icon_source(self.svg_icon.icon_source)  # Inside a styled button, it misses PaletteChange


class CalibratedSlider(_ThemeFollower, ClickableSlider):
    """A horizontal slider whose track shows what the value means (light, color temperature, daylight).

    With tick_marks, quiet ticks mark each tenth of the range under the track. Qt draws no ticks on a
    styled groove, so paintEvent draws them.
    """

    HANDLE_WIDTH = 16  # The handle's width in slider_qss()
    TICK_DIVISIONS = 10

    def __init__(self, kind: str = SLIDER_NEUTRAL, tick_marks: bool = False) -> None:
        super().__init__()
        self.kind = kind
        self.tick_marks = tick_marks
        self.setOrientation(Qt.Orientation.Horizontal)
        self.setTickPosition(QSlider.TickPosition.NoTicks)
        self.setMinimumHeight(28 if tick_marks else 22)  # Room for the ticks under the 16 px handle
        self.apply_theme()

    def _style_sheet(self) -> str:
        return slider_qss(self.kind, self.isRightToLeft())

    def paintEvent(self, event) -> None:  # Qt override
        super().paintEvent(event)
        if not self.tick_marks:
            return
        painter = QPainter(self)
        painter.setPen(QPen(text_color(0.35 if self.isEnabled() else 0.15), 1))
        top = self.height() // 2 + self.HANDLE_WIDTH // 2 + 2  # Just under the handle
        span = self.width() - self.HANDLE_WIDTH  # The handle's center runs from half its width to width minus half
        for i in range(self.TICK_DIVISIONS + 1):
            x = round(self.HANDLE_WIDTH / 2 + span * i / self.TICK_DIVISIONS)
            painter.drawLine(x, top, x, top + 3)
        painter.end()


class ValueSpinBox(_ThemeFollower, QSpinBox):
    """The value of a row as a typeable field: large tabular figures, no arrows.

    Click (or Tab) selects the whole value so typing replaces it. A typed value is applied on Enter or when
    the field loses focus, never per keystroke, so typing 70 does not send 7 to the monitor first.
    Escape and the arrow keys and mouse wheel work as in any spin box.
    """

    def __init__(self, unit: str = '', widest_value: int = 100) -> None:
        super().__init__()
        self.setLineEdit(LineEditAll())
        self.setKeyboardTracking(False)
        self.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.setFont(value_font())
        if unit:
            self.setSuffix(f" {unit}")  # Thin space before the unit
        self.widest_value = widest_value
        self.apply_theme()
        self.setFixedWidth(self.natural_width())

    def set_range_and_unit(self, minimum: int, maximum: int) -> None:
        """Show a percent sign when the control's range is a plain 0-100 scale."""
        self.setRange(minimum, maximum)
        self.setSuffix(" %" if (minimum, maximum) == (0, 100) else '')
        self.widest_value = maximum

    def natural_width(self) -> int:
        text = f"{self.prefix()}{self.locale().toString(self.widest_value)}{self.suffix()}"
        return QFontMetrics(self.font()).horizontalAdvance(text) + 18

    def _style_sheet(self) -> str:
        return value_qss()
