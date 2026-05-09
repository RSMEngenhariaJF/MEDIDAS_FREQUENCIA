"""Main window — wires the device, DSP and GUI together."""
from __future__ import annotations

import logging
from pathlib import Path

from PyQt5 import QtCore, QtWidgets

from rx888.constants import GPIO, RFMode, ADC_DEFAULT_RATE
from rx888.fm_demod import AUDIO_RATE
import usb.core
from rx888.device import RX888Device, RX888Error
from rx888.dsp import SpectrumConfig, SpectrumProcessor
from rx888.fm_demod import FMDemodulator
from rx888.tuner import R820T2Controller

from .controls import ControlPanel
from .spectrum import SpectrumWidget

log = logging.getLogger(__name__)

DEFAULT_FW = Path(__file__).resolve().parent.parent / "firmware" / "SDDC_FX3.img"


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, firmware_path: Path | None = None):
        super().__init__()
        self.setWindowTitle("RX-888 Spectrum Analyzer")
        self.resize(1400, 900)

        self.firmware_path = firmware_path or DEFAULT_FW

        # ----------------------- model layer
        self.device = RX888Device()
        self.tuner = R820T2Controller(self.device)
        self.dsp = SpectrumProcessor(SpectrumConfig(
            fft_size=8192,
            window="hann",
            averages=4,
            is_iq=False,
            sample_rate=ADC_DEFAULT_RATE,
            center_freq=0.0,
        ))
        self.fm = FMDemodulator(sample_rate=ADC_DEFAULT_RATE, if_freq=4.57e6)

        # ----------------------- view layer
        self.spectrum = SpectrumWidget()
        self.controls = ControlPanel()

        central = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        central.addWidget(self.spectrum)
        central.addWidget(self.controls)
        central.setStretchFactor(0, 4)
        central.setStretchFactor(1, 1)
        central.setSizes([1000, 320])
        self.setCentralWidget(central)

        self._connect_controls()

        # ----------------------- redraw timer (decouples USB callback rate
        # from GUI repaint rate)
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(50)  # 20 FPS
        self._timer.timeout.connect(self._refresh_plot)
        self._timer.start()

        self.statusBar().showMessage("Pronto.")

    # ---------------------------------------------------------- wiring
    def _connect_controls(self) -> None:
        c = self.controls
        c.connectRequested.connect(self._on_connect)
        c.disconnectRequested.connect(self._on_disconnect)
        c.startRequested.connect(self._on_start)
        c.stopRequested.connect(self._on_stop)

        c.modeChanged.connect(self._on_mode)
        c.centerFreqChanged.connect(self._on_center)
        c.sampleRateChanged.connect(self._on_sample_rate)
        c.bandwidthChanged.connect(self._on_bandwidth)
        c.fftSizeChanged.connect(lambda n: self.dsp.update_config(fft_size=n))
        c.windowChanged.connect(lambda w: self.dsp.update_config(window=w))
        c.averagesChanged.connect(lambda a: self.dsp.update_config(averages=a))

        c.hfAttChanged.connect(self._safe(lambda v: self.device.set_hf_attenuator_db(v)))
        c.vhfAttChanged.connect(self._safe(lambda v: self.device.set_vhf_attenuator_db(v)))
        c.tunerGainChanged.connect(self._safe(lambda v: self.tuner.set_gain_index(v)))
        c.pgaChanged.connect(self._safe(lambda on: self.device.set_gpio(GPIO.PGA_EN, on)))
        c.ditherChanged.connect(self._safe(lambda on: self.device.set_gpio(GPIO.DITH, on)))
        c.randoChanged.connect(self._safe(lambda on: self.device.set_gpio(GPIO.RANDO, on)))
        c.biasHFChanged.connect(self._safe(lambda on: self.device.set_gpio(GPIO.BIAS_HF, on)))
        c.biasVHFChanged.connect(self._safe(lambda on: self.device.set_gpio(GPIO.BIAS_VHF, on)))

        c.yRangeChanged.connect(self.spectrum.set_y_range)
        c.peakHoldToggled.connect(self.spectrum.set_peak_visible)
        c.resetPeakRequested.connect(self.spectrum.reset_peak)
        c.btn_debug.clicked.connect(self._on_debug)

        c.fmAudioToggled.connect(self._on_fm_toggle)
        c.fmVolumeChanged.connect(self.fm.set_volume)
        c.fmDeemphChanged.connect(
            lambda tc: self.fm.update_config(deemph_tc=tc))
        c.fmDeviationChanged.connect(
            lambda hz: self.fm.update_config(fm_deviation=hz))
        c.fmAudioBWChanged.connect(
            lambda hz: self.fm.update_config(audio_bw=hz))
        c.fmSquelchChanged.connect(self.fm.set_squelch_db)

    def _safe(self, fn):
        """Wrap a slot so device errors land in the status bar instead of
        bubbling up into the Qt event loop."""
        def wrapper(*args, **kwargs):
            try:
                fn(*args, **kwargs)
            except RX888Error as e:
                self.statusBar().showMessage(str(e), 5000)
            except Exception as e:
                log.exception("Erro em controle: %s", e)
                self.statusBar().showMessage(f"Erro: {e}", 5000)
        return wrapper

    @staticmethod
    def _vhf_x_range(center_hz: float, sample_rate: float,
                     if_freq: float = 4.570e6) -> tuple[float, float]:
        """Spectrum x-axis limits for VHF mode, accounting for IF aliasing."""
        nyq = sample_rate / 2.0
        f = if_freq % sample_rate
        eff_if = sample_rate - f if f > nyq else f
        return center_hz - eff_if, center_hz - eff_if + nyq

    # ---------------------------------------------------------- slots
    def _on_connect(self) -> None:
        try:
            fw = self.firmware_path if Path(self.firmware_path).exists() else None
            self.device.open(firmware_path=fw)
            self._apply_initial_config()
            self.controls.set_connected(True)
            self.controls.set_status("Conectado", "#39FF14")
            self.statusBar().showMessage("RX-888 conectado.")
        except Exception as e:
            self.device.close()
            QtWidgets.QMessageBox.critical(self, "Erro de conexão", str(e))
            self.controls.set_status("Erro", "#FF5555")

    def _on_disconnect(self) -> None:
        self.device.close()
        self.controls.set_connected(False)
        self.controls.set_streaming(False)
        self.controls.set_status("Desconectado", "#888")

    def _on_start(self) -> None:
        try:
            self.device.start_stream(self._on_iq_data)
            self.controls.set_streaming(True)
            self.statusBar().showMessage("Streaming...")
        except RX888Error as e:
            QtWidgets.QMessageBox.critical(self, "Erro", str(e))

    def _on_stop(self) -> None:
        self.device.stop_stream()
        self.controls.set_streaming(False)
        self.statusBar().showMessage("Parado.")

    # -------------------------- configuration helpers
    def _apply_initial_config(self) -> None:
        c = self.controls
        rate = float(c.cb_sample_rate.currentData())
        self.device.set_adc_rate(int(rate))
        self.dsp.update_config(sample_rate=rate)

        if c.rb_hf.isChecked():
            self.device.set_mode(RFMode.HF)
            self.dsp.update_config(center_freq=0.0, if_freq=0.0)
            self.fm.update_config(sample_rate=rate, if_freq=0.0)
            self.spectrum.set_x_range(0, rate / 2)
            self.spectrum.hide_tuned_band()
            c.set_fm_enabled(False)
        else:
            self.device.set_mode(RFMode.VHF)
            self.tuner.initialise()
            f0 = c.sp_center.value() * 1e6
            bw = float(c.cb_bandwidth.currentData())
            self.tuner.tune(int(f0))
            self.tuner.set_bandwidth(int(bw))
            self.tuner.set_gain_index(int(c.sp_tuner_gain.currentData()))
            self.dsp.update_config(center_freq=f0, if_freq=4.570e6)
            self.fm.update_config(sample_rate=rate, if_freq=4.570e6)
            xmin, xmax = self._vhf_x_range(f0, rate)
            self.spectrum.set_x_range(xmin, xmax)
            self.spectrum.set_tuned_band(f0, 200_000)
            c.set_fm_enabled(True)

        self.device.set_gpio(GPIO.PGA_EN, c.cb_pga.isChecked())
        self.device.set_gpio(GPIO.DITH, c.cb_dither.isChecked())
        self.device.set_gpio(GPIO.RANDO, c.cb_rando.isChecked())
        self.device.set_gpio(GPIO.BIAS_HF, c.cb_bias_hf.isChecked())
        self.device.set_gpio(GPIO.BIAS_VHF, c.cb_bias_vhf.isChecked())
        self.device.set_hf_attenuator_db(int(c.sp_hf_att.currentData()))
        self.device.set_vhf_attenuator_db(c.sp_vhf_att.value())

    def _on_mode(self, mode: RFMode) -> None:
        if not self.device._dev:
            return
        try:
            self.device.set_mode(mode)
            if mode == RFMode.VHF:
                self.tuner.initialise()
                f0 = self.controls.sp_center.value() * 1e6
                rate = float(self.controls.cb_sample_rate.currentData())
                self.tuner.tune(int(f0))
                self.dsp.update_config(center_freq=f0, if_freq=4.570e6)
                self.fm.update_config(if_freq=4.570e6)
                xmin, xmax = self._vhf_x_range(f0, rate)
                self.spectrum.set_x_range(xmin, xmax)
                self.spectrum.set_tuned_band(f0, 200_000)
                self.controls.set_fm_enabled(True)
            else:
                self.tuner.standby()
                rate = float(self.controls.cb_sample_rate.currentData())
                self.dsp.update_config(center_freq=0.0, if_freq=0.0)
                self.fm.stop()
                self.controls.set_fm_enabled(False)
                self.spectrum.hide_tuned_band()
                self.spectrum.set_x_range(0, rate / 2)
            self.spectrum.reset_peak()
        except (RX888Error, usb.core.USBError) as e:
            self.statusBar().showMessage(str(e), 5000)

    def _on_center(self, hz: float) -> None:
        if self.controls.rb_vhf.isChecked():
            if self.device._dev:
                try:
                    self.tuner.tune(int(hz))
                except RX888Error as e:
                    self.statusBar().showMessage(str(e), 5000)
            rate = float(self.controls.cb_sample_rate.currentData())
            self.dsp.update_config(center_freq=hz, if_freq=4.570e6)
            xmin, xmax = self._vhf_x_range(hz, rate)
            self.spectrum.set_x_range(xmin, xmax)
            self.spectrum.set_tuned_band(hz, 200_000)
        else:
            self.dsp.update_config(center_freq=0.0, if_freq=0.0)
        self.spectrum.reset_peak()

    def _on_sample_rate(self, hz: float) -> None:
        try:
            if self.device._dev:
                self.device.set_adc_rate(int(hz))
        except RX888Error as e:
            self.statusBar().showMessage(str(e), 5000)
        self.dsp.update_config(sample_rate=hz)
        self.fm.update_config(sample_rate=hz)
        if self.controls.rb_hf.isChecked():
            self.spectrum.set_x_range(0, hz / 2)
        else:
            f0 = self.controls.sp_center.value() * 1e6
            xmin, xmax = self._vhf_x_range(f0, hz)
            self.spectrum.set_x_range(xmin, xmax)
        self.spectrum.reset_peak()

    def _on_bandwidth(self, hz: float) -> None:
        if self.controls.rb_vhf.isChecked():
            if self.device._dev:
                try:
                    self.tuner.set_bandwidth(int(hz))
                except (RX888Error, usb.core.USBError) as e:
                    self.statusBar().showMessage(str(e), 5000)
            f0 = self.controls.sp_center.value() * 1e6
            rate = float(self.controls.cb_sample_rate.currentData())
            xmin, xmax = self._vhf_x_range(f0, rate)
            self.spectrum.set_x_range(xmin, xmax)
            self.spectrum.set_tuned_band(f0, 200_000)

    # ---------------------------------------------------------- streaming
    def _on_fm_toggle(self, on: bool) -> None:
        if on:
            self.fm.start()
            if self.fm.is_active():
                self.statusBar().showMessage(
                    f"FM áudio ativo — decimação ×{self.fm._dec1} "
                    f"→ {self.fm._rate1/1e3:.0f} kHz intermediário "
                    f"→ {AUDIO_RATE/1e3:.0f} kHz saída")
            else:
                self.controls.set_fm_active(False)
                self.statusBar().showMessage("Falha ao abrir saída de áudio.", 5000)
        else:
            self.fm.stop()
            self.statusBar().showMessage("FM áudio parado.")

    def _on_iq_data(self, raw: bytes) -> None:
        self.dsp.feed(raw)
        self.fm.feed(raw)

    def _refresh_plot(self) -> None:
        freqs, power = self.dsp.latest()
        if freqs is not None and power is not None:
            self.spectrum.update_spectrum(freqs, power)

    def _on_debug(self) -> None:
        self.device.hw_diagnose()
        self.dsp.debug_print()

    # ---------------------------------------------------------- shutdown
    def closeEvent(self, ev) -> None:
        try:
            self.fm.stop()
            self.device.close()
        except Exception:
            pass
        super().closeEvent(ev)
