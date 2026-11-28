"""Fan eğrisi düzenleyici: noktaları sürükle (°C → %), BIOS'un otomatik eğrisi altta kesikli gri.
Çift tık boş yere nokta ekler, noktaya çift tık siler (en az 2 nokta). Sağ eksen değil, sade ızgara."""
from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QWidget

from ..theme import qcolor, theme
from ..vendors.fancurve import T_MAX, T_MIN, clean_points


class CurveEdit(QWidget):
    edited = pyqtSignal(list)

    def __init__(self, points, auto_curves=None, parent=None):
        super().__init__(parent)
        self.points = [list(p) for p in clean_points(points)]
        self.auto = [c for c in (auto_curves or []) if c]
        self.live = []                      # [(°C, %)] anlık fan noktaları
        self._drag = None
        self._hover = None
        self.setMinimumSize(360, 180)
        self.setMouseTracking(True)
        theme.bind(self, lambda w: w.update())

    def set_points(self, pts):
        self.points = [list(p) for p in clean_points(pts)]
        self.update()

    def set_live(self, live):
        self.live = [p for p in live if p and p[0]]
        self.update()

    # ---- koordinatlar
    def _plot(self):
        return QRectF(self.rect()).adjusted(36, 10, -12, -24)

    def _to_px(self, c, d):
        r = self._plot()
        return QPointF(r.left() + (c - T_MIN) / (T_MAX - T_MIN) * r.width(), r.bottom() - d / 100 * r.height())

    def _from_px(self, p):
        r = self._plot()
        c = T_MIN + (p.x() - r.left()) / max(1, r.width()) * (T_MAX - T_MIN)
        d = (r.bottom() - p.y()) / max(1, r.height()) * 100
        return int(round(c)), int(round(d / 5) * 5)

    def _hit(self, pos):
        for i, (c, d) in enumerate(self.points):
            q = self._to_px(c, d)
            if abs(q.x() - pos.x()) <= 8 and abs(q.y() - pos.y()) <= 8:
                return i
        return None

    # ---- çizim
    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self._plot()
        grid = qcolor("grid")
        txt = qcolor("text3")
        p.setPen(QPen(grid, 1))
        f = p.font()
        f.setPointSizeF(max(7.0, f.pointSizeF() - 1.5))
        p.setFont(f)
        for d in range(0, 101, 25):
            y = self._to_px(T_MIN, d).y()
            p.setPen(QPen(grid, 1))
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            p.setPen(txt)
            p.drawText(QRectF(0, y - 8, r.left() - 6, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       f"{d}%")
        for t_ in range(T_MIN, T_MAX + 1, 10):
            x = self._to_px(t_, 0).x()
            p.setPen(QPen(grid, 1))
            p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
            p.setPen(txt)
            p.drawText(QRectF(x - 20, r.bottom() + 4, 40, 16), Qt.AlignmentFlag.AlignCenter, f"{t_}°")
        # otomatik eğri(ler)
        pen = QPen(qcolor("text3"), 1.4, Qt.PenStyle.DashLine)
        for cur in self.auto:
            self._polyline(p, cur, pen)
        # kullanıcı eğrisi
        acc = qcolor("text")
        self._polyline(p, self.points, QPen(acc, 2.2))
        for i, (cc, d) in enumerate(self.points):
            q = self._to_px(cc, d)
            p.setPen(QPen(acc, 2))
            p.setBrush(qcolor("bg") if i != self._hover and i != self._drag else acc)
            p.drawEllipse(q, 5, 5)
            if i == self._hover or i == self._drag:
                p.setPen(acc)
                p.drawText(QRectF(q.x() - 40, q.y() - 24, 80, 16), Qt.AlignmentFlag.AlignCenter, f"{cc}° → {d}%")
        # anlık noktalar
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qcolor("text2"))
        for cc, d in self.live:
            if T_MIN <= cc <= T_MAX:
                q = self._to_px(cc, d)
                p.drawRect(QRectF(q.x() - 3, q.y() - 3, 6, 6))
        p.end()

    def _polyline(self, p, pts, pen):
        pts = sorted(pts)
        if not pts:
            return
        path = QPainterPath()
        path.moveTo(self._to_px(T_MIN, pts[0][1]))
        for cc, d in pts:
            path.lineTo(self._to_px(max(T_MIN, min(T_MAX, cc)), d))
        path.lineTo(self._to_px(T_MAX, pts[-1][1]))
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)

    # ---- fare
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag = self._hit(e.position())
            self.update()

    def mouseMoveEvent(self, e):
        if self._drag is None:
            h = self._hit(e.position())
            if h != self._hover:
                self._hover = h
                self.update()
            return
        cc, d = self._from_px(e.position())
        i = self._drag
        lo = self.points[i - 1][0] + 1 if i > 0 else T_MIN
        hi = self.points[i + 1][0] - 1 if i + 1 < len(self.points) else T_MAX
        dlo = self.points[i - 1][1] if i > 0 else 0
        dhi = self.points[i + 1][1] if i + 1 < len(self.points) else 100
        self.points[i] = [max(lo, min(hi, cc)), max(dlo, min(dhi, d))]
        self.update()

    def mouseReleaseEvent(self, _e):
        if self._drag is not None:
            self._drag = None
            self.points = [list(p) for p in clean_points(self.points)]
            self.update()
            self.edited.emit([list(p) for p in self.points])

    def mouseDoubleClickEvent(self, e):
        i = self._hit(e.position())
        if i is not None:
            if len(self.points) > 2:
                del self.points[i]
        elif len(self.points) < 8 and self._plot().contains(e.position()):
            cc, d = self._from_px(e.position())
            if all(cc != x for x, _ in self.points):
                self.points.append([cc, d])
        self.points = [list(p) for p in clean_points(self.points)]
        self._hover = None
        self.update()
        self.edited.emit([list(p) for p in self.points])

    def leaveEvent(self, _e):
        self._hover = None
        self.update()
