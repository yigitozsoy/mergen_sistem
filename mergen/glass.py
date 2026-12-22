"""Liquid glass: yalnızca içeriğin ÜSTÜNDE yüzen parçalarda (menüler, komut paleti, kayan sekme seçicisi, mini pencere).

Menü / palet açılırken arkasındaki pencere parçası bir kez alınır, bulanıklaştırılır; kenarda hafif kırılma, üstte
ışık, çevrede parlak ince çizgi çizilir. Canlı bulanıklık yok: açık menü hiçbir maliyet getirmez. Tablo, kart ve
grafikler bilerek düz kalır (okunurluk + kaydırma hızı)."""
from PyQt6.QtCore import QEasingCurve, QEvent, QPoint, QRect, QRectF, Qt, QVariantAnimation
from PyQt6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QApplication, QFrame, QMenu, QWidget

from .theme import R_CARD, color, is_dark, qcolor

BLUR = 14            # küçültme oranı: büyüdükçe daha bulanık
EDGE = 7             # kırılma şeridinin eni (px)


def blurred(img, factor=BLUR):
    """Küçült + büyüt bulanıklığı (Gauss'a yakın, birkaç ms)."""
    w, h = max(1, img.width()), max(1, img.height())
    mode = (Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    small = img.scaled(max(2, w // factor), max(2, h // factor), *mode)
    mid = small.scaled(max(2, w * 2 // factor), max(2, h * 2 // factor), *mode)
    return mid.scaled(w, h, *mode)


def backdrop(host, rect):
    """host penceresinin, genel (ekran) koordinatlı rect altında kalan parçasının bulanık görüntüsü.
    Pencerenin dışında kalan yer tema zeminiyle dolar. Alınamazsa None (cam düz renge düşer)."""
    try:
        img = QImage(rect.size(), QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(qcolor("bg"))
        if host is not None and host.isVisible():
            local = QRect(host.mapFromGlobal(rect.topLeft()), rect.size())
            part = local.intersected(host.rect())
            if not part.isEmpty():
                p = QPainter(img)
                p.drawPixmap(QRect(part.topLeft() - local.topLeft(), part.size()), host.grab(part))
                p.end()
        return blurred(img)
    except Exception:
        return None


def paint(p, rect, radius=R_CARD, back=None, tint=None):
    """Cam yüzeyi çizer. back: backdrop(); tint: zemin örtüsünün saydamlığı 0..1; thumb: kontrol içi küçük cam."""
    dark = is_dark()
    r = QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5)
    shape = QPainterPath()
    shape.addRoundedRect(r, radius, radius)
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.setPen(Qt.PenStyle.NoPen)
    if back is not None:
        p.save()
        p.setClipPath(shape)
        p.drawImage(r, back)
        # kenar kırılması: çevre şeridinde arka plan büyütülmüş görünür
        inner = QPainterPath()
        inner.addRoundedRect(r.adjusted(EDGE, EDGE, -EDGE, -EDGE), max(1, radius - 2), max(1, radius - 2))
        p.setClipPath(shape.subtracted(inner))
        p.drawImage(r.adjusted(-r.width() * 0.06, -r.height() * 0.06, r.width() * 0.06, r.height() * 0.06), back)
        p.restore()
    base = QColor(44, 44, 44) if dark else QColor(251, 251, 251)
    base.setAlphaF(tint if tint is not None else (0.74 if back is not None else 0.95))
    p.fillPath(shape, base)
    sheen = QLinearGradient(r.topLeft(), r.bottomLeft())
    k = 26 if dark else 90
    sheen.setColorAt(0, QColor(255, 255, 255, k))
    sheen.setColorAt(min(0.5, 40 / max(1.0, r.height())), QColor(255, 255, 255, k // 5))
    sheen.setColorAt(1, QColor(255, 255, 255, 0))
    p.fillPath(shape, sheen)
    # ışık sol üstten: çizgi orada parlak, ortada söner, sağ altta yeniden belirir
    rim = QLinearGradient(r.topLeft(), r.bottomRight())
    if dark:
        a = (84, 20, 48)
        rim.setColorAt(0, QColor(255, 255, 255, a[0]))
        rim.setColorAt(0.5, QColor(255, 255, 255, a[1]))
        rim.setColorAt(1, QColor(255, 255, 255, a[2]))
    else:
        rim.setColorAt(0, QColor(0, 0, 0, 22))
        rim.setColorAt(0.5, QColor(0, 0, 0, 30))
        rim.setColorAt(1, QColor(0, 0, 0, 46))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(rim, 1))
    p.drawPath(shape)
    p.restore()


def _host(widget):
    """Camın arkasında görünen uygulama penceresi (alt menüde de ana pencere)."""
    w = widget.parentWidget()
    while w is not None and (isinstance(w, QMenu) or w.window().windowType() == Qt.WindowType.Popup):
        w = w.window().parentWidget()
    return w.window() if w is not None else QApplication.activeWindow()


class GlassMenu(QMenu):
    """Uygulamanın tüm menüleri; addMenu alt menüleri de cam yapar."""

    def __init__(self, *args):
        super().__init__(*args)
        self.setObjectName("GlassMenu")
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.FramelessWindowHint |
                            Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._back = None

    def addMenu(self, *args):
        if len(args) == 1 and isinstance(args[0], QMenu):
            return super().addMenu(args[0])
        sub = GlassMenu(args[-1], self)
        if len(args) == 2:
            sub.setIcon(args[0])
        super().addMenu(sub)
        return sub

    def showEvent(self, e):
        self._back = backdrop(_host(self), self.geometry())
        super().showEvent(e)

    def hideEvent(self, e):
        self._back = None
        super().hideEvent(e)

    def paintEvent(self, e):
        p = QPainter(self)
        paint(p, self.rect(), R_CARD, self._back)
        p.end()
        super().paintEvent(e)


class GlassFrame(QFrame):
    """Yüzen pencerenin (komut paleti) cam gövdesi. Yer belli olunca capture() çağrılır."""

    def __init__(self, parent=None, radius=12):
        super().__init__(parent)
        self.radius = radius
        self._back = None
        self._size = None

    def capture(self, host, rect):
        self._back = backdrop(host, rect)
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        back = self._back
        if back is not None and back.height() > self.height():     # liste kısalınca arka plan ezilmesin
            back = back.copy(0, 0, back.width(), self.height())
        paint(p, self.rect(), self.radius, back)
        p.end()


class GlassSwitch(QWidget):
    """Seçili düğmenin altında kayan düz gösterge (kabartma / parlama yok). Düğmeler (saydam zeminli) normal çocuk widget'lardır.
    track: arkada ince bir ray çizilsin mi (yatay sekme seçicisi) — yan panelde yok."""

    MS = 190

    def __init__(self, parent=None, track=True, radius=6):
        super().__init__(parent)
        self.track, self.radius = track, radius
        self._target = None
        self._rect = QRectF()
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(self.MS)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._step)

    def _step(self, v):
        self._rect = QRectF(v)
        self.update()

    def _goal(self):
        b = self._target
        return QRectF(QRect(b.mapTo(self, QPoint(0, 0)), b.size())) if b is not None else QRectF()

    def set_current(self, button, animate=True):
        """Göstergeyi düğmeye götürür. Düğme görünürlükleri yeni değiştiyse yerleşim önce tamamlanır."""
        if self.layout() is not None:
            self.layout().activate()
        self._target = button
        goal = self._goal()
        self._anim.stop()
        if animate and self.isVisible() and not self._rect.isEmpty() and goal != self._rect:
            self._anim.setStartValue(QRectF(self._rect))
            self._anim.setEndValue(goal)
            self._anim.start()
        else:
            self._step(goal)

    def _snap(self):
        if self._anim.state() == QVariantAnimation.State.Running:
            self._anim.setEndValue(self._goal())
        else:
            self._step(self._goal())

    def event(self, e):
        r = super().event(e)
        if e.type() in (QEvent.Type.Resize, QEvent.Type.LayoutRequest, QEvent.Type.Show):
            self._snap()
        return r

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.track:
            p.setPen(QPen(qcolor(color("divider")), 1))
            p.setBrush(QColor(255, 255, 255, 9) if is_dark() else QColor(0, 0, 0, 10))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), self.radius + 3, self.radius + 3)
        if not self._rect.isEmpty():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qcolor(color("selected")))
            p.drawRoundedRect(self._rect, self.radius, self.radius)
            if not self.track:                      # yan panel: Windows Ayarları gibi solda kısa vurgu çizgisi
                h = min(18.0, self._rect.height() / 2)
                p.setBrush(qcolor(color("text")))
                p.drawRoundedRect(QRectF(self._rect.left(), self._rect.center().y() - h / 2, 3, h), 1.5, 1.5)
        p.end()
