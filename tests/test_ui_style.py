# SPDX-FileCopyrightText: 2021-2026 Contributors to vdu_controls <https://github.com/digitaltrails/vdu_controls>
# SPDX-License-Identifier: GPL-3.0-or-later
# Headless tests for the control panel styles (ui_style.py) and the ambient light row's zone buttons.
# Run:  QT_QPA_PLATFORM=offscreen PYTHONPATH=$(pwd)/src python3 -m pytest tests/test_ui_style.py
from __future__ import annotations

import os
import sys
from pathlib import Path
from types import SimpleNamespace

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from vdu_controls import ui_style
from vdu_controls.qt_imports import (
    QApplication,
    QColor,
    QPalette,
    Qt,
    QVBoxLayout,
    QWidget,
)
from vdu_controls.svg import VDU_CONNECTED_ICON_SVG

LTR_RAMP = "x1:0, y1:0, x2:1, y2:0"
RTL_RAMP = "x1:1, y1:0, x2:0, y2:0"


def _palette(dark: bool) -> QPalette:
    window, text = (QColor('#202020'), QColor('#eeeeee')) if dark else (QColor('#f4f4f4'), QColor('#101010'))
    palette = QPalette()
    for role, color in ((QPalette.ColorRole.Window, window), (QPalette.ColorRole.Base, window),
                        (QPalette.ColorRole.WindowText, text), (QPalette.ColorRole.Text, text)):
        palette.setColor(role, color)
    return palette


@pytest.fixture(scope="session")
def app():
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    yield app


@pytest.fixture
def dark_app(app):
    original = app.palette()
    app.setPalette(_palette(True))
    app.processEvents()
    yield app
    app.setPalette(original)
    app.processEvents()


def test_reapply_theme_restyles_every_follower(dark_app) -> None:
    """Qt sends no PaletteChange to a widget with its own style sheet, so a theme switch relies on reapply_theme()."""
    host = QWidget()
    layout = QVBoxLayout(host)
    followers = [ui_style.RowLabel("Brightness"), ui_style.RowLink("Ambient light"), ui_style.Hairline(),
                 ui_style.CalibratedSlider(ui_style.SLIDER_BRIGHTNESS), ui_style.ValueSpinBox(unit="%"),
                 ui_style.ZoneButton(VDU_CONNECTED_ICON_SVG),
                 ui_style.NamePlate(VDU_CONNECTED_ICON_SVG, "Philips 27M2N5500Q", "Monitor 1")]
    for widget in followers:
        layout.addWidget(widget)
    host.show()
    dark_app.processEvents()
    assert ui_style.is_dark()
    dark_sheets = [widget.styleSheet() for widget in followers]

    dark_app.setPalette(_palette(False))
    dark_app.processEvents()
    ui_style.reapply_theme()

    assert not ui_style.is_dark()
    for widget, dark_sheet in zip(followers, dark_sheets):
        name = type(widget).__name__
        assert widget.styleSheet() == widget._style_sheet(), f"{name} does not have the light style"
        assert widget.styleSheet() != dark_sheet, f"{name} kept its dark style"
    host.close()


def test_track_gradients_run_from_the_minimum(app) -> None:
    for kind in (ui_style.SLIDER_BRIGHTNESS, ui_style.SLIDER_TEMPERATURE, ui_style.SLIDER_AMBIENT):
        assert LTR_RAMP in ui_style.slider_qss(kind) and RTL_RAMP not in ui_style.slider_qss(kind)
        assert RTL_RAMP in ui_style.slider_qss(kind, rtl=True) and LTR_RAMP not in ui_style.slider_qss(kind, rtl=True)


def test_right_to_left_slider_puts_the_warm_end_at_its_minimum(app) -> None:
    slider = ui_style.CalibratedSlider(ui_style.SLIDER_TEMPERATURE)
    slider.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    slider.setRange(0, 255)
    slider.setValue(0)  # In a right-to-left layout the minimum, and the handle, are on the right
    slider.resize(300, 28)
    slider.show()
    app.processEvents()
    assert RTL_RAMP in slider.styleSheet()
    image = slider.grab().toImage()
    y = image.height() // 2
    near_minimum, near_maximum = image.pixelColor(260, y), image.pixelColor(40, y)
    assert near_minimum.red() > near_minimum.blue(), "the warm end is not next to the minimum"
    assert near_maximum.blue() > near_maximum.red(), "the cool end is not next to the maximum"
    slider.close()


def test_row_link_opens_on_a_left_click_only(app) -> None:
    qtest = pytest.importorskip("PyQt6.QtTest").QTest
    link = ui_style.RowLink("Ambient light")
    link.show()
    app.processEvents()
    clicks: list[int] = []
    link.clicked.connect(lambda: clicks.append(1))
    qtest.mouseClick(link, Qt.MouseButton.RightButton)
    assert clicks == []
    qtest.mouseClick(link, Qt.MouseButton.LeftButton)
    assert clicks == [1]
    link.close()


def test_a_zone_button_click_keeps_one_zone_checked(app) -> None:
    from vdu_controls.lux_ambient_slider import LuxAmbientSlider

    controller = SimpleNamespace(lux_meter=None, lux_auto_brightness_worker=None,
                                 main_controller=SimpleNamespace(main_config=SimpleNamespace(get_location=lambda: None)))
    ambient = LuxAmbientSlider(controller)

    def checked() -> list[str]:
        return [name for name, button in ambient.zone_buttons.items() if button.isChecked()]

    current = ambient.current_zone.name
    assert checked() == [current]
    ambient.zone_buttons[current].click()  # Clicking the highlighted zone used to turn its highlight off
    assert checked() == [current]
    other = next(name for name in ambient.zone_buttons if name != current)
    ambient.zone_buttons[other].click()
    assert ambient.current_zone.name == other
    assert checked() == [other]
