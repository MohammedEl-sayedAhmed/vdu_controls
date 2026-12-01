# SPDX-FileCopyrightText: 2021-2026 Contributors to vdu_controls <https://github.com/digitaltrails/vdu_controls>
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

from typing import cast

import vdu_controls.app_logging as log
from vdu_controls import gui_misc
from vdu_controls.app_locale import tr
from vdu_controls.constants import TOOLTIP_DURATION_MSEC
from vdu_controls.ddcutil_abstract import (
    COMPLEX_NON_CONTINUOUS_TYPE,
    CONTINUOUS_TYPE,
    SIMPLE_NON_CONTINUOUS_TYPE,
    VcpValue,
)
from vdu_controls.misc import clamp, proper_name
from vdu_controls.preset import Preset
from vdu_controls.qt_imports import (
    QApplication,
    QComboBox,
    QHBoxLayout,
    QStandardItemModel,
    Qt,
    QVBoxLayout,
    QWidget,
    pyqtSignal,
)
from vdu_controls.scaling import dpx
from vdu_controls.svg import PANEL_CONNECTED_ICON_SVG, VDU_CONNECTED_ICON_SVG
from vdu_controls.vdu_controller import VcpSetterOrigin, VduController
from vdu_controls.vdu_controls_config import VcpCapability
from vdu_controls.ui_style import (
    SLIDER_NEUTRAL,
    VCP_ROW_LABEL,
    VCP_SLIDER_KIND,
    CalibratedSlider,
    Hairline,
    NamePlate,
    RowLabel,
    ValueSpinBox,
    sentence_case,
)
from vdu_controls.vdu_exceptions import VduException
from vdu_controls.widgets import (
    MBox,
    MIcon,
    alter_margins,
)


class VduControlPanel(QWidget):
    """Widget that contains all the controls for a single VDU (monitor/display)."""

    def __init__(self, controller: VduController) -> None:
        super().__init__()
        self.controller: VduController = controller
        layout = QVBoxLayout()
        layout.setSpacing(dpx(6))
        alter_margins(layout, left=dpx(10), top=dpx(6), right=dpx(10), bottom=dpx(2))
        vdu_number = int(controller.vdu_number)
        if vdu_number < 1:
            icon_source, detail = PANEL_CONNECTED_ICON_SVG, tr("Panel {}").format(-vdu_number)
        else:
            icon_source, detail = VDU_CONNECTED_ICON_SVG, tr("Monitor {}").format(vdu_number)
        if controller.serial_number.strip():
            detail = f"{detail}  ·  {controller.serial_number.strip()}"
        self.title_button = NamePlate(icon_source, controller.get_vdu_display_name(), detail,
                                      clicked=controller.edit_config)
        layout.addWidget(self.title_button, alignment=Qt.AlignmentFlag.AlignTop)  # other params fix Qt5 theme changes
        layout.addSpacing(dpx(4))

        self.vcp_controls: list[VduControlBase] = []

        for capability in controller.enabled_capabilities:
            control = None
            if capability.vcp_type == CONTINUOUS_TYPE:
                try:
                    control = VduControlSlider(controller, capability)
                except ValueError as valueError:
                    MBox(MIcon.Critical, msg=str(valueError)).exec()
            elif capability.vcp_type in (SIMPLE_NON_CONTINUOUS_TYPE, COMPLEX_NON_CONTINUOUS_TYPE):
                try:
                    control = VduControlComboBox(controller, capability)
                except ValueError as valueError:
                    MBox(MIcon.Critical, msg=valueError.args[0],
                         info=tr('If you want to extend the set of permitted values, see the man page concerning '
                                 'VDU/VDU-model config files.').format(capability.vcp_code, capability.name)).exec()
            else:
                raise TypeError(f'No GUI support for VCP type {capability.vcp_type} for vcp_code {capability.vcp_code}')
            if control is not None:
                layout.addWidget(control)
                self.vcp_controls.append(control)

        layout.addSpacing(dpx(6))
        layout.addWidget(Hairline())

        if len(self.vcp_controls) != 0:
            self.setLayout(layout)

        self.update_stats()
        try:
            self.refresh_from_vdu()
        except VduException as e:
            self.controller.vdu_exception_handler(e)

    def column_width_hints(self) -> tuple[int, int]:
        """Widest label and widest value in this panel, so all rows across the window can share columns."""
        hints = [control.column_width_hints() for control in self.vcp_controls]
        return max((h[0] for h in hints), default=0), max((h[1] for h in hints), default=0)

    def set_column_widths(self, label_width: int, value_width: int) -> None:
        for control in self.vcp_controls:
            control.set_column_widths(label_width, value_width)

    def get_control(self, vcp_code: int) -> VduControlBase | None:
        return next((c for c in self.vcp_controls if c.vcp_capability.vcp_code == vcp_code), None)

    def set_value(self, vcp_code: int, value: int, origin: VcpSetterOrigin) -> bool:
        """
        Sets the physical value and updates the UI view.
        Used by background tasks to alter physical VDU.
        Not used by UI controls, UI controls use the asynchronous ui_change_vdu_attribute() that handles debounce.
        Sets the value immediately.
        Returns True if a control exists.
        """
        assert VcpSetterOrigin.NORMAL_EVENT in origin or VcpSetterOrigin.TRANSIENT_EVENT in origin
        if control := self.get_control(vcp_code):
            if self.controller.set_vcp_value(vcp_code, value, origin):  # Apply to physical VDU
                control.set_value(value)  # Update UI control
            else:
                # The set failed, error handling will have already done something about it
                # and updated the control with the correct current value.
                control.refresh_ui_view()
        return control is not None  # Control was found?

    def refresh_from_vdu(self) -> None:
        """Tell the control widgets to get fresh VDU data (maybe called from a task thread, so no GUI operations here)."""
        if values := self.controller.get_vcp_values([control.vcp_capability.vcp_code for control in self.vcp_controls]):
            for control, value in zip(self.vcp_controls, values):
                control.update_from_vdu(value)

    def number_of_controls(self) -> int:
        """Return the number of VDU controls.  Might be zero if initialization discovered no controllable attributes."""
        return len(self.vcp_controls)

    def is_preset_active(self, preset: Preset) -> bool:
        vdu_section = self.controller.vdu_stable_id
        if vdu_section == proper_name(preset.name):
            return False  # ignore VDU initialization-presets
        count = 0
        preset_ini = preset.preset_ini
        for control in self.vcp_controls:
            if control.vcp_capability.property_name() in preset_ini[vdu_section]:
                # Prior to version vdu_controls 1.21 we stored lower, but ddcutil expects upper
                if control.get_current_text_value() != preset_ini[vdu_section][control.vcp_capability.property_name()].upper():
                    return False  # immediately fail if even one value differs
                count += 1
        return count > 0  # true unless no values were tested.

    def update_stats(self):
        name, sid = self.controller.get_vdu_preferred_name(), self.controller.vdu_stable_id
        title_txt = sid if id == name else f"{name}\n({sid})"
        writes_txt = tr("Set-VCP writes: {}").format(self.controller.get_write_count())
        if (disp_number := int(self.controller.vdu_number)) >= 0:
            disp_number_txt = tr("Monitor {}").format(disp_number)
        else:
            disp_number_txt = tr("Panel {}").format(-disp_number)
        click_txt = tr("(Click for Settings)")
        self.title_button.setToolTip(f"{title_txt}\n{writes_txt}\n{disp_number_txt}\n{click_txt}")


class VduControlBase(QWidget):
    """Base GUI control for a DDC attribute."""

    _refresh_ui_view_in_gui_thread_qtsignal = pyqtSignal()

    def __init__(self, controller: VduController, vcp_capability: VcpCapability) -> None:
        """Construct the control and initialize its values from the VDU."""
        super().__init__()
        self.controller = controller
        self.vcp_capability = vcp_capability
        self.current_value: int | None = None
        # Using Qt signals to ensure GUI activity occurs in the GUI thread (this thread).
        self._refresh_ui_view_in_gui_thread_qtsignal.connect(self._refresh_ui_view_task)
        self.refresh_ui_only = False
        self.debug = False  # Local debug switch because this is very noisy and only needed rarely.
        self.label = RowLabel(sentence_case(tr(VCP_ROW_LABEL.get(vcp_capability.vcp_code, vcp_capability.name))))

    def column_width_hints(self) -> tuple[int, int]:
        return self.label.natural_width(), 0

    def set_column_widths(self, label_width: int, value_width: int) -> None:
        self.label.setFixedWidth(label_width)

    def update_from_vdu(self, vcp_value: VcpValue):  # Used for updating from the results of get_attributes()
        if self.vcp_capability.vcp_type == SIMPLE_NON_CONTINUOUS_TYPE:  # Overrides metadata value-type, enforce simple
            self.current_value = 0x00ff & vcp_value.current  # Mask off high byte
        else:
            self.current_value = vcp_value.current
        self.refresh_ui_view()

    def set_value(self, new_value: int) -> None:
        self.current_value = new_value
        self.refresh_ui_view()

    def ui_set_physical_vdu(self, new_value: int) -> None:
        # Used by UI controls to change values. Asynchronous due to queueing to handle debounce
        log.info("ui_set_physical_vdu") if self.debug else None
        if self.refresh_ui_only:  # Called from a GUI control when it was already responding to a vdu attribute change.
            log.info(f"Skip change {self.refresh_ui_only=}") if self.debug else None
            return  # Avoid repeating a setvcp by skipping the physical change
        self.controller.set_vcp_value_asynchronously(self.vcp_capability.vcp_code, new_value, VcpSetterOrigin.NORMAL_UI)

    def get_current_text_value(self) -> str | None:  # Return text in correct base: continuous->base10 non-continuous->base16
        assert False, "subclass failed to implement get_current_text_value"

    def refresh_ui_view_implementation(self):  # Subclasses to implement
        assert False, "subclass failed to implement refresh_ui_view_implementation"

    def refresh_ui_view(self) -> None:
        if not gui_misc.is_running_in_gui_thread():
            self._refresh_ui_view_in_gui_thread_qtsignal.emit()
        else:
            self._refresh_ui_view_task()

    def _refresh_ui_view_task(self):
        try:
            self.refresh_ui_only = True  # Stop slider/widget changes from re-propagating changes to the VDU
            self.refresh_ui_view_implementation()
            QApplication.sendPostedEvents(self, 0)  # Flush any change events before resetting the flag
            QApplication.processEvents()  # Force the flushed events to be processed now
        finally:
            self.refresh_ui_only = False


class VduControlSlider(VduControlBase):
    """GUI control for a DDC continuously variable attribute. A compound widget with icon, slider, and text-field."""

    def __init__(self, controller: VduController, vcp_capability: VcpCapability) -> None:
        """Construct the slider control and initialize its values from the VDU."""
        super().__init__(controller, vcp_capability)
        layout = QHBoxLayout()
        self.setLayout(layout)
        layout.setContentsMargins(dpx(6), dpx(2), dpx(2), dpx(2))
        layout.setSpacing(dpx(12))
        self.setToolTip(tr(vcp_capability.name))
        self.setToolTipDuration(TOOLTIP_DURATION_MSEC)
        layout.addWidget(self.label)

        # The track shows what the value means: brightness ramps up in amber, color temperature runs warm to cool.
        self.slider = slider = CalibratedSlider(VCP_SLIDER_KIND.get(vcp_capability.vcp_code, SLIDER_NEUTRAL),
                                                tick_marks=controller.use_tick_marks)
        slider.setMinimumWidth(dpx(160))
        self.range_restriction = vcp_capability.values
        if self.range_restriction and len(self.range_restriction) >= 2:  # Would > 2 be an error - don't worry about it
            slider.setRange(int(self.range_restriction[1]), int(self.range_restriction[2]))
        slider.setSingleStep(1)
        slider.setPageStep(10)
        slider.setTracking(False)  # Don't rewrite the ddc value too often - not sure of the implications
        layout.addWidget(slider, stretch=1)

        self.spinbox = ValueSpinBox()
        self.spinbox.setToolTip(tr("Type a value, or use the arrow keys or the mouse wheel"))
        if self.range_restriction and len(self.range_restriction) >= 2:  # >2 would be an error, but not serious
            int_min, int_max = int(self.range_restriction[1]), int(self.range_restriction[2])
            self.spinbox.set_range_and_unit(int_min, int_max)
            self.slider.setRange(int_min, int_max)

        self.slider.setTracking(True)
        self.slider.valueChanged.connect(self.spinbox.setValue)
        self.spinbox.valueChanged.connect(self.slider.setValue)

        self.spinbox.setValue(slider.value())
        layout.addWidget(self.spinbox)

        def _slider_changed(value: int) -> None:
            self.current_value = value
            self.ui_set_physical_vdu(value)

        slider.valueChanged.connect(_slider_changed)

    def column_width_hints(self) -> tuple[int, int]:
        return self.label.natural_width(), self.spinbox.natural_width()

    def set_column_widths(self, label_width: int, value_width: int) -> None:
        super().set_column_widths(label_width, value_width)
        self.spinbox.setFixedWidth(value_width)

    def update_from_vdu(self, vcp_value: VcpValue):
        if not self.range_restriction:
            int_max = int(vcp_value.max)
            self.spinbox.set_range_and_unit(0, int_max)
            self.slider.setRange(0, int_max)
        super().update_from_vdu(vcp_value)

    def get_current_text_value(self) -> str | None:
        return str(self.current_value) if self.current_value is not None else None

    def refresh_ui_view_implementation(self) -> None:
        if self.current_value is not None:  # Copy the internally cached current value onto the GUI view.
            self.slider.setValue(clamp(int(self.current_value), self.slider.minimum(), self.slider.maximum()))


class VduControlComboBox(VduControlBase):
    """GUI control for a DDC non-continuously variable attribute, one that has a list of choices."""

    def __init__(self, controller: VduController, vcp_capability: VcpCapability) -> None:
        super().__init__(controller, vcp_capability)
        layout = QHBoxLayout()
        self.setLayout(layout)
        layout.setContentsMargins(dpx(6), dpx(2), dpx(2), dpx(2))
        layout.setSpacing(dpx(12))
        self.label.setText(sentence_case(self.translate_label(vcp_capability.name)))
        layout.addWidget(self.label)
        self.combo_box = combo_box = QComboBox()
        layout.addWidget(combo_box, stretch=1)
        self.setToolTip(tr(vcp_capability.name))
        self.setToolTipDuration(TOOLTIP_DURATION_MSEC)

        self.keys = []
        assert self.vcp_capability.values is not None   # if a combo box is applicable, values will be present
        for value, desc in self.vcp_capability.values:
            self.keys.append(value)
            combo_box.addItem(self.translate_label(desc), value)

        def _index_changed(_: int) -> None:
            self.current_value = int(self.combo_box.currentData(), 16)
            if self.validate_value() >= 0:
                self.ui_set_physical_vdu(self.current_value)

        combo_box.currentIndexChanged.connect(_index_changed)

    def translate_label(self, source: str) -> str:
        canonical = source.lower()
        maybe = tr(canonical)
        result = maybe if maybe != canonical else source
        return ' '.join(w[:1].upper() + w[1:] for w in result.split())  # Default to capitalized version of each word

    def get_current_text_value(self) -> str | None:
        return f"{self.current_value:02X}" if self.current_value is not None else None

    def refresh_ui_view_implementation(self) -> None:
        """Copy the internally cached current value onto the GUI view."""
        value_index = self.validate_value()
        if value_index >= 0:
            self.combo_box.setCurrentIndex(value_index)

    def validate_value(self) -> int:
        value = self.get_current_text_value()
        if value is None:
            return -1
        if value not in self.keys:
            unknown_name = 'UNKNOWN-' + value
            error_message = '\n' + tr("Display {vnum} {vdesc} feature {code:02X} '({cdesc})' has an undefined value '{value}'.").format(
                vdesc=self.controller.get_vdu_preferred_name(), vnum=self.controller.vdu_number,
                code=self.vcp_capability.vcp_code, cdesc=self.vcp_capability.name,
                value=value)
            valid_values_message = "_" * 80 + "\n\n"
            if self.keys:
                valid_values_message += tr("The metadata for {vdu_name} defines the valid values to be {valid}.").format(
                    vdu_name=self.controller.get_vdu_preferred_name(), valid=self.keys)
            else:
                valid_values_message += tr("The metadata for {vdu_name} does not define any allowed values.").format(
                    vdu_name=self.controller.get_vdu_preferred_name())
            valid_values_message += '\n' + tr("Added {temp} to silence the error for now.\n").format(temp=unknown_name)

            valid_values_message += "\n" + tr(
                "If you want to extend the set of permitted values, you can edit "
                "the metadata for {vdu_name} in the settings panel.\n").format(
                vdu_name=self.controller.get_vdu_preferred_name(), temp=unknown_name
            )
            MBox(MIcon.Critical, msg=error_message, info=valid_values_message).exec()
            self.keys.append(value)  # Why is this being done?  Probably to shutup repeat errors.
            self.combo_box.addItem(unknown_name, value)
            item_added = cast(QStandardItemModel, self.combo_box.model()).item(self.combo_box.count() - 1)
            assert item_added is not None   # will be there, we just added it
            item_added.setEnabled(False)
            return -1
        return self.keys.index(value)
