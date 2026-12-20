"""WinUtil ve Windows ayarları için vektörel (QPainter) marka ve özellik logoları.

Dış görsel dosyası gerektirmez; hem satır içi küçük simge (20x20) hem sağ açıklama kartı için büyük
logo (48x48) olarak keskin çizilir ve önbelleğe alınır. Mor/eflatun tonları kullanılmaz."""
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap

from .. import theme

_CACHE = {}


def clear_cache():
    _CACHE.clear()


def _rr(p, rect, r, fill=None, stroke=None, w=1.0):
    path = QPainterPath()
    path.addRoundedRect(rect, r, r)
    if fill is not None:
        p.fillPath(path, fill)
    if stroke is not None:
        p.setPen(QPen(stroke, w))
        p.drawPath(path)


def brand_pixmap(kind, size=24):
    """Verilen marka/özellik anahtarı için size×size QPixmap döndürür."""
    key = (kind or "windows", int(size), theme.is_dark())
    pm = _CACHE.get(key)
    if pm is not None:
        return pm

    dpr = 2
    px = size * dpr
    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(dpr, dpr)

    r = QRectF(1, 1, size - 2, size - 2)
    fn = _DRAWERS.get(kind, _draw_windows)
    fn(p, r, size)
    p.end()
    pm.setDevicePixelRatio(dpr)
    _CACHE[key] = pm
    return pm


def brand_icon(kind, size=20):
    return QIcon(brand_pixmap(kind, size))


# ------------------------------------------------------------------------------------------------ marka çizicileri
def _badge(p, r, bg, fg="#ffffff", text="", radius=0.26, bold=True, pt_scale=0.52):
    _rr(p, r, r.width() * radius, fill=QColor(bg))
    if text:
        f = QFont("Segoe UI")
        f.setPixelSize(max(8, int(r.width() * pt_scale)))
        f.setWeight(QFont.Weight.Bold if bold else QFont.Weight.DemiBold)
        p.setFont(f)
        p.setPen(QColor(fg))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, text)


def _draw_bing(p, r, s):
    # Bing: turkuaz-mavi rozet + stilize 'b'
    g = QLinearGradient(r.topLeft(), r.bottomRight())
    g.setColorAt(0.0, QColor("#00b4d8"))
    g.setColorAt(1.0, QColor("#0078d4"))
    _rr(p, r, s * 0.26, fill=g)
    path = QPainterPath()
    x, y, w, h = r.x(), r.y(), r.width(), r.height()
    path.moveTo(x + w * 0.32, y + h * 0.20)
    path.lineTo(x + w * 0.44, y + h * 0.26)
    path.lineTo(x + w * 0.44, y + h * 0.62)
    path.lineTo(x + w * 0.66, y + h * 0.50)
    path.lineTo(x + w * 0.54, y + h * 0.44)
    path.lineTo(x + w * 0.60, y + h * 0.36)
    path.lineTo(x + w * 0.74, y + h * 0.46)
    path.lineTo(x + w * 0.74, y + h * 0.58)
    path.lineTo(x + w * 0.42, y + h * 0.78)
    path.lineTo(x + w * 0.32, y + h * 0.72)
    path.closeSubpath()
    p.fillPath(path, QColor("#ffffff"))


def _draw_copilot(p, r, s):
    # Copilot / Windows AI: koyu zemin üstünde camgöbeği-mavi-yeşil kurdele (mor yok)
    _rr(p, r, s * 0.26, fill=QColor("#14212b"))
    x, y, w, h = r.x(), r.y(), r.width(), r.height()
    g1 = QLinearGradient(x, y, x + w, y + h)
    g1.setColorAt(0.0, QColor("#2ecc71"))
    g1.setColorAt(0.5, QColor("#1fc7b6"))
    g1.setColorAt(1.0, QColor("#3ea6ff"))
    _rr(p, QRectF(x + w * 0.18, y + h * 0.22, w * 0.36, h * 0.56), w * 0.16, fill=g1)
    g2 = QLinearGradient(x + w, y, x, y + h)
    g2.setColorAt(0.0, QColor("#ff8a1f"))
    g2.setColorAt(1.0, QColor("#3ea6ff"))
    _rr(p, QRectF(x + w * 0.46, y + h * 0.22, w * 0.36, h * 0.56), w * 0.16, fill=g2)
    # Orta kesit
    _rr(p, QRectF(x + w * 0.35, y + h * 0.36, w * 0.30, h * 0.28), w * 0.10, fill=QColor("#14212b"))


def _draw_xbox(p, r, s):
    # Xbox: yeşil daire + çapraz X yayları
    p.setBrush(QColor("#107c10"))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(r)
    pen = QPen(QColor("#ffffff"), max(1.6, s * 0.10), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    m = r.width() * 0.26
    p.drawLine(QPointF(r.left() + m, r.top() + m), QPointF(r.right() - m, r.bottom() - m))
    p.drawLine(QPointF(r.right() - m, r.top() + m), QPointF(r.left() + m, r.bottom() - m))


def _draw_edge(p, r, s):
    # Edge: mavi-yeşil dalga dairesi
    g = QLinearGradient(r.topLeft(), r.bottomRight())
    g.setColorAt(0.0, QColor("#2ecc71"))
    g.setColorAt(0.5, QColor("#00a4ef"))
    g.setColorAt(1.0, QColor("#005a9e"))
    p.setBrush(g)
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(r)
    f = QFont("Segoe UI")
    f.setPixelSize(max(9, int(s * 0.62)))
    f.setWeight(QFont.Weight.Bold)
    p.setFont(f)
    p.setPen(QColor("#ffffff"))
    p.drawText(r.adjusted(0, -1, 0, 0), Qt.AlignmentFlag.AlignCenter, "e")


def _draw_brave(p, r, s):
    # Brave: turuncu kalkan + B
    _badge(p, r, "#fb542b", "#ffffff", "B", radius=0.28, pt_scale=0.56)


def _draw_onedrive(p, r, s):
    # OneDrive: mavi zemin + beyaz çift bulut
    _rr(p, r, s * 0.26, fill=QColor("#0078d4"))
    x, y, w, h = r.x(), r.y(), r.width(), r.height()
    p.setBrush(QColor("#ffffff"))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(QRectF(x + w * 0.16, y + h * 0.42, w * 0.34, h * 0.30))
    p.drawEllipse(QRectF(x + w * 0.34, y + h * 0.28, w * 0.38, h * 0.38))
    p.drawEllipse(QRectF(x + w * 0.56, y + h * 0.44, w * 0.28, h * 0.28))
    p.drawRect(QRectF(x + w * 0.26, y + h * 0.54, w * 0.48, h * 0.18))


def _draw_store(p, r, s):
    # Microsoft Store: çanta + 4 kare
    _rr(p, r, s * 0.24, fill=QColor("#0078d4"))
    x, y, w, h = r.x(), r.y(), r.width(), r.height()
    p.setPen(QPen(QColor("#ffffff"), max(1.2, s * 0.06)))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawArc(QRectF(x + w * 0.34, y + h * 0.14, w * 0.32, h * 0.24), 0, 180 * 16)
    cw = w * 0.18
    gap = w * 0.05
    sx = x + (w - (cw * 2 + gap)) / 2
    sy = y + h * 0.40
    cols = ("#f25022", "#7fba00", "#00a4ef", "#ffb900")
    for idx, col in enumerate(cols):
        cx = sx + (idx % 2) * (cw + gap)
        cy = sy + (idx // 2) * (cw + gap)
        p.fillRect(QRectF(cx, cy, cw, cw), QColor(col))


def _draw_outlook(p, r, s):
    _badge(p, r, "#0078d4", "#ffffff", "O", radius=0.24, pt_scale=0.56)


def _draw_adobe(p, r, s):
    _badge(p, r, "#d92027", "#ffffff", "A", radius=0.24, pt_scale=0.56)


def _draw_razer(p, r, s):
    _badge(p, r, "#111111", "#44d62c", "R", radius=0.26, pt_scale=0.56)
    _rr(p, r, s * 0.26, stroke=QColor("#44d62c"), w=max(1.0, s * 0.05))


def _draw_logitech(p, r, s):
    _badge(p, r, "#0099d8", "#ffffff", "G", radius=0.26, pt_scale=0.56)


def _draw_teams(p, r, s):
    _badge(p, r, "#2b6cb0", "#ffffff", "T", radius=0.24, pt_scale=0.54)


def _draw_windows(p, r, s):
    _rr(p, r, s * 0.24, fill=QColor("#1e293b"))
    x, y, w, h = r.x(), r.y(), r.width(), r.height()
    cw = w * 0.26
    gap = w * 0.06
    sx = x + (w - (cw * 2 + gap)) / 2
    sy = y + (h - (cw * 2 + gap)) / 2
    for idx in range(4):
        p.fillRect(QRectF(sx + (idx % 2) * (cw + gap), sy + (idx // 2) * (cw + gap), cw, cw), QColor("#3ea6ff"))


def _draw_explorer(p, r, s):
    _rr(p, r, s * 0.24, fill=QColor("#272727"))
    x, y, w, h = r.x(), r.y(), r.width(), r.height()
    _rr(p, QRectF(x + w * 0.16, y + h * 0.26, w * 0.30, h * 0.16), 2, fill=QColor("#e6a82e"))
    _rr(p, QRectF(x + w * 0.16, y + h * 0.34, w * 0.68, h * 0.44), 3, fill=QColor("#f5c242"))


def _draw_telemetry(p, r, s):
    # Gizlilik / Telemetri: koyu gri kalkan + göz/çizgi
    _rr(p, r, s * 0.26, fill=QColor("#2c2c2c"), stroke=QColor("#717171"), w=1.0)
    x, y, w, h = r.x(), r.y(), r.width(), r.height()
    p.setPen(QPen(QColor("#e5e5e5"), max(1.3, s * 0.07)))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QRectF(x + w * 0.22, y + h * 0.34, w * 0.56, h * 0.32))
    p.setBrush(QColor("#e5e5e5"))
    p.drawEllipse(QRectF(x + w * 0.42, y + h * 0.42, w * 0.16, h * 0.16))
    p.drawLine(QPointF(x + w * 0.24, y + h * 0.76), QPointF(x + w * 0.76, y + h * 0.24))


def _draw_shield(p, r, s):
    _rr(p, r, s * 0.26, fill=QColor("#272727"), stroke=QColor("#888888"), w=1.0)
    x, y, w, h = r.x(), r.y(), r.width(), r.height()
    path = QPainterPath()
    path.moveTo(x + w * 0.50, y + h * 0.18)
    path.lineTo(x + w * 0.78, y + h * 0.30)
    path.lineTo(x + w * 0.74, y + h * 0.60)
    path.lineTo(x + w * 0.50, y + h * 0.82)
    path.lineTo(x + w * 0.26, y + h * 0.60)
    path.lineTo(x + w * 0.22, y + h * 0.30)
    path.closeSubpath()
    p.fillPath(path, QColor("#d4d4d4"))


def _draw_disk(p, r, s):
    _rr(p, r, s * 0.24, fill=QColor("#272727"), stroke=QColor("#717171"), w=1.0)
    x, y, w, h = r.x(), r.y(), r.width(), r.height()
    _rr(p, QRectF(x + w * 0.18, y + h * 0.30, w * 0.64, h * 0.40), 3, fill=QColor("#c4c4c4"))
    p.fillRect(QRectF(x + w * 0.24, y + h * 0.52, w * 0.36, h * 0.08), QColor("#272727"))
    p.setBrush(QColor("#2ecc71"))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(QRectF(x + w * 0.68, y + h * 0.50, w * 0.10, h * 0.10))


def _draw_network(p, r, s):
    _rr(p, r, s * 0.26, fill=QColor("#272727"), stroke=QColor("#717171"), w=1.0)
    x, y, w, h = r.x(), r.y(), r.width(), r.height()
    p.setPen(QPen(QColor("#d4d4d4"), max(1.2, s * 0.06)))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QRectF(x + w * 0.22, y + h * 0.22, w * 0.56, h * 0.56))
    p.drawEllipse(QRectF(x + w * 0.36, y + h * 0.22, w * 0.28, h * 0.56))
    p.drawLine(QPointF(x + w * 0.22, y + h * 0.50), QPointF(x + w * 0.78, y + h * 0.50))


def _draw_perf(p, r, s):
    _rr(p, r, s * 0.26, fill=QColor("#272727"), stroke=QColor("#717171"), w=1.0)
    x, y, w, h = r.x(), r.y(), r.width(), r.height()
    p.setPen(QPen(QColor("#d4d4d4"), max(1.5, s * 0.08), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawArc(QRectF(x + w * 0.20, y + h * 0.24, w * 0.60, h * 0.60), 0, 180 * 16)
    p.drawLine(QPointF(x + w * 0.50, y + h * 0.56), QPointF(x + w * 0.70, y + h * 0.34))


def _draw_power(p, r, s):
    _rr(p, r, s * 0.26, fill=QColor("#272727"), stroke=QColor("#717171"), w=1.0)
    x, y, w, h = r.x(), r.y(), r.width(), r.height()
    p.setPen(QPen(QColor("#e5e5e5"), max(1.5, s * 0.08), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawArc(QRectF(x + w * 0.24, y + h * 0.26, w * 0.52, h * 0.52), 125 * 16, 290 * 16)
    p.drawLine(QPointF(x + w * 0.50, y + h * 0.18), QPointF(x + w * 0.50, y + h * 0.46))


def _draw_clock(p, r, s):
    _rr(p, r, s * 0.26, fill=QColor("#272727"), stroke=QColor("#717171"), w=1.0)
    x, y, w, h = r.x(), r.y(), r.width(), r.height()
    p.setPen(QPen(QColor("#e5e5e5"), max(1.3, s * 0.07), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawEllipse(QRectF(x + w * 0.22, y + h * 0.22, w * 0.56, h * 0.56))
    p.drawLine(QPointF(x + w * 0.50, y + h * 0.50), QPointF(x + w * 0.50, y + h * 0.32))
    p.drawLine(QPointF(x + w * 0.50, y + h * 0.50), QPointF(x + w * 0.66, y + h * 0.54))


def _draw_bell(p, r, s):
    _badge(p, r, "#272727", "#e5e5e5", "!", radius=0.26, pt_scale=0.56)
    _rr(p, r, s * 0.26, stroke=QColor("#717171"), w=1.0)


def _draw_taskbar(p, r, s):
    _rr(p, r, s * 0.24, fill=QColor("#272727"), stroke=QColor("#717171"), w=1.0)
    x, y, w, h = r.x(), r.y(), r.width(), r.height()
    _rr(p, QRectF(x + w * 0.14, y + h * 0.56, w * 0.72, h * 0.24), 2, fill=QColor("#c4c4c4"))


def _draw_shortcut(p, r, s):
    _rr(p, r, s * 0.24, fill=QColor("#272727"), stroke=QColor("#717171"), w=1.0)
    x, y, w, h = r.x(), r.y(), r.width(), r.height()
    p.setPen(QPen(QColor("#f1f1f1"), max(1.6, s * 0.09), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(x + w * 0.28, y + h * 0.72), QPointF(x + w * 0.72, y + h * 0.28))
    p.drawLine(QPointF(x + w * 0.44, y + h * 0.28), QPointF(x + w * 0.72, y + h * 0.28))
    p.drawLine(QPointF(x + w * 0.72, y + h * 0.28), QPointF(x + w * 0.72, y + h * 0.56))


def _draw_mouse(p, r, s):
    _rr(p, r, s * 0.26, fill=QColor("#272727"), stroke=QColor("#717171"), w=1.0)
    x, y, w, h = r.x(), r.y(), r.width(), r.height()
    _rr(p, QRectF(x + w * 0.30, y + h * 0.18, w * 0.40, h * 0.64), w * 0.20, stroke=QColor("#e5e5e5"), w=1.4)
    p.setPen(QPen(QColor("#e5e5e5"), 1.4))
    p.drawLine(QPointF(x + w * 0.50, y + h * 0.28), QPointF(x + w * 0.50, y + h * 0.42))


def _draw_keyboard(p, r, s):
    _rr(p, r, s * 0.24, fill=QColor("#272727"), stroke=QColor("#717171"), w=1.0)
    x, y, w, h = r.x(), r.y(), r.width(), r.height()
    _rr(p, QRectF(x + w * 0.16, y + h * 0.28, w * 0.68, h * 0.44), 3, stroke=QColor("#e5e5e5"), w=1.2)
    for i in range(4):
        p.fillRect(QRectF(x + w * (0.24 + i * 0.14), y + h * 0.38, w * 0.09, h * 0.09), QColor("#d4d4d4"))
    p.fillRect(QRectF(x + w * 0.30, y + h * 0.54, w * 0.40, h * 0.08), QColor("#d4d4d4"))


def _draw_battery(p, r, s):
    _rr(p, r, s * 0.24, fill=QColor("#272727"), stroke=QColor("#717171"), w=1.0)
    x, y, w, h = r.x(), r.y(), r.width(), r.height()
    _rr(p, QRectF(x + w * 0.18, y + h * 0.34, w * 0.56, h * 0.32), 2, stroke=QColor("#e5e5e5"), w=1.2)
    p.fillRect(QRectF(x + w * 0.24, y + h * 0.40, w * 0.36, h * 0.20), QColor("#2ecc71"))
    p.fillRect(QRectF(x + w * 0.76, y + h * 0.43, w * 0.08, h * 0.14), QColor("#e5e5e5"))


_DRAWERS = {
    "bing": _draw_bing,
    "copilot": _draw_copilot,
    "xbox": _draw_xbox,
    "edge": _draw_edge,
    "brave": _draw_brave,
    "onedrive": _draw_onedrive,
    "store": _draw_store,
    "outlook": _draw_outlook,
    "adobe": _draw_adobe,
    "razer": _draw_razer,
    "logitech": _draw_logitech,
    "teams": _draw_teams,
    "windows": _draw_windows,
    "explorer": _draw_explorer,
    "telemetry": _draw_telemetry,
    "shield": _draw_shield,
    "disk": _draw_disk,
    "network": _draw_network,
    "perf": _draw_perf,
    "power": _draw_power,
    "clock": _draw_clock,
    "bell": _draw_bell,
    "taskbar": _draw_taskbar,
    "shortcut": _draw_shortcut,
    "mouse": _draw_mouse,
    "keyboard": _draw_keyboard,
    "battery": _draw_battery,
}


def appx_brand(pkg_name):
    """Bir Microsoft Store paket adından uygun marka logosunu tahmin eder."""
    n = (pkg_name or "").lower()
    if "xbox" in n or "gaming" in n:
        return "xbox"
    if "bing" in n or "news" in n or "weather" in n:
        return "bing"
    if "copilot" in n or "cortana" in n:
        return "copilot"
    if "edge" in n:
        return "edge"
    if "outlook" in n or "mail" in n:
        return "outlook"
    if "onedrive" in n or "skydrive" in n:
        return "onedrive"
    if "store" in n:
        return "store"
    if "teams" in n or "skype" in n:
        return "teams"
    if "adobe" in n:
        return "adobe"
    return "windows"
