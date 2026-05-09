"""Spectrum + waterfall display widgets (pyqtgraph)."""
from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PyQt5 import QtCore, QtGui, QtWidgets


def _format_freq_hz(hz: float) -> str:
    if hz >= 1e9:
        return f"{hz / 1e9:.4f} GHz"
    if hz >= 1e6:
        return f"{hz / 1e6:.4f} MHz"
    if hz >= 1e3:
        return f"{hz / 1e3:.3f} kHz"
    return f"{hz:.0f} Hz"


class SpectrumWidget(QtWidgets.QWidget):
    """Top-half: live spectrum line.  Bottom-half: scrolling waterfall."""

    def __init__(self, parent=None):
        super().__init__(parent)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        pg.setConfigOptions(antialias=False, useOpenGL=False)
        self._gl = pg.GraphicsLayoutWidget()
        layout.addWidget(self._gl)

        # Spectrum plot
        self._spec_plot = self._gl.addPlot(row=0, col=0)
        self._spec_plot.setLabel("bottom", "Frequência", units="Hz")
        self._spec_plot.setLabel("left", "Potência", units="dB")
        self._spec_plot.showGrid(x=True, y=True, alpha=0.3)
        self._spec_plot.setYRange(-130, 0)
        self._spec_curve = self._spec_plot.plot(pen=pg.mkPen("#39FF14", width=1))
        self._peak_curve = self._spec_plot.plot(pen=pg.mkPen("#FFA500",
                                                               width=1,
                                                               style=QtCore.Qt.DashLine))
        self._peak_data: np.ndarray | None = None
        self._show_peak = True

        # Tuned band (blue region — shows currently demodulated channel)
        self._tuned_region = pg.LinearRegionItem(
            values=[0, 0],
            brush=pg.mkBrush(30, 120, 255, 45),
            pen=pg.mkPen(60, 160, 255, 180, width=1),
            movable=False,
        )
        self._tuned_region.setVisible(False)
        self._spec_plot.addItem(self._tuned_region)

        self._tuned_line = pg.InfiniteLine(
            angle=90, movable=False,
            pen=pg.mkPen(100, 180, 255, 220, width=2),
        )
        self._tuned_line.setVisible(False)
        self._spec_plot.addItem(self._tuned_line)

        self._tuned_label = pg.TextItem(color=(100, 180, 255), anchor=(0.5, 1.0))
        self._tuned_label.setVisible(False)
        self._spec_plot.addItem(self._tuned_label)

        # Marker
        self._marker = pg.InfiniteLine(angle=90, movable=True,
                                        pen=pg.mkPen("#FFFF00", width=1))
        self._marker.sigPositionChanged.connect(self._on_marker_moved)
        self._spec_plot.addItem(self._marker)
        self._marker_label = pg.TextItem(color="#FFFF00", anchor=(0, 1))
        self._spec_plot.addItem(self._marker_label)

        # Waterfall
        self._water_plot = self._gl.addPlot(row=1, col=0)
        self._water_plot.setLabel("bottom", "Frequência", units="Hz")
        self._water_plot.setLabel("left", "Tempo")
        self._water_plot.setXLink(self._spec_plot)
        self._water_img = pg.ImageItem(axisOrder="row-major")
        self._water_plot.addItem(self._water_img)

        cmap = pg.colormap.get("viridis")
        self._water_img.setLookupTable(cmap.getLookupTable(0.0, 1.0, 256))

        self._water_history = 256
        self._water_buf: np.ndarray | None = None
        self._latest_freqs: np.ndarray | None = None
        self._latest_spec: np.ndarray | None = None
        self._water_min = -120.0
        self._water_max = -20.0

    # ---------------------------------------------------------- update
    def update_spectrum(self, freqs: np.ndarray, power_db: np.ndarray) -> None:
        if freqs is None or power_db is None:
            return

        self._latest_freqs = freqs
        self._latest_spec = power_db
        self._spec_curve.setData(freqs, power_db)

        # peak hold
        if self._show_peak:
            if (self._peak_data is None
                    or self._peak_data.shape != power_db.shape):
                self._peak_data = power_db.copy()
            else:
                np.maximum(self._peak_data, power_db, out=self._peak_data)
            self._peak_curve.setData(freqs, self._peak_data)

        # waterfall
        n = power_db.size
        if (self._water_buf is None
                or self._water_buf.shape[1] != n):
            self._water_buf = np.full((self._water_history, n),
                                       self._water_min, dtype=np.float32)

        # scroll
        self._water_buf[:-1] = self._water_buf[1:]
        self._water_buf[-1] = power_db
        self._water_img.setImage(self._water_buf,
                                  levels=(self._water_min, self._water_max),
                                  autoLevels=False)
        # Set image extents in data coordinates so it lines up with the spectrum
        x0, x1 = freqs[0], freqs[-1]
        self._water_img.setRect(QtCore.QRectF(x0, 0, x1 - x0,
                                               self._water_history))
        self._update_marker_label()

    def reset_peak(self) -> None:
        self._peak_data = None

    def set_peak_visible(self, on: bool) -> None:
        self._show_peak = on
        self._peak_curve.setVisible(on)
        if not on:
            self._peak_data = None

    def set_y_range(self, ymin: float, ymax: float) -> None:
        self._spec_plot.setYRange(ymin, ymax)

    def set_x_range(self, xmin: float, xmax: float) -> None:
        self._spec_plot.setXRange(xmin, xmax, padding=0.02)

    def set_waterfall_levels(self, vmin: float, vmax: float) -> None:
        self._water_min, self._water_max = float(vmin), float(vmax)

    # ---------------------------------------------------------- marker
    def _on_marker_moved(self) -> None:
        self._update_marker_label()

    def _update_marker_label(self) -> None:
        if self._latest_freqs is None or self._latest_spec is None:
            return
        x = self._marker.value()
        idx = int(np.clip(np.searchsorted(self._latest_freqs, x), 0,
                          len(self._latest_freqs) - 1))
        f = self._latest_freqs[idx]
        p = self._latest_spec[idx]
        self._marker_label.setText(f"{_format_freq_hz(f)}\n{p:.1f} dB")
        self._marker_label.setPos(f, p)

    def set_marker_freq(self, hz: float) -> None:
        self._marker.setValue(hz)

    # ---------------------------------------------------------- tuned band
    def set_tuned_band(self, center_hz: float, bw_hz: float) -> None:
        """Show a blue band indicating the currently tuned channel."""
        lo = center_hz - bw_hz / 2
        hi = center_hz + bw_hz / 2
        self._tuned_region.setRegion([lo, hi])
        self._tuned_region.setVisible(True)
        self._tuned_line.setValue(center_hz)
        self._tuned_line.setVisible(True)
        self._tuned_label.setText(_format_freq_hz(center_hz))
        self._tuned_label.setPos(center_hz, self._spec_plot.viewRange()[1][1])
        self._tuned_label.setVisible(True)

    def hide_tuned_band(self) -> None:
        self._tuned_region.setVisible(False)
        self._tuned_line.setVisible(False)
        self._tuned_label.setVisible(False)
