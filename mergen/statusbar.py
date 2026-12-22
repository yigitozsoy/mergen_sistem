"""Alt durum satırı (kamug'daki gibi çizgisiz): solda sayfanın kısa açıklaması, sağda işlemci / bellek."""
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QWidget

from .i18n import t
from .widgets import IconLabel


class ElidedLabel(QLabel):
    """Sığmayan metni "…" ile keser, tamamı ipucunda."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._full = ""
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def set_full(self, text):
        self._full = text
        self._fit()

    def full(self):
        return self._full

    def _fit(self):
        s = self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideRight, max(0, self.width()))
        self.setText(s)
        self.setToolTip(self._full if s != self._full else "")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()


class StatusBar(QWidget):
    HEIGHT = 34

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("StatusBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(self.HEIGHT)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(20, 0, 22, 4)
        lay.setSpacing(10)
        lay.addWidget(IconLabel("info", 16, "text2"))
        self.info = ElidedLabel()
        self.info.setObjectName("StatusText")
        lay.addWidget(self.info, 1)
        self.live = QLabel()
        self.live.setObjectName("StatusText")
        lay.addWidget(self.live)
        self.timer = QTimer(self)
        self.timer.setInterval(2000)
        self.timer.timeout.connect(self.refresh)

    def set_info(self, text):
        self.info.set_full(text)

    def refresh(self):
        import psutil
        try:
            cpu, mem = psutil.cpu_percent(None), psutil.virtual_memory().percent
        except Exception:
            self.live.setText("")
            return
        self.live.setText(t("status_live", cpu=round(cpu), mem=round(mem)))

    def showEvent(self, e):
        super().showEvent(e)
        self.refresh()
        self.timer.start()

    def hideEvent(self, e):
        self.timer.stop()
        super().hideEvent(e)
