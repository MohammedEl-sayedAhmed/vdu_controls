# SPDX-FileCopyrightText: 2021-2026 Contributors to vdu_controls <https://github.com/digitaltrails/vdu_controls>
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import math
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING

from vdu_controls import app_logging as log
from vdu_controls.app_locale import tr
from vdu_controls.constants import DF_PLACES, TOOLTIP_DURATION_MSEC
from vdu_controls.lux_meters import LuxMeterSemiAutoDevice
from vdu_controls.qt_imports import (
    QGridLayout,
    QHBoxLayout,
    QSize,
    Qt,
    QWidget,
    pyqtSignal,
)
from vdu_controls.scaling import desktop_font_height, dpx
from vdu_controls.svg import (
    LUX_DARK_SVG,
    LUX_DAYLIGHT_SVG,
    LUX_OVERCAST_SVG,
    LUX_SUBDUED_SVG,
    LUX_SUNLIGHT_SVG,
    LUX_TWILIGHT_SVG,
)
from vdu_controls.ui_style import (
    SLIDER_AMBIENT,
    CalibratedSlider,
    RowLink,
    ValueSpinBox,
    ZoneButton,
)
from vdu_controls.widgets import (
    LocaleFormatterMixin,
    StdButton,
    ThemedSvgWidget,
)

if TYPE_CHECKING:
    from vdu_controls.lux_auto import LuxAutoController

@dataclass
class LuxZone:
    name: str
    icon_svg: bytes
    min_lux: int
    max_lux: int
    icon_svg_lux: int
    column_span: int


class LuxAmbientSlider(QWidget, LocaleFormatterMixin):
    new_lux_value_qtsignal = pyqtSignal(int)
    status_icon_changed_qtsignal = pyqtSignal()
    status_icon_pressed_qtsignal = pyqtSignal()
    title_button_pressed_qtsignal = pyqtSignal()

    def __init__(self, controller: LuxAutoController) -> None:
        super().__init__()
        self.controller = controller
        self.in_flux = False
        self.zones = [  # Using col span as a hacky way to line up icons above the slider
            LuxZone(tr("Sunlight"), LUX_SUNLIGHT_SVG, 20_000, 100_000, 45_000, column_span=2),
            LuxZone(tr("Daylight"), LUX_DAYLIGHT_SVG, 5_000, 20_000, 6_000, column_span=2),
            LuxZone(tr("Overcast"), LUX_OVERCAST_SVG, 400, 5_000, 900, column_span=3),
            LuxZone(tr("Twilight"), LUX_TWILIGHT_SVG, 100, 400, 130, column_span=2),
            LuxZone(tr("Subdued"), LUX_SUBDUED_SVG, 15, 100, 20, column_span=3),
            LuxZone(tr("Dark"), LUX_DARK_SVG, 0, 15, 2, column_span=4), ]
        self.current_value = 10_000
        self.status_icon = ThemedSvgWidget(self.zones[0].icon_svg, desktop_font_height(scaled=2.0), desktop_font_height(scaled=2.0),
                                           self)
        self.current_name: str | None = None
        self.current_zone: LuxZone | None = None

        self.status_icon.hide()  # The current zone now shows as the highlighted zone button above the slider.

        # One row on the same grid as the monitor controls: label | zone buttons over a day-night slider | lux value
        top_layout = QHBoxLayout()
        self.setLayout(top_layout)
        top_layout.setContentsMargins(dpx(16), dpx(6), dpx(12), dpx(6))
        top_layout.setSpacing(dpx(12))

        self.label = RowLink(tr("Ambient light"))
        self.label.clicked.connect(self.title_button_pressed_qtsignal)
        top_layout.addWidget(self.label, alignment=Qt.AlignmentFlag.AlignBottom)

        slider_panel = QWidget()
        slider_panel_layout = QGridLayout()
        slider_panel.setLayout(slider_panel_layout)
        slider_panel_layout.setContentsMargins(0, 0, 0, 0)
        slider_panel_layout.setHorizontalSpacing(0)
        slider_panel_layout.setVerticalSpacing(dpx(2))
        zone_columns = sum(zone.column_span for zone in self.zones)
        for column in range(zone_columns):
            slider_panel_layout.setColumnStretch(column, 1)  # Columns track the log scale, so each zone sits over its range

        self.slider = CalibratedSlider(SLIDER_AMBIENT)
        self.slider.setToolTip(tr("Ambient light level, from night (1 lux) to direct sun (100,000 lux)"))
        self.slider.setToolTipDuration(TOOLTIP_DURATION_MSEC)
        self.slider.setMinimumWidth(dpx(160))
        self.slider.setRange(0, int(math.log10(100000) * 1000))
        self.slider.setSingleStep(1)
        self.slider.setPageStep(100)
        self.slider.setTracking(False)  # Don't rewrite the ddc value too often - not sure of the implications
        slider_panel_layout.addWidget(self.slider, 1, 0, 1, zone_columns)
        top_layout.addWidget(slider_panel, stretch=1)

        self.lux_input_field = ValueSpinBox(unit=tr("lx"), widest_value=100000)
        self.lux_input_field.setGroupSeparatorShown(True)
        self.lux_input_field.setToolTip(tr("Ambient light level in lux"))
        self.lux_input_field.setToolTipDuration(TOOLTIP_DURATION_MSEC)
        self.lux_input_field.setKeyboardTracking(False)
        self.lux_input_field.setRange(1, 100000)
        self.lux_input_field.setValue(self.current_value)
        top_layout.addWidget(self.lux_input_field, alignment=Qt.AlignmentFlag.AlignBottom)

        def _lux_slider_change(new_value: int) -> None:
            actual_value = round(10 ** (new_value / 1000))
            self._set_current_value(actual_value, self.slider)

        self.slider.valueChanged.connect(_lux_slider_change)

        def _lux_slider_moved(new_value: int) -> None:
            if (self.controller.lux_meter is not None and
                    not self.controller.lux_meter.has_semi_auto_capability
                    and self.controller.lux_auto_brightness_worker is not None):
                self.controller.lux_auto_brightness_worker.stop()
            new_lux_value = round(10 ** (new_value / 1000))
            self._set_current_value(new_lux_value, self.slider)

        self.slider.sliderMoved.connect(_lux_slider_moved)

        def _lux_input_field_changed() -> None:
            self._set_current_value(self.lux_input_field.value(), self.lux_input_field)

        self.lux_input_field.valueChanged.connect(_lux_input_field_changed)

        def _input_field_editing_finished():
            self._set_current_value(self.lux_input_field.value(), self.lux_input_field)

        self.lux_input_field.editingFinished.connect(_input_field_editing_finished)

        col = 0
        log10_icon_size = QSize(desktop_font_height(scaled=0.9), desktop_font_height(scaled=0.9))
        self.label_map: dict[StdButton, bytes] = {}
        self.zone_buttons: dict[str, StdButton] = {}
        for zone in reversed(self.zones):
            zone_button = ZoneButton(zone.icon_svg, icon_size=log10_icon_size,
                                     clicked=partial(self._zone_clicked, zone.icon_svg_lux), flat=True,
                                     tip=tr("{} (about {} lux)").format(zone.name, self.format_number(zone.icon_svg_lux, 0)))
            slider_panel_layout.addWidget(zone_button, 0, col, 1, zone.column_span,
                                          alignment=Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignHCenter)  # type: ignore
            self.label_map[zone_button] = zone.icon_svg
            self.zone_buttons[zone.name] = zone_button
            col += zone.column_span
        value = 1000   # TODO - at least explain this
        if controller.lux_meter is not None:
            metered_value = controller.lux_meter.get_value()
            if metered_value is not None:
                value = round(metered_value)
        self._set_current_value(value, self)  # don't trigger side-effects.

    def _zone_clicked(self, lux: int) -> None:
        """Set the zone's typical level. A click toggles the button, so check the current zone's button again."""
        self.lux_input_field.setValue(lux)
        current = self.current_zone.name if self.current_zone else None
        for name, button in self.zone_buttons.items():
            button.setChecked(name == current)

    def set_current_value(self, value: int) -> None:
        # log.debug(f"LuxAmbientSlider: set_current_value {value=} {self.in_flux=}") if log.debug_enabled else None

        if not self.in_flux and value != self.current_value:
            try:
                self.blockSignals(True)  # External source, doesn't want to be signaled about its own change.
                self._set_current_value(value, None)
            finally:
                self.blockSignals(False)

    def _set_current_value(self, value: int, source: QWidget | None) -> None:
        # log.debug(f"LuxAmbientSlider: _set_current_value {value=} {self.in_flux=} {source=}") if log.debug_enabled else None
        icon_changed = False
        # If not already handled or not in the process of being handled
        if value != self.current_value and not self.in_flux:
            try:
                self.in_flux = True  # Stop any cascade
                for zone in self.zones:
                    if zone.min_lux < value <= zone.max_lux:
                        if self.current_zone != zone:
                            self.current_zone = zone
                            self.status_icon.load_from_icon_source(zone.icon_svg)
                            self.status_icon.setToolTip(zone.name)
                            for name, button in getattr(self, 'zone_buttons', {}).items():
                                button.setChecked(name == zone.name)
                            icon_changed = True
                self.current_value = max(1, value)  # restrict to non-negative and something valid for log10
                if source != self.slider:
                    self.slider.setValue(round(math.log10(self.current_value) * 1000))
                if source != self.lux_input_field:
                    self.lux_input_field.setValue(self.current_value)
                # We can use values from non-semi-auto meters to calibrate the semi-auto-meter.
                semi_auto_source = self.controller.lux_meter is not None and self.controller.lux_meter.has_semi_auto_capability
                if source == self.slider or source == self.lux_input_field or not semi_auto_source:
                    if location := self.controller.main_controller.main_config.get_location():
                        LuxMeterSemiAutoDevice.set_location(location)  # in case it's changed
                        LuxMeterSemiAutoDevice.update_df_from_lux_value(self.current_value, semi_auto_source)
                if icon_changed:
                    self.status_icon_changed_qtsignal.emit()
                daylight_factor = 1.0 if LuxMeterSemiAutoDevice.daylight_factor is None else LuxMeterSemiAutoDevice.daylight_factor
                self.update_label_df(daylight_factor)
                if source is not None:  # Change comes form internal widget - need to signal the rest of the app
                    log.debug("LuxAmbientSlider: signal new value")
                    self.new_lux_value_qtsignal.emit(self.current_value)
            finally:
                self.in_flux = False

    def column_width_hints(self) -> tuple[int, int]:
        return self.label.natural_width(), self.lux_input_field.natural_width()

    def set_column_widths(self, label_width: int, value_width: int) -> None:
        self.label.setFixedWidth(label_width)
        self.lux_input_field.setFixedWidth(value_width)

    def update_label_df(self, daylight_factor: float):
        zone = f"{self.current_zone.name}. " if self.current_zone else ''
        self.label.setToolTip(tr("{}Ambient light level for adjusting all monitors, daylight factor {}.\n"
                                 "Click to open the light meter.").format(zone, self.format_number(daylight_factor, DF_PLACES)))
        # self.label.update_text(sub_text=tr("lux &nbsp;&nbsp; (DF={} Eo={} lux)").format(
        #     self.format_number(daylight_factor, DF_PLACES), self.format_number(LuxMeterSemiAutoDevice.get_solor_lux())))
