"""Right-side control panel for the spectrum analyzer."""
from __future__ import annotations

from PyQt5 import QtCore, QtWidgets

from rx888.constants import RFMode, R820T2_LNA_GAIN_STEPS
from rx888.dsp import WINDOW_TYPES
from rx888.tuner import R820T2_BANDWIDTHS_HZ


class ControlPanel(QtWidgets.QWidget):
    # ---------------------- signals
    connectRequested = QtCore.pyqtSignal()
    disconnectRequested = QtCore.pyqtSignal()
    startRequested = QtCore.pyqtSignal()
    stopRequested = QtCore.pyqtSignal()

    modeChanged = QtCore.pyqtSignal(RFMode)
    centerFreqChanged = QtCore.pyqtSignal(float)   # Hz
    sampleRateChanged = QtCore.pyqtSignal(float)   # Hz
    bandwidthChanged = QtCore.pyqtSignal(float)    # Hz (R820T2 IF filter)
    fftSizeChanged = QtCore.pyqtSignal(int)
    windowChanged = QtCore.pyqtSignal(str)
    averagesChanged = QtCore.pyqtSignal(int)
    hfAttChanged = QtCore.pyqtSignal(int)
    vhfAttChanged = QtCore.pyqtSignal(int)
    tunerGainChanged = QtCore.pyqtSignal(int)
    pgaChanged = QtCore.pyqtSignal(bool)
    ditherChanged = QtCore.pyqtSignal(bool)
    randoChanged = QtCore.pyqtSignal(bool)
    biasHFChanged = QtCore.pyqtSignal(bool)
    biasVHFChanged = QtCore.pyqtSignal(bool)
    yRangeChanged = QtCore.pyqtSignal(float, float)
    peakHoldToggled = QtCore.pyqtSignal(bool)
    resetPeakRequested = QtCore.pyqtSignal()

    fmAudioToggled = QtCore.pyqtSignal(bool)     # True = start
    fmVolumeChanged = QtCore.pyqtSignal(float)   # 0.0 – 2.0
    fmDeemphChanged = QtCore.pyqtSignal(float)   # tc in seconds
    fmDeviationChanged = QtCore.pyqtSignal(float)  # Hz
    fmAudioBWChanged = QtCore.pyqtSignal(float)    # Hz (audio LP cutoff)
    fmSquelchChanged = QtCore.pyqtSignal(float)    # dBFS threshold

    def __init__(self, parent=None):
        super().__init__(parent)
        self._build_ui()

    # ---------------------------------------------------------- UI
    def _build_ui(self) -> None:
        # Minimum width prevents the splitter from compressing the panel
        self.setMinimumWidth(300)

        # Outer layout: just holds a QScrollArea
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)

        inner = QtWidgets.QWidget()
        inner.setMinimumWidth(280)
        root = QtWidgets.QVBoxLayout(inner)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        scroll.setWidget(inner)
        outer.addWidget(scroll)

        # ------ Connection ----------------------------------------
        gb_conn = QtWidgets.QGroupBox("Dispositivo")
        f = QtWidgets.QFormLayout(gb_conn)
        self.btn_connect = QtWidgets.QPushButton("Conectar")
        self.btn_disconnect = QtWidgets.QPushButton("Desconectar")
        self.btn_disconnect.setEnabled(False)
        self.btn_start = QtWidgets.QPushButton("Iniciar varredura")
        self.btn_stop = QtWidgets.QPushButton("Parar")
        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(False)
        self.lbl_status = QtWidgets.QLabel("Desconectado")
        self.lbl_status.setStyleSheet("color: #888;")
        f.addRow(self.btn_connect)
        f.addRow(self.btn_disconnect)
        f.addRow(self.btn_start)
        f.addRow(self.btn_stop)
        f.addRow("Status:", self.lbl_status)
        root.addWidget(gb_conn)

        # ------ RF mode --------------------------------------------
        gb_mode = QtWidgets.QGroupBox("Modo de RF")
        v = QtWidgets.QVBoxLayout(gb_mode)
        self.rb_hf = QtWidgets.QRadioButton("HF (10 kHz - 32 MHz, direct sampling)")
        self.rb_vhf = QtWidgets.QRadioButton("VHF/UHF (32 MHz - 1.7 GHz, R820T2)")
        self.rb_hf.setChecked(True)
        v.addWidget(self.rb_hf)
        v.addWidget(self.rb_vhf)
        root.addWidget(gb_mode)

        # ------ Frequency / sample rate ----------------------------
        gb_freq = QtWidgets.QGroupBox("Frequência e taxa de amostragem")
        f = QtWidgets.QFormLayout(gb_freq)
        self.sp_center = QtWidgets.QDoubleSpinBox()
        self.sp_center.setRange(0.0, 1700.0)
        self.sp_center.setDecimals(6)
        self.sp_center.setSuffix(" MHz")
        self.sp_center.setValue(14.2)
        self.sp_center.setSingleStep(0.1)
        f.addRow("Centro:", self.sp_center)

        self.cb_sample_rate = QtWidgets.QComboBox()
        for hz in (8_000_000, 16_000_000, 32_000_000, 50_000_000,
                   64_000_000, 100_000_000, 128_000_000):
            self.cb_sample_rate.addItem(f"{hz/1e6:.0f} MS/s", hz)
        self.cb_sample_rate.setCurrentText("64 MS/s")
        f.addRow("Sample rate (ADC):", self.cb_sample_rate)

        self.cb_bandwidth = QtWidgets.QComboBox()
        for hz in R820T2_BANDWIDTHS_HZ:
            self.cb_bandwidth.addItem(f"{hz/1e6:.2f} MHz", hz)
        self.cb_bandwidth.setCurrentText("1.50 MHz")
        f.addRow("BW IF (R820T2):", self.cb_bandwidth)
        root.addWidget(gb_freq)

        # ------ FFT / window ---------------------------------------
        gb_fft = QtWidgets.QGroupBox("Análise espectral")
        f = QtWidgets.QFormLayout(gb_fft)
        self.cb_fft = QtWidgets.QComboBox()
        for n in (1024, 2048, 4096, 8192, 16384, 32768, 65536):
            self.cb_fft.addItem(str(n), n)
        self.cb_fft.setCurrentText("8192")
        f.addRow("Tamanho FFT:", self.cb_fft)

        self.cb_window = QtWidgets.QComboBox()
        self.cb_window.addItems(WINDOW_TYPES)
        self.cb_window.setCurrentText("hann")
        f.addRow("Janela:", self.cb_window)

        self.sp_avg = QtWidgets.QSpinBox()
        self.sp_avg.setRange(1, 64)
        self.sp_avg.setValue(4)
        f.addRow("Médias (EMA):", self.sp_avg)
        root.addWidget(gb_fft)

        # ------ Gain & filtering -----------------------------------
        gb_gain = QtWidgets.QGroupBox("Ganho e filtragem")
        f = QtWidgets.QFormLayout(gb_gain)
        self.sp_hf_att = QtWidgets.QComboBox()
        for db in (0, 10, 20):
            self.sp_hf_att.addItem(f"{db} dB", db)
        f.addRow("Atenuador HF:", self.sp_hf_att)

        self.sp_vhf_att = QtWidgets.QSpinBox()
        self.sp_vhf_att.setRange(0, 31)
        self.sp_vhf_att.setSuffix(" dB")
        f.addRow("Atenuador VHF:", self.sp_vhf_att)

        self.sp_tuner_gain = QtWidgets.QComboBox()
        for idx, db in enumerate(R820T2_LNA_GAIN_STEPS):
            self.sp_tuner_gain.addItem(f"{db} dB  (idx {idx})", idx)
        self.sp_tuner_gain.setCurrentIndex(8)
        f.addRow("Ganho tuner (R820T2):", self.sp_tuner_gain)

        self.cb_pga = QtWidgets.QCheckBox("Pré-amp HF (~9 dB)")
        self.cb_pga.setChecked(True)
        f.addRow(self.cb_pga)

        self.cb_dither = QtWidgets.QCheckBox("Dithering ADC")
        self.cb_rando = QtWidgets.QCheckBox("Randomiser ADC")
        f.addRow(self.cb_dither)
        f.addRow(self.cb_rando)

        self.cb_bias_hf = QtWidgets.QCheckBox("Bias-T HF (5 V)")
        self.cb_bias_vhf = QtWidgets.QCheckBox("Bias-T VHF (5 V)")
        f.addRow(self.cb_bias_hf)
        f.addRow(self.cb_bias_vhf)
        root.addWidget(gb_gain)

        # ------ Display --------------------------------------------
        gb_disp = QtWidgets.QGroupBox("Visualização")
        f = QtWidgets.QFormLayout(gb_disp)
        self.sp_ymin = QtWidgets.QSpinBox()
        self.sp_ymin.setRange(-200, 0); self.sp_ymin.setValue(-130)
        self.sp_ymax = QtWidgets.QSpinBox()
        self.sp_ymax.setRange(-200, 50); self.sp_ymax.setValue(0)
        h = QtWidgets.QHBoxLayout()
        h.addWidget(self.sp_ymin); h.addWidget(QtWidgets.QLabel("até")); h.addWidget(self.sp_ymax)
        f.addRow("Eixo Y (dB):", h)

        self.cb_peak = QtWidgets.QCheckBox("Peak hold")
        self.cb_peak.setChecked(True)
        self.btn_reset_peak = QtWidgets.QPushButton("Reset peak")
        peak_h = QtWidgets.QHBoxLayout()
        peak_h.addWidget(self.cb_peak); peak_h.addWidget(self.btn_reset_peak)
        f.addRow(peak_h)
        root.addWidget(gb_disp)

        # ------ FM Áudio ------------------------------------------
        gb_fm = QtWidgets.QGroupBox("FM Áudio (mono)")
        f = QtWidgets.QFormLayout(gb_fm)

        self.btn_fm = QtWidgets.QPushButton("Ouvir FM")
        self.btn_fm.setCheckable(True)
        self.btn_fm.setEnabled(False)
        f.addRow(self.btn_fm)

        self.sl_volume = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.sl_volume.setRange(0, 200)
        self.sl_volume.setValue(100)
        self.sl_volume.setTickPosition(QtWidgets.QSlider.TicksBelow)
        self.sl_volume.setTickInterval(50)
        self.lbl_volume = QtWidgets.QLabel("100 %")
        vol_h = QtWidgets.QHBoxLayout()
        vol_h.addWidget(self.sl_volume)
        vol_h.addWidget(self.lbl_volume)
        f.addRow("Volume:", vol_h)

        self.cb_deemph = QtWidgets.QComboBox()
        self.cb_deemph.addItem("75 µs  (BR / US)", 75e-6)
        self.cb_deemph.addItem("50 µs  (Europa)",  50e-6)
        f.addRow("De-ênfase:", self.cb_deemph)

        # --- Configuração do demodulador / taxa de Nyquist do áudio ---
        f.addRow(QtWidgets.QLabel("── Configuração do demodulador ──"))

        self.cb_fm_mode = QtWidgets.QComboBox()
        self.cb_fm_mode.addItem("WFM — Broadcast (±75 kHz)",  ("wfm", 75_000, 15_000))
        self.cb_fm_mode.addItem("WFM — Largo     (±100 kHz)", ("wfm", 100_000, 15_000))
        self.cb_fm_mode.addItem("NFM — Voz        (±5 kHz)",  ("nfm",  5_000,  3_000))
        self.cb_fm_mode.addItem("NFM — Dados      (±2.5 kHz)",("nfm",  2_500,  2_500))
        f.addRow("Modo FM:", self.cb_fm_mode)

        self.sp_fm_dev = QtWidgets.QSpinBox()
        self.sp_fm_dev.setRange(1, 200)
        self.sp_fm_dev.setValue(75)
        self.sp_fm_dev.setSuffix(" kHz")
        self.sp_fm_dev.setToolTip(
            "Desvio de pico do sinal FM.\n"
            "WFM broadcast = 75 kHz  |  NFM voz = 5 kHz")
        f.addRow("Desvio FM:", self.sp_fm_dev)

        self.sp_audio_bw = QtWidgets.QSpinBox()
        self.sp_audio_bw.setRange(1, 20)
        self.sp_audio_bw.setValue(15)
        self.sp_audio_bw.setSuffix(" kHz")
        self.sp_audio_bw.setToolTip(
            "Frequência de corte do filtro de áudio (Nyquist do áudio).\n"
            "Valores maiores = mais brilho/ruído; menores = mais grave/limpo.\n"
            "WFM = 15 kHz  |  NFM voz = 3 kHz")
        f.addRow("Corte áudio (Nyquist):", self.sp_audio_bw)

        self.sp_squelch = QtWidgets.QSpinBox()
        self.sp_squelch.setRange(-100, 0)
        self.sp_squelch.setValue(-70)
        self.sp_squelch.setSuffix(" dBFS")
        self.sp_squelch.setToolTip(
            "Supressor de ruído (squelch): silencia quando\n"
            "a potência do sinal IF cai abaixo deste limiar.\n"
            "0 dBFS = sempre silencioso | -100 dBFS = squelch desligado")
        f.addRow("Squelch:", self.sp_squelch)

        root.addWidget(gb_fm)

        self.btn_debug = QtWidgets.QPushButton("Debug (print config)")
        root.addWidget(self.btn_debug)

        root.addStretch(1)

        self._wire_signals()

    # ---------------------------------------------------------- signals
    def _wire_signals(self) -> None:
        self.btn_connect.clicked.connect(self.connectRequested.emit)
        self.btn_disconnect.clicked.connect(self.disconnectRequested.emit)
        self.btn_start.clicked.connect(self.startRequested.emit)
        self.btn_stop.clicked.connect(self.stopRequested.emit)

        self.rb_hf.toggled.connect(
            lambda on: on and self.modeChanged.emit(RFMode.HF))
        self.rb_vhf.toggled.connect(
            lambda on: on and self.modeChanged.emit(RFMode.VHF))

        self.sp_center.valueChanged.connect(
            lambda mhz: self.centerFreqChanged.emit(mhz * 1e6))
        self.cb_sample_rate.currentIndexChanged.connect(
            lambda _: self.sampleRateChanged.emit(
                float(self.cb_sample_rate.currentData())))
        self.cb_bandwidth.currentIndexChanged.connect(
            lambda _: self.bandwidthChanged.emit(
                float(self.cb_bandwidth.currentData())))

        self.cb_fft.currentIndexChanged.connect(
            lambda _: self.fftSizeChanged.emit(int(self.cb_fft.currentData())))
        self.cb_window.currentTextChanged.connect(self.windowChanged.emit)
        self.sp_avg.valueChanged.connect(self.averagesChanged.emit)

        self.sp_hf_att.currentIndexChanged.connect(
            lambda _: self.hfAttChanged.emit(int(self.sp_hf_att.currentData())))
        self.sp_vhf_att.valueChanged.connect(self.vhfAttChanged.emit)
        self.sp_tuner_gain.currentIndexChanged.connect(
            lambda _: self.tunerGainChanged.emit(int(self.sp_tuner_gain.currentData())))
        self.cb_pga.toggled.connect(self.pgaChanged.emit)
        self.cb_dither.toggled.connect(self.ditherChanged.emit)
        self.cb_rando.toggled.connect(self.randoChanged.emit)
        self.cb_bias_hf.toggled.connect(self.biasHFChanged.emit)
        self.cb_bias_vhf.toggled.connect(self.biasVHFChanged.emit)

        self.sp_ymin.valueChanged.connect(self._emit_y)
        self.sp_ymax.valueChanged.connect(self._emit_y)
        self.cb_peak.toggled.connect(self.peakHoldToggled.emit)
        self.btn_reset_peak.clicked.connect(self.resetPeakRequested.emit)

        self.btn_fm.toggled.connect(self._on_fm_toggled)
        self.sl_volume.valueChanged.connect(self._on_volume_changed)
        self.cb_deemph.currentIndexChanged.connect(
            lambda _: self.fmDeemphChanged.emit(float(self.cb_deemph.currentData())))
        self.cb_fm_mode.currentIndexChanged.connect(self._on_fm_mode_changed)
        self.sp_fm_dev.valueChanged.connect(
            lambda v: self.fmDeviationChanged.emit(float(v) * 1e3))
        self.sp_audio_bw.valueChanged.connect(
            lambda v: self.fmAudioBWChanged.emit(float(v) * 1e3))
        self.sp_squelch.valueChanged.connect(
            lambda v: self.fmSquelchChanged.emit(float(v)))

    def _emit_y(self) -> None:
        self.yRangeChanged.emit(float(self.sp_ymin.value()),
                                float(self.sp_ymax.value()))

    # ---------------------------------------------------------- helpers
    def set_status(self, text: str, color: str = "#888") -> None:
        self.lbl_status.setText(text)
        self.lbl_status.setStyleSheet(f"color: {color};")

    def set_connected(self, on: bool) -> None:
        self.btn_connect.setEnabled(not on)
        self.btn_disconnect.setEnabled(on)
        self.btn_start.setEnabled(on)
        self.btn_stop.setEnabled(False)

    def set_streaming(self, on: bool) -> None:
        self.btn_start.setEnabled(not on)
        self.btn_stop.setEnabled(on)

    def set_fm_enabled(self, on: bool) -> None:
        """Enable/disable FM audio button (only valid in VHF mode)."""
        self.btn_fm.setEnabled(on)
        if not on and self.btn_fm.isChecked():
            self.btn_fm.setChecked(False)

    def set_fm_active(self, on: bool) -> None:
        self.btn_fm.setChecked(on)
        self.btn_fm.setText("Parar FM" if on else "Ouvir FM")

    def _on_fm_mode_changed(self) -> None:
        _, dev_hz, bw_hz = self.cb_fm_mode.currentData()
        # Block spinbox signals so they don't fire twice
        self.sp_fm_dev.blockSignals(True)
        self.sp_audio_bw.blockSignals(True)
        self.sp_fm_dev.setValue(int(dev_hz // 1000))
        self.sp_audio_bw.setValue(int(bw_hz // 1000))
        self.sp_fm_dev.blockSignals(False)
        self.sp_audio_bw.blockSignals(False)
        self.fmDeviationChanged.emit(float(dev_hz))
        self.fmAudioBWChanged.emit(float(bw_hz))

    def _on_fm_toggled(self, checked: bool) -> None:
        self.btn_fm.setText("Parar FM" if checked else "Ouvir FM")
        self.fmAudioToggled.emit(checked)

    def _on_volume_changed(self, val: int) -> None:
        self.lbl_volume.setText(f"{val} %")
        self.fmVolumeChanged.emit(val / 100.0)
