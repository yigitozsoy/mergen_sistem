"""Ses ve kamera deneme / ayar parçaları (Cihazlar sekmesi):

- AudioControl: bir ses uç noktası için düzey kaydırıcısı (Windows'unkiyle aynı), sessiz, biçim / kanal düzeni,
  mikrofon hassasiyeti (kazanç dB aralığı), hoparlörde sol / sağ deneme sesi, mikrofonda canlı düzey göstergesi
  ve "5 sn kaydet, geri çal".
- CameraView: canlı kamera önizlemesi (yalnızca "Başlat"a basınca açılır, sekmeden çıkınca kapanır), çözünürlük.

QtMultimedia yalnızca kullanılınca yüklenir. Hiçbir ses / görüntü diske yazılmaz ya da ağa gönderilmez."""
import array
import math

from PyQt6.QtCore import QByteArray, QBuffer, QIODevice, Qt, QTimer
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QHBoxLayout, QLabel, QProgressBar, QPushButton, QSlider,
                             QVBoxLayout, QWidget)

from .. import actions
from ..config import log_error
from ..i18n import t


def _pill(text, slot):
    b = QPushButton(text)
    b.setObjectName("Pill")
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.clicked.connect(lambda _c=False: slot())
    return b


def _qt_device(ep, outputs):
    from PyQt6.QtMultimedia import QMediaDevices
    devs = QMediaDevices.audioOutputs() if outputs else QMediaDevices.audioInputs()
    for d in devs:
        try:
            if bytes(d.id()).decode("utf-8", "ignore") == ep.get("id"):
                return d
        except Exception:
            pass
    for d in devs:
        if d.description() == ep.get("name"):
            return d
    return None


def _format(dev, channels):
    from PyQt6.QtMultimedia import QAudioFormat
    f = QAudioFormat()
    f.setSampleRate(48000)
    f.setChannelCount(channels)
    f.setSampleFormat(QAudioFormat.SampleFormat.Int16)
    if dev.isFormatSupported(f):
        return f
    return dev.preferredFormat()


def tone(fmt, side="both", seconds=0.8, freq=440.0):
    """Deneme sesi (yumuşak giriş / çıkışlı sinüs) → bayt. side: left | right | both."""
    from PyQt6.QtMultimedia import QAudioFormat
    rate, ch = fmt.sampleRate(), fmt.channelCount()
    n = int(rate * seconds)
    is_float = fmt.sampleFormat() == QAudioFormat.SampleFormat.Float
    out = array.array("f" if is_float else "h")
    for i in range(n):
        env = min(1.0, i / (rate * 0.05), (n - i) / (rate * 0.05))
        v = 0.3 * env * math.sin(2 * math.pi * freq * i / rate)
        for c in range(ch):
            on = side == "both" or ch == 1 or (side == "left" and c % 2 == 0) or (side == "right" and c % 2 == 1)
            s = v if on else 0.0
            out.append(s if is_float else int(s * 32767))
    return out.tobytes()


def peak_of(data, fmt):
    from PyQt6.QtMultimedia import QAudioFormat
    if not data:
        return 0.0
    if fmt.sampleFormat() == QAudioFormat.SampleFormat.Float:
        a = array.array("f", data[:len(data) // 4 * 4])
        return min(1.0, max((abs(x) for x in a), default=0.0))
    if fmt.sampleFormat() == QAudioFormat.SampleFormat.Int16:
        a = array.array("h", data[:len(data) // 2 * 2])
        return max((abs(x) for x in a), default=0) / 32768
    return 0.0


class AudioControl(QWidget):
    def __init__(self, ep, parent=None):
        super().__init__(parent)
        from ..collect import audio
        self.ep = ep
        self.render = ep["flow"] == "render"
        self._sink = self._src = self._io = self._buf = None
        self._rec = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 4, 0, 8)
        v.setSpacing(6)
        head = QLabel(ep.get("name") or "—")
        head.setObjectName("RowLabel")
        head.setWordWrap(True)
        v.addWidget(head)
        bits = [ep.get("layout"), f"{ep['rate'] / 1000:g} kHz" if ep.get("rate") else None,
                f"{ep['bits']} bit" if ep.get("bits") else None, t("av_default") if ep.get("default") else None]
        sur = audio.surround(ep)
        if sur == "virtual":
            bits.append(t("av_virtual_surround"))
        elif sur:
            bits.append(t("av_surround", s=sur))
        info = QLabel(" · ".join(b for b in bits if b))
        info.setObjectName("Secondary")
        info.setWordWrap(True)
        v.addWidget(info)
        if not self.render and ep.get("db_max") is not None and ep.get("db_min") != ep.get("db_max"):
            g = QLabel(t("av_gain", lo=f"{ep['db_min']:+.1f}", hi=f"{ep['db_max']:+.1f}", cur=f"{ep.get('db', 0):+.1f}"))
            g.setObjectName("Secondary")
            g.setWordWrap(True)
            v.addWidget(g)
        row = QHBoxLayout()
        row.addWidget(QLabel(t("av_level")))
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 100)
        self.slider.setValue(round((ep.get("volume") or 0) * 100))
        self.val = QLabel(f"{self.slider.value()} %")
        self.val.setMinimumWidth(40)
        self.slider.valueChanged.connect(lambda x: self.val.setText(f"{x} %"))
        self.slider.sliderReleased.connect(self._set_volume)
        row.addWidget(self.slider, 1)
        row.addWidget(self.val)
        self.mute = QCheckBox(t("av_mute"))
        self.mute.setChecked(bool(ep.get("mute")))
        self.mute.toggled.connect(lambda on: audio.set_mute(ep["id"], on))
        row.addWidget(self.mute)
        v.addLayout(row)
        btns = QHBoxLayout()
        if self.render:
            btns.addWidget(_pill(t("av_test_left"), lambda: self.play_tone("left")))
            btns.addWidget(_pill(t("av_test_right"), lambda: self.play_tone("right")))
            btns.addWidget(_pill(t("av_test_both"), lambda: self.play_tone("both")))
        else:
            self.meter = QProgressBar()
            self.meter.setRange(0, 100)
            self.meter.setTextVisible(False)
            self.meter.setFixedHeight(8)
            v.addWidget(self.meter)
            self.btn_listen = _pill(t("av_listen"), self.toggle_listen)
            btns.addWidget(self.btn_listen)
            self.btn_rec = _pill(t("av_record"), self.record)
            btns.addWidget(self.btn_rec)
        btns.addStretch(1)
        v.addLayout(btns)
        self.note = QLabel("")
        self.note.setObjectName("Secondary")
        self.note.setWordWrap(True)
        v.addWidget(self.note)

    def _set_volume(self):
        from ..collect import audio
        audio.set_volume(self.ep["id"], self.slider.value() / 100)

    # ------------------------------------------------------------------ hoparlör
    def play_tone(self, side):
        try:
            from PyQt6.QtMultimedia import QAudioSink
            dev = _qt_device(self.ep, True)
            if dev is None:
                self.note.setText(t("av_no_device"))
                return
            fmt = _format(dev, 2)
            self._stop_sink()
            self._buf = QBuffer()
            self._buf.setData(QByteArray(tone(fmt, side)))
            self._buf.open(QIODevice.OpenModeFlag.ReadOnly)
            self._sink = QAudioSink(dev, fmt)
            self._sink.start(self._buf)
            self.note.setText(t("av_playing_" + side))
        except Exception as e:
            log_error(f"avtest tone: {e!r}")
            self.note.setText(str(e))

    def _stop_sink(self):
        if self._sink is not None:
            self._sink.stop()
            self._sink = None

    # ------------------------------------------------------------------ mikrofon
    def toggle_listen(self):
        if self._src is None:
            self.start_listen()
        else:
            self.stop_listen()

    def start_listen(self):
        try:
            from PyQt6.QtMultimedia import QAudioSource
            dev = _qt_device(self.ep, False)
            if dev is None:
                self.note.setText(t("av_no_device"))
                return
            self._fmt = _format(dev, 1)
            self._src = QAudioSource(dev, self._fmt)
            self._io = self._src.start()
            self._io.readyRead.connect(self._read)
            self.btn_listen.setText(t("av_stop"))
            self.note.setText(t("av_listening"))
        except Exception as e:
            log_error(f"avtest mic: {e!r}")
            self.note.setText(str(e))

    def stop_listen(self):
        if self._src is not None:
            self._src.stop()
            self._src = self._io = None
        if hasattr(self, "meter"):
            self.meter.setValue(0)
            self.btn_listen.setText(t("av_listen"))

    def _read(self):
        if self._io is None:
            return
        data = bytes(self._io.readAll())
        p = peak_of(data, self._fmt)
        self.meter.setValue(int(min(100, math.sqrt(p) * 100)))
        if self._rec is not None:
            self._rec.append(data)

    def record(self):
        if self._src is None:
            self.start_listen()
        if self._src is None:
            return
        self._rec = []
        self.btn_rec.setEnabled(False)
        self.note.setText(t("av_recording"))
        QTimer.singleShot(5000, self._playback)

    def _playback(self):
        data = b"".join(self._rec or [])
        self._rec = None
        self.btn_rec.setEnabled(True)
        fmt = self._fmt
        self.stop_listen()
        if not data:
            self.note.setText(t("av_no_sound"))
            return
        try:
            from PyQt6.QtMultimedia import QAudioSink, QMediaDevices
            self._stop_sink()
            self._buf = QBuffer()
            self._buf.setData(QByteArray(data))
            self._buf.open(QIODevice.OpenModeFlag.ReadOnly)
            self._sink = QAudioSink(QMediaDevices.defaultAudioOutput(), fmt)
            self._sink.start(self._buf)
            self.note.setText(t("av_playing_back", peak=f"{peak_of(data, fmt) * 100:.0f}"))
        except Exception as e:
            log_error(f"avtest playback: {e!r}")
            self.note.setText(str(e))

    def stop(self):
        self.stop_listen()
        self._stop_sink()


class CameraView(QWidget):
    def __init__(self, names=(), parent=None):
        super().__init__(parent)
        self.cam = self.session = self.video = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 4, 0, 8)
        v.setSpacing(6)
        row = QHBoxLayout()
        self.combo = QComboBox()
        self.fmt = QComboBox()
        row.addWidget(self.combo, 1)
        row.addWidget(self.fmt)
        v.addLayout(row)
        self.box = QVBoxLayout()
        v.addLayout(self.box)
        btns = QHBoxLayout()
        self.btn = _pill(t("av_cam_start"), self.toggle)
        btns.addWidget(self.btn)
        btns.addWidget(_pill(t("av_cam_settings"), lambda: actions.open_url("ms-settings:camera")))
        btns.addStretch(1)
        v.addLayout(btns)
        self.note = QLabel(t("av_cam_note"))
        self.note.setObjectName("Secondary")
        self.note.setWordWrap(True)
        v.addWidget(self.note)
        self.devices = []
        try:
            from PyQt6.QtMultimedia import QMediaDevices
            self.devices = list(QMediaDevices.videoInputs())
        except Exception as e:
            log_error(f"camera list: {e!r}")
        for d in self.devices:
            self.combo.addItem(d.description())
        pref = next((i for i, d in enumerate(self.devices) if d.description() in names), 0)
        self.combo.setCurrentIndex(pref)
        self.combo.currentIndexChanged.connect(self._formats)
        self._formats()

    def _formats(self):
        self.fmt.clear()
        i = self.combo.currentIndex()
        if not 0 <= i < len(self.devices):
            return
        seen = set()
        for f in sorted(self.devices[i].videoFormats(), key=lambda f: (-f.resolution().width(), -f.maxFrameRate())):
            key = (f.resolution().width(), f.resolution().height(), round(f.maxFrameRate()))
            if key in seen:
                continue
            seen.add(key)
            self.fmt.addItem(f"{key[0]}×{key[1]} · {key[2]} fps", f)
        if self.cam is not None:
            self.stop()

    def toggle(self):
        if self.cam is None:
            self.start()
        else:
            self.stop()

    def start(self):
        i = self.combo.currentIndex()
        if not 0 <= i < len(self.devices):
            self.note.setText(t("av_no_device"))
            return
        try:
            from PyQt6.QtMultimedia import QCamera, QMediaCaptureSession
            from PyQt6.QtMultimediaWidgets import QVideoWidget
            self.video = QVideoWidget()
            self.video.setMinimumHeight(220)
            self.box.addWidget(self.video)
            self.cam = QCamera(self.devices[i])
            f = self.fmt.currentData()
            if f is not None:
                self.cam.setCameraFormat(f)
            self.session = QMediaCaptureSession()
            self.session.setCamera(self.cam)
            self.session.setVideoOutput(self.video)
            self.cam.errorOccurred.connect(lambda _e, s: self.note.setText(s))
            self.cam.start()
            self.btn.setText(t("av_cam_stop"))
            self.note.setText(t("av_cam_on"))
        except Exception as e:
            log_error(f"camera: {e!r}")
            self.note.setText(str(e))
            self.stop()

    def stop(self):
        if self.cam is not None:
            self.cam.stop()
        self.cam = self.session = None
        if self.video is not None:
            self.video.setParent(None)
            self.video.deleteLater()
            self.video = None
        self.btn.setText(t("av_cam_start"))
        self.note.setText(t("av_cam_note"))
