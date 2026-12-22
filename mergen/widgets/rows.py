"""Windows Ayarları düzeninde düz satırlar: simge · ad + durum satırı · sağda denetim · açılır gövde.

Donanım grubundaki sayfalar (Sistem, Cihazlar, Güç) ortak kullanır. Gölge, kabartma ve çizim yok."""
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from ..theme import is_dark, theme
from . import IconLabel

ROW_H = 60
GAP = 4                 # satırlar arası
BODY_W = 720            # açılan gövdede içerik bundan geniş olmaz (kaydırıcılar pencere boyunca uzamasın)
STATE_COLORS = {"ok": ("#6ccb5f", "#0f7b0f"), "warn": ("#fce100", "#9d5d00")}


class ElideLabel(QLabel):
    """Tek satır; sığmayan metin "…" ile kısalır (tamamı ipucunda)."""

    def __init__(self, name):
        super().__init__()
        self._full = ""
        self.setObjectName(name)
        self.setMinimumWidth(40)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def set_full(self, text):
        self._full = text or ""
        self._elide()

    def _elide(self):
        shown = self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideRight, max(20, self.width()))
        self.setText(shown)
        self.setToolTip(self._full if shown != self._full else "")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._elide()


class StateDot(QWidget):
    """Durum noktası: yeşil = bağlı / çalışıyor, sarı = sorun; durum yoksa gizli."""

    def __init__(self):
        super().__init__()
        self.state = None
        self.setFixedSize(8, 8)
        theme.bind(self, lambda w: w.update())

    def set_state(self, state):
        self.state = state if state in STATE_COLORS else None
        self.setVisible(self.state is not None)
        self.update()

    def paintEvent(self, _e):
        if self.state is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(STATE_COLORS[self.state][0 if is_dark() else 1]))
        p.drawEllipse(0, 0, 8, 8)
        p.end()


def section_head(text):
    lab = QLabel(text)
    lab.setObjectName("SectionHead")
    lab.setContentsMargins(2, 12, 0, 4)
    return lab


class SettingRow(QFrame):
    """Bir ayar / cihaz satırı. expandable: tıklayınca `toggled` yayar; açıp kapatmak sahibinin işi (set_open).
    `right` = sağdaki denetimlerin yerleşimi, `body` = açılan gövdenin yerleşimi."""
    toggled = pyqtSignal()

    def __init__(self, icon=None, title="", sub="", expandable=False, state=None):
        super().__init__()
        self.setObjectName("SetRow")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.expandable = expandable
        self.is_open = False
        self._icon = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.head = QFrame()
        self.head.setObjectName("SetRowHead")
        self.head.setProperty("click", expandable)
        self.head.setMinimumHeight(ROW_H)
        h = QHBoxLayout(self.head)
        h.setContentsMargins(16, 8, 14, 8)
        h.setSpacing(14)
        self.icon_box = QHBoxLayout()
        h.addLayout(self.icon_box)
        names = QWidget()
        names.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        text = QVBoxLayout(names)
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(2)
        text.addStretch(1)
        self.title = ElideLabel("RowName")
        self.title.setMinimumWidth(110)
        text.addWidget(self.title)
        line = QHBoxLayout()
        line.setSpacing(6)
        self.dot = StateDot()
        line.addWidget(self.dot, 0, Qt.AlignmentFlag.AlignVCenter)
        self.sub = ElideLabel("Secondary")
        line.addWidget(self.sub, 1)
        text.addLayout(line)
        text.addStretch(1)
        h.addWidget(names, 1)
        side = QWidget()                 # denetimler kendi genişliğinde kalır, artan yer ada gider
        side.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        self.right = QHBoxLayout(side)
        self.right.setContentsMargins(0, 0, 0, 0)
        self.right.setSpacing(10)
        h.addWidget(side)
        self.chev_down = IconLabel("expand_more", 18, "text2")
        self.chev_up = IconLabel("expand_less", 18, "text2")
        for c in (self.chev_down, self.chev_up):
            h.addWidget(c, 0, Qt.AlignmentFlag.AlignVCenter)
            c.hide()
        v.addWidget(self.head)
        self.body_box = QFrame()
        self.body_box.setObjectName("SetRowBody")
        bl = QHBoxLayout(self.body_box)
        bl.setContentsMargins(50, 12, 16, 16)
        bl.setSpacing(0)
        inner = QWidget()
        inner.setMaximumWidth(BODY_W)
        inner.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.body = QVBoxLayout(inner)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(8)
        bl.addWidget(inner, 100)
        bl.addStretch(1)
        self.body_box.hide()
        v.addWidget(self.body_box)
        if expandable:
            self.head.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            self.chev_down.show()
        self.update_row(icon, title, sub, state)

    def update_row(self, icon, title, sub, state=None):
        if icon != self._icon:
            self._icon = icon
            while self.icon_box.count():
                w = self.icon_box.takeAt(0).widget()
                w.hide()
                w.deleteLater()
            if icon:
                self.icon_box.addWidget(IconLabel(icon, 20, "text"), 0, Qt.AlignmentFlag.AlignVCenter)
        self.title.set_full(title or "—")
        self.setAccessibleName(title or "")
        self.set_sub(sub, state)

    def set_sub(self, sub, state=None):
        self.sub.set_full(sub or "")
        self.sub.setVisible(bool(sub))
        self.dot.set_state(state if sub else None)

    def set_open(self, on):
        self.is_open = bool(on)
        self.body_box.setVisible(self.is_open)
        if self.expandable:
            self.chev_down.setVisible(not self.is_open)
            self.chev_up.setVisible(self.is_open)

    def mouseReleaseEvent(self, e):
        if self.expandable and e.button() == Qt.MouseButton.LeftButton \
                and self.head.geometry().contains(e.position().toPoint()):
            self.toggled.emit()
        super().mouseReleaseEvent(e)

    def keyPressEvent(self, e):
        if self.expandable and e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.toggled.emit()
            return
        super().keyPressEvent(e)


