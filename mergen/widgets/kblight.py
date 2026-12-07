"""Clevo klavye ışığı denetimi (parlaklık kaydırıcısı + hazır renkler + özel renk). Cihaz ve Cihazlar sekmelerinde
ortak. İlk yazmada bir kez ne gönderileceğini gösterip onay ister (clevo_kb_confirmed); son değer clevo_kb'de."""
import threading

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QColorDialog, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout, QWidget

from .. import actions
from ..config import log_error, prefs
from ..i18n import t
from ..theme import color, theme

KB_PRESETS = ["#ffffff", "#ff0000", "#00ff00", "#0000ff", "#00ffff", "#ffff00", "#ff6000", "#ff00ff"]


class KbLight(QWidget):
    def __init__(self, vendor, parent=None, compact=False):
        super().__init__(parent)
        self.vendor = vendor
        last = prefs.get("clevo_kb") or {}
        if compact:                 # dar panel: kaydırıcı ve renkler iki satır
            v = QVBoxLayout(self)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(8)
            h, h2 = QHBoxLayout(), QHBoxLayout()
            h.setSpacing(8)
            h2.setSpacing(8)
            v.addLayout(h)
            v.addLayout(h2)
        else:
            h = h2 = QHBoxLayout(self)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(8)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 100)
        self.slider.setMinimumWidth(160)
        self.slider.setValue(int(last.get("brightness_pct", 0)))
        self.value = QLabel(f"{self.slider.value()} %" if "brightness_pct" in last else "—")
        self.value.setObjectName("RowValue")
        self.value.setMinimumWidth(44)
        self.slider.valueChanged.connect(lambda x: self.value.setText(f"{x} %"))
        self.slider.sliderReleased.connect(lambda: self.apply(brightness_pct=self.slider.value()))
        h.addWidget(self.slider, 1 if compact else 0)
        h.addWidget(self.value)
        self.swatches = []
        for c in KB_PRESETS:
            b = QPushButton()
            b.setFixedSize(22, 22)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip(c)
            b.clicked.connect(lambda _=False, c=c: self.apply(color=c))
            h2.addWidget(b)
            self.swatches.append((b, c))
        more = QPushButton(t("dev_kb_custom"))
        more.setObjectName("Pill")
        more.setCursor(Qt.CursorShape.PointingHandCursor)
        more.clicked.connect(self.pick)
        h2.addWidget(more)
        h2.addStretch(1)
        theme.bind(self, lambda w: w.paint())

    def paint(self):
        cur = (prefs.get("clevo_kb") or {}).get("color")
        for b, c in self.swatches:
            ring = color("text") if c.lower() != color("text").lower() else "#808080"
            b.setStyleSheet(f"QPushButton {{ background: {c}; border-radius: {b.width() // 2}px; border: "
                            f"{'2px solid ' + ring if c == cur else '1px solid rgba(128,128,128,0.5)'}; }}")

    def pick(self):
        cur = (prefs.get("clevo_kb") or {}).get("color") or "#ffffff"
        c = QColorDialog.getColor(QColor(cur), self, t("dev_kb_color"))
        if c.isValid():
            self.apply(color=c.name())

    def apply(self, brightness_pct=None, color=None):
        from ..vendors import clevo
        raw = None if brightness_pct is None else round(brightness_pct * 255 / 100)
        if not prefs.get("clevo_kb_confirmed"):
            subs = []
            if color is not None:
                subs += [f"SetDCHU_Data({clevo.KB_CMD}, SubCMD={z}, {clevo.kb_color_value(color):#08x})"
                         for z in clevo.KB_ZONES]
            if raw is not None:
                subs.append(f"SetDCHU_Data({clevo.KB_CMD}, SubCMD={clevo.KB_BRIGHTNESS}, {raw})")
            if not actions.confirm(self, t("dev_keyboard"), t("dev_kb_confirm"), t("apply"), destructive=False,
                                   details="\n".join(subs)):
                return
            prefs.set("clevo_kb_confirmed", True)
        last = dict(prefs.get("clevo_kb") or {})
        vendor = self.vendor

        def work():
            try:
                vendor.set_keyboard(brightness=raw, color=color)
            except Exception as e:
                log_error(f"keyboard: {e!r}")
        threading.Thread(target=work, daemon=True).start()
        if color is not None:
            last["color"] = color
        if brightness_pct is not None:
            last["brightness_pct"] = brightness_pct
        prefs.set("clevo_kb", last)
        self.paint()
