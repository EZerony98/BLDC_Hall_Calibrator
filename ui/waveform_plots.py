"""共用时间轴的三相反电势与霍尔视图。"""

import numpy as np
import pyqtgraph as pg

from models.calibration import WaveformFrame
from ui.theme import PLOT_BACKGROUND, SIGNAL_COLORS


class WaveformPlots:
    DIGITAL_BASELINES = (3.6, 1.8, 0.0)

    def __init__(self, bemf_layout, hall_layout, analog_hall: bool) -> None:
        self._analog_hall = analog_hall
        self.bemf = self._make_plot("电压", "V")
        self.hall = self._make_plot("电压", "V") if analog_hall else self._make_plot("通道")
        bemf_layout.addWidget(self.bemf)
        hall_layout.addWidget(self.hall)
        self.bemf.getAxis("bottom").setStyle(showValues=False)
        self.hall.setLabel("bottom", "时间", units="ms", **{"color": "#a2b4c9"})
        self.hall.setXLink(self.bemf)

        self.bemf.addLegend(offset=(-10, 5), colCount=3, labelTextColor="#c4d3e4")
        if analog_hall:
            self.hall.addLegend(offset=(-10, 5), colCount=3, labelTextColor="#c4d3e4")
        else:
            axis = self.hall.getAxis("left")
            axis.setTicks([[
                (position + 0.4, phase)
                for position, phase in zip(self.DIGITAL_BASELINES, "ABC")
            ]])
        self.bemf_curves = self._make_curves(self.bemf, "UVW", True, None)
        self.hall_curves = self._make_curves(
            self.hall, "ABC", analog_hall, None if analog_hall else "right"
        )
        self._first_frame = True
        self.reset()

    @staticmethod
    def _make_plot(label: str, unit=None):
        plot = pg.PlotWidget(background=PLOT_BACKGROUND)
        plot.showGrid(x=True, y=True, alpha=0.22)
        plot.setLabel("left", label, units=unit, **{"color": "#a2b4c9"})
        for axis_name in ("left", "bottom"):
            axis = plot.getAxis(axis_name)
            axis.setPen("#486178")
            axis.setTextPen("#a2b4c9")
        plot.getAxis("left").setWidth(64)
        plot.getAxis("bottom").enableAutoSIPrefix(False)
        return plot

    @staticmethod
    def _make_curves(plot, phases: str, legend: bool, step_mode):
        return [
            plot.plot(
                pen=pg.mkPen(color, width=1.5),
                name=phase if legend else None,
                stepMode=step_mode,
                connect="finite",
                antialias=True,
            )
            for phase, color in zip(phases, SIGNAL_COLORS)
        ]

    def reset(self) -> None:
        for curve in self.bemf_curves + self.hall_curves:
            curve.clear()
        self._first_frame = True
        self.bemf.setXRange(0, 350, padding=0)
        self.bemf.setYRange(-1, 1, padding=0)
        if self._analog_hall:
            self.hall.setYRange(-0.2, 5.5, padding=0)
        else:
            self.hall.setYRange(-0.25, 4.65, padding=0)
            self.hall.setMouseEnabled(y=False)

    def show_frame(self, frame: WaveformFrame) -> None:
        t_ms = np.arange(len(frame.u_a), dtype=float) * (1000.0 / frame.sample_rate_hz)
        for curve, data in zip(self.bemf_curves, (frame.u_a, frame.u_b, frame.u_c)):
            curve.setData(t_ms, data)
        if self._analog_hall and frame.hall_voltage_v is not None:
            for curve, data in zip(self.hall_curves, frame.hall_voltage_v):
                curve.setData(t_ms, data)
        else:
            for curve, data, baseline in zip(
                self.hall_curves, (frame.h_a, frame.h_b, frame.h_c), self.DIGITAL_BASELINES
            ):
                curve.setData(t_ms, baseline + 0.8 * data)

        if self._first_frame:
            self.bemf.setXRange(0, len(t_ms) * 1000.0 / frame.sample_rate_hz, padding=0)
            self.bemf.setLimits(minYRange=0.05)
            self.bemf.enableAutoRange(axis="y")
            if self._analog_hall:
                self.hall.setLimits(minYRange=0.2)
                self.hall.enableAutoRange(axis="y")
            self._first_frame = False
