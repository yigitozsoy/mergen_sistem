"""Küçük 3B motor (QPainter): düşük poligonlu sahneler için düz gölgelendirme, arka yüz ayıklama, ressam algoritması.

Neden OpenGL / Qt3D değil: ek paket ve sürücü bağımlılığı istemez, offscreen testte ve `grab()` ile ekran
görüntüsünde de çizer. Sahne birkaç bin yüzü geçmez; projeksiyon yalnızca kamera / veri / boyut değişince yapılır.

Koordinatlar (cm): x sağ, y yukarı, z izleyiciye doğru (masanın önü +z). Yüz köşeleri dışarıdan bakınca saat yönünün
tersine sıralanır (normal dışarı bakar)."""
import math

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PyQt6.QtWidgets import QToolTip, QWidget


# ---------------------------------------------------------------- vektör yardımcıları
def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def mul(a, k):
    return (a[0] * k, a[1] * k, a[2] * k)


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def norm(a):
    n = math.sqrt(dot(a, a))
    return (a[0] / n, a[1] / n, a[2] / n) if n > 1e-12 else (0.0, 0.0, 0.0)


def newell(pts):
    """Çokgenin (düzlemsel olmasa da sağlam) normali."""
    nx = ny = nz = 0.0
    for i, a in enumerate(pts):
        b = pts[(i + 1) % len(pts)]
        nx += (a[1] - b[1]) * (a[2] + b[2])
        ny += (a[2] - b[2]) * (a[0] + b[0])
        nz += (a[0] - b[0]) * (a[1] + b[1])
    return norm((nx, ny, nz))


def centroid(pts):
    n = len(pts)
    return (sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n, sum(p[2] for p in pts) / n)


def rot_y(p, ang):
    c, s = math.cos(ang), math.sin(ang)
    return (p[0] * c + p[2] * s, p[1], -p[0] * s + p[2] * c)


def rot_x(p, ang):
    c, s = math.cos(ang), math.sin(ang)
    return (p[0], p[1] * c - p[2] * s, p[1] * s + p[2] * c)


def rot_z(p, ang):
    c, s = math.cos(ang), math.sin(ang)
    return (p[0] * c - p[1] * s, p[0] * s + p[1] * c, p[2])


def signed_area_xz(poly):
    """xz düzlemindeki çokgenin işaretli alanı; > 0 ise üst yüz (+y) normaliyle aynı yönde sıralı."""
    s = 0.0
    for i, a in enumerate(poly):
        b = poly[(i + 1) % len(poly)]
        s += a[1] * b[0] - a[0] * b[1]
    return s / 2


# ---------------------------------------------------------------- ağ (mesh)
class Face:
    __slots__ = ("idx", "role", "pick", "text", "double", "normal", "decal", "alpha", "zorder")

    def __init__(self, idx, role, pick=None, text=None, double=False, decal=False, alpha=1.0):
        self.idx = idx
        self.role = role            # tema rolü ("body", "dark", "screen"…) ya da "#rrggbb"
        self.pick = pick            # tıklanınca seçilen parça (None = modelin kendisi)
        self.text = text            # yüzün üstüne yazılacak kısa yazı (marka çıkartması)
        self.double = double        # iki yüzlü (ayıklanmaz): ince levhalar, kablolar
        self.decal = decal          # yüzeye yapışık çıkartma: modelin diğer yüzlerinden sonra çizilir
        self.alpha = alpha          # < 1: cam (kasa yan kapağı, 3B yazıcı kapısı) — içi görünür
        self.zorder = 0             # model içi çizim katmanı (küçük önce): kabuk içi < iç parça < kabuk dışı < cam
        self.normal = None


class Mesh:
    def __init__(self):
        self.v = []
        self.f = []

    # -- temel
    def face(self, pts, role, pick=None, text=None, hint=None, double=False, decal=False, alpha=1.0):
        """pts dünya noktaları; hint verilirse normal ondan uzağa bakacak şekilde çevrilir."""
        if hint is not None:
            n = newell(pts)
            if dot(n, sub(centroid(pts), hint)) < 0:
                pts = list(reversed(pts))
        base = len(self.v)
        self.v.extend(pts)
        self.f.append(Face(list(range(base, base + len(pts))), role, pick, text, double, decal, alpha))
        return self

    def merge(self, other):
        base = len(self.v)
        self.v.extend(other.v)
        for f in other.f:
            nf = Face([i + base for i in f.idx], f.role, f.pick, f.text, f.double, f.decal, f.alpha)
            nf.zorder = f.zorder
            self.f.append(nf)
        return self

    def map(self, fn):
        self.v = [fn(p) for p in self.v]
        return self

    def move(self, dx=0.0, dy=0.0, dz=0.0):
        return self.map(lambda p: (p[0] + dx, p[1] + dy, p[2] + dz))

    def turn_y(self, deg):
        a = math.radians(deg)
        return self.map(lambda p: rot_y(p, a))

    def turn_x(self, deg):
        a = math.radians(deg)
        return self.map(lambda p: rot_x(p, a))

    def turn_z(self, deg):
        a = math.radians(deg)
        return self.map(lambda p: rot_z(p, a))

    def scale(self, k):
        return self.map(lambda p: (p[0] * k, p[1] * k, p[2] * k))

    def set_zorder(self, z):
        for f in self.f:
            f.zorder = z
        return self

    def set_pick(self, pick):
        for f in self.f:
            if f.pick is None:
                f.pick = pick
        return self

    def compute_normals(self):
        for f in self.f:
            f.normal = newell([self.v[i] for i in f.idx])
        return self

    def bounds(self):
        if not self.v:
            return (0, 0, 0), (0, 0, 0)
        xs, ys, zs = zip(*self.v)
        return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))


# ---------------------------------------------------------------- ilkel üreticiler
def extrude(poly, y0, y1, role, top=None, bottom=None, pick=None, top_text=None):
    """xz düzlemindeki çokgeni (liste [(x, z)…]) y0'dan y1'e uzat. Yan, üst ve alt yüzler."""
    if signed_area_xz(poly) < 0:
        poly = list(reversed(poly))
    m = Mesh()
    n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        m.face([(a[0], y0, a[1]), (b[0], y0, b[1]), (b[0], y1, b[1]), (a[0], y1, a[1])], role, pick)
    m.face([(x, y1, z) for x, z in poly], top or role, pick, top_text)
    m.face([(x, y0, z) for x, z in reversed(poly)], bottom or role, pick)
    return m


def rect(x0, z0, x1, z1):
    return [(x0, z0), (x0, z1), (x1, z1), (x1, z0)]


def rounded_rect(x0, z0, x1, z1, r, seg=3):
    """Köşeleri yuvarlatılmış dikdörtgen (seg = köşe başına parça)."""
    r = max(0.0, min(r, (x1 - x0) / 2, (z1 - z0) / 2))
    if r <= 0 or seg <= 0:
        return rect(x0, z0, x1, z1)
    out = []
    for cx, cz, a0 in ((x1 - r, z1 - r, 0), (x0 + r, z1 - r, 90), (x0 + r, z0 + r, 180), (x1 - r, z0 + r, 270)):
        for k in range(seg + 1):
            a = math.radians(a0 + 90 * k / seg)
            out.append((cx + r * math.cos(a), cz + r * math.sin(a)))
    return out


def ellipse(cx, cz, rx, rz, seg=16):
    return [(cx + rx * math.cos(2 * math.pi * k / seg), cz + rz * math.sin(2 * math.pi * k / seg)) for k in range(seg)]


def box(x0, y0, z0, x1, y1, z1, role, top=None, pick=None, top_text=None, front=None):
    m = extrude(rect(x0, z0, x1, z1), y0, y1, role, top, pick=pick, top_text=top_text)
    if front:                            # ön (+z) yüzün rolü
        for f in m.f:
            if all(abs(m.v[i][2] - z1) < 1e-9 for i in f.idx):
                f.role = front
    return m


def rbox(x0, y0, z0, x1, y1, z1, r, role, top=None, pick=None, seg=2, top_text=None):
    """Köşeleri yuvarlak (üstten bakınca) kutu."""
    return extrude(rounded_rect(x0, z0, x1, z1, r, seg), y0, y1, role, top, pick=pick, top_text=top_text)


def cylinder(cx, cz, r, y0, y1, role, seg=16, top=None, pick=None, rz=None):
    return extrude(ellipse(cx, cz, r, rz or r, seg), y0, y1, role, top, pick=pick)


def loft(rings, role, top=None, pick=None, cap_bottom=True):
    """rings: [(y, [(x, z)…])…] aşağıdan yukarı, hepsinde aynı nokta sayısı. Kubbe / fare / kumanda gövdesi."""
    m = Mesh()
    rings = [(y, (pts if signed_area_xz(pts) > 0 else list(reversed(pts)))) for y, pts in rings]
    n = len(rings[0][1])
    for (ya, pa), (yb, pb) in zip(rings, rings[1:]):
        for i in range(n):
            j = (i + 1) % n
            m.face([(pa[i][0], ya, pa[i][1]), (pa[j][0], ya, pa[j][1]), (pb[j][0], yb, pb[j][1]),
                    (pb[i][0], yb, pb[i][1])], role, pick)
    yt, pt = rings[-1]
    m.face([(x, yt, z) for x, z in pt], top or role, pick)
    if cap_bottom:
        y0, p0 = rings[0]
        m.face([(x, y0, z) for x, z in reversed(p0)], role, pick)
    return m


def tube(path, r, role, sides=5, pick=None, caps=True):
    """Yol boyunca borulu kesit (kulaklık bandı, kablo). path: dünya noktaları."""
    m = Mesh()
    if len(path) < 2:
        return m
    rings = []
    up_ref = (0.0, 1.0, 0.0)
    for i, p in enumerate(path):
        a = path[max(0, i - 1)]
        b = path[min(len(path) - 1, i + 1)]
        tng = norm(sub(b, a))
        ref = up_ref if abs(dot(tng, up_ref)) < 0.95 else (1.0, 0.0, 0.0)
        u = norm(cross(tng, ref))
        w = cross(tng, u)
        rings.append([add(p, add(mul(u, r * math.cos(2 * math.pi * k / sides)),
                                 mul(w, r * math.sin(2 * math.pi * k / sides)))) for k in range(sides)])
    for i in range(len(path) - 1):
        c = mul(add(path[i], path[i + 1]), 0.5)
        ra, rb = rings[i], rings[i + 1]
        for k in range(sides):
            j = (k + 1) % sides
            m.face([ra[k], ra[j], rb[j], rb[k]], role, pick, hint=c)
    if caps:
        m.face(list(rings[0]), role, pick, hint=path[1])
        m.face(list(rings[-1]), role, pick, hint=path[-2])
    return m


def arc(center, radius, a0, a1, plane="xy", seg=12):
    """Yay noktaları (derece). plane "xy": x-y düzleminde, "zy": z-y düzleminde."""
    pts = []
    for k in range(seg + 1):
        a = math.radians(a0 + (a1 - a0) * k / seg)
        if plane == "xy":
            pts.append((center[0] + radius * math.cos(a), center[1] + radius * math.sin(a), center[2]))
        else:
            pts.append((center[0], center[1] + radius * math.sin(a), center[2] + radius * math.cos(a)))
    return pts


def quad_bezier(a, c, b, seg=10):
    out = []
    for k in range(seg + 1):
        s = k / seg
        out.append(add(add(mul(a, (1 - s) ** 2), mul(c, 2 * s * (1 - s))), mul(b, s * s)))
    return out


def decal(x0, z0, x1, z1, y, color, text=None, pick=None, alpha=1.0):
    """Yatay yüzeye yapışık ince çıkartma (marka rozeti / durum ışığı)."""
    m = Mesh()
    m.face([(x0, y, z0), (x0, y, z1), (x1, y, z1), (x1, y, z0)], color, pick, text, decal=True, alpha=alpha)
    return m


def decal_front(x0, y0, x1, y1, z, color, text=None, pick=None, alpha=1.0):
    """Öne (+z) bakan dikey yüzeye yapışık çıkartma."""
    m = Mesh()
    m.face([(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)], color, pick, text, decal=True, alpha=alpha)
    return m


# ---------------------------------------------------------------- kamera
class Camera:
    FOV = 38.0

    def __init__(self):
        self.yaw = 0.0               # derece; 0 = önden
        self.pitch = 34.0            # derece; aşağı bakış
        self.dist = 200.0
        self.zoom = 1.0
        self.target = (0.0, 10.0, 0.0)
        self.yaw_lim = (-40.0, 40.0)
        self.pitch_lim = (20.0, 60.0)
        self.zoom_lim = (0.55, 1.8)
        self.shift = (0.0, 0.0)       # ekranda ortalama kayması (px)

    def clamp(self):
        self.yaw = max(self.yaw_lim[0], min(self.yaw_lim[1], self.yaw))
        self.pitch = max(self.pitch_lim[0], min(self.pitch_lim[1], self.pitch))
        self.zoom = max(self.zoom_lim[0], min(self.zoom_lim[1], self.zoom))

    def basis(self):
        y, p = math.radians(self.yaw), math.radians(self.pitch)
        d = self.dist / self.zoom
        eye = add(self.target, (d * math.cos(p) * math.sin(y), d * math.sin(p), d * math.cos(p) * math.cos(y)))
        fwd = norm(sub(self.target, eye))
        right = norm(cross(fwd, (0.0, 1.0, 0.0)))
        up = cross(right, fwd)
        return eye, right, up, fwd

    def focal(self, h):
        return (h / 2) / math.tan(math.radians(self.FOV) / 2)


class Projector:
    """Kameranın o anki durumuyla dünya → ekran dönüşümü."""

    def __init__(self, cam, w, h):
        self.eye, self.right, self.up, self.fwd = cam.basis()
        self.f = cam.focal(h)
        self.cx, self.cy = w / 2 + cam.shift[0], h / 2 + cam.shift[1]

    def depth(self, p):
        return dot(sub(p, self.eye), self.fwd)

    def __call__(self, p):
        v = sub(p, self.eye)
        z = dot(v, self.fwd)
        if z < 1.0:
            z = 1.0
        return QPointF(self.cx + self.f * dot(v, self.right) / z, self.cy - self.f * dot(v, self.up) / z), z


# ---------------------------------------------------------------- model + renk
class Model:
    """Sahnedeki bir nesne: ağ + kimlik + etiket. ghost = yarı saydam (bağlı değil).
    layer: 0 zemin (masa, sehpa — önce çizilir), 1 zemine yatan (kablolar), 2 nesneler (model model sıralanır)."""

    def __init__(self, ident, mesh, pick=None, label=None, sub=None, ghost=False, selectable=True, anchor=None,
                 layer=2):
        self.id = ident
        self.layer = layer
        self.mesh = mesh.compute_normals()
        self.pick = pick if pick is not None else ident
        self.label = label
        self.sub = sub
        self.ghost = ghost
        self.selectable = selectable
        lo, hi = mesh.bounds()
        self.lo, self.hi = lo, hi
        self.anchor = anchor or ((lo[0] + hi[0]) / 2, hi[1] + 3, (lo[2] + hi[2]) / 2)


def mix(a, b, k):
    a, b = QColor(a), QColor(b)
    return QColor(round(a.red() + (b.red() - a.red()) * k), round(a.green() + (b.green() - a.green()) * k),
                  round(a.blue() + (b.blue() - a.blue()) * k))


def default_palette():
    """Tema rollerinden sahne renkleri (gri tonları; renk yalnızca çıkartma ve durum ışıklarında)."""
    from ..theme import color, is_dark
    dark = is_dark()
    bg, card, surf, t1, t2, t3 = (color(k) for k in ("bg", "card", "surface", "text", "text2", "text3"))
    if dark:
        return {"bg": QColor(bg), "desk": mix(card, surf, 0.35), "body": mix(surf, t3, 0.38),
                "light": mix(surf, t2, 0.55), "dark": mix(card, bg, 0.25), "key": mix(surf, t3, 0.18),
                "screen": mix(card, surf, 0.55), "glass": mix(bg, surf, 0.55), "metal": mix(surf, t2, 0.45),
                "cable": mix(surf, t2, 0.45), "leg": mix(card, bg, 0.4), "edge": QColor(color("divider")),
                "text": QColor(t1), "text2": QColor(t2), "text3": QColor(t3), "card": QColor(card), "dark_theme": True}
    return {"bg": QColor(bg), "desk": mix(surf, t3, 0.12), "body": QColor(card), "light": mix(card, surf, 0.5),
            "dark": mix(t3, t2, 0.45), "key": mix(surf, card, 0.3), "screen": mix(t2, t1, 0.55),
            "glass": mix(t3, t2, 0.35), "metal": mix(surf, t3, 0.5), "cable": mix(t3, t2, 0.3),
            "leg": mix(surf, t3, 0.35), "edge": QColor(color("divider")), "text": QColor(t1), "text2": QColor(t2),
            "text3": QColor(t3), "card": QColor(card), "dark_theme": False}


LIGHT = norm((-0.45, 1.0, 0.65))


def shade(base, n, dark_theme):
    k = max(0.0, dot(n, LIGHT))
    if dark_theme:
        f = 0.58 + 0.62 * k
    else:
        f = 0.74 + 0.30 * k
    return QColor(min(255, round(base.red() * f)), min(255, round(base.green() * f)), min(255, round(base.blue() * f)))


def convex_hull(pts):
    pts = sorted(set((round(p.x(), 1), round(p.y(), 1)) for p in pts))
    if len(pts) < 3:
        return pts

    def cr(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cr(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cr(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


class _Hot:
    """overlay'deki 2B tıklanabilir alan (hit() sonucu modelle aynı biçimde)."""

    def __init__(self, ident, pick, tip=None):
        self.id, self.pick, self.label, self.selectable, self.ghost = ident, pick, tip, True, False


# ---------------------------------------------------------------- görünüm
class Scene3D(QWidget):
    """Döndürülebilir, tıklanabilir 3B sahne. Sürükle = döndür, tekerlek = yakınlaş, çift tık = sıfırla.

    model_clicked(model_id, pick) yayar; pick modelin ya da tıklanan parçanın (Face.pick) verisidir.
    overlay(painter, projector) ek 2B çizimler (kablosuz yaylar…) için alt sınıfta ezilebilir; orada
    add_hot(rect, ident, pick, tip) ile tıklanabilir 2B alan eklenir."""
    model_clicked = pyqtSignal(object, object)
    model_context = pyqtSignal(object, object, object)     # model_id, pick, global QPoint

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cam = Camera()
        self.home = (0.0, 34.0, 1.0)
        self.margin = (24, 40, 14)
        self.show_labels = True    # sığdırırken yatay / dikey boşluk, etiketler için aşağı kaydırma (px)
        self.models = []
        self.palette = None
        self.selected = None
        self.hover = None
        self._frame = None            # [(QPolygonF, QColor, opaklık, model, face, derinlik)]
        self._labels = []             # [(QRectF, model)]
        self._hot = []                # overlay'in tıklanabilir alanları [(QRectF, _Hot)]
        self._drag = None
        self.setMouseTracking(True)
        self.setMinimumSize(640, 480)

    # ---- veri
    def set_models(self, models):
        self.models = models
        if self.selected is not None and not any(m.id == self.selected for m in models):
            self.selected = None
        self.fit()
        self.invalidate()

    def fit(self):
        """Kamerayı sahneye sığdır: varsayılan açıdan izdüşümün kapladığı alanı ölçüp uzaklığı ve ekran kaymasını
        ayarlar (yalnızca veri / boyut değişince; döndürürken yakınlık sabit kalır)."""
        if not self.models or self.width() < 10 or self.height() < 10:
            return
        lo = [min(m.lo[i] for m in self.models) for i in range(3)]
        hi = [max(m.hi[i] for m in self.models) for i in range(3)]
        self.cam.target = ((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2)
        self.cam.dist = max(hi[0] - lo[0], hi[2] - lo[2], 50) * 1.6
        keep = (self.cam.yaw, self.cam.pitch, self.cam.zoom)
        self.cam.yaw, self.cam.pitch, self.cam.zoom = self.home
        self.cam.shift = (0.0, 0.0)
        corners = [(x, y, z) for m in self.models for x in (m.lo[0], m.hi[0]) for y in (m.lo[1], m.hi[1])
                   for z in (m.lo[2], m.hi[2])]
        w, h = self.width(), self.height()
        for _ in range(3):
            pr = self.projector()
            pts = [pr(c)[0] for c in corners]
            bw = max(q.x() for q in pts) - min(q.x() for q in pts)
            bh = max(q.y() for q in pts) - min(q.y() for q in pts)
            k = min((w - 2 * self.margin[0]) / max(1, bw), (h - 2 * self.margin[1]) / max(1, bh))
            self.cam.dist /= k
        pr = self.projector()
        pts = [pr(c)[0] for c in corners]
        cx = (max(q.x() for q in pts) + min(q.x() for q in pts)) / 2
        cy = (max(q.y() for q in pts) + min(q.y() for q in pts)) / 2
        self.cam.shift = (w / 2 - cx, h / 2 - cy + self.margin[2])
        self.cam.yaw, self.cam.pitch, self.cam.zoom = keep

    def restyle(self):
        self.palette = None
        self.invalidate()

    def invalidate(self):
        self._frame = None
        self.update()

    def reset_view(self):
        self.cam.yaw, self.cam.pitch, self.cam.zoom = self.home
        self.invalidate()

    def select(self, ident):
        self.selected = ident
        self.update()

    def resizeEvent(self, e):
        self.fit()
        self.invalidate()
        super().resizeEvent(e)

    # ---- projeksiyon (önbellekli)
    def projector(self):
        return Projector(self.cam, self.width(), self.height())

    def build_frame(self):
        """Görünür yüzlerin çizim sırası. Ressam algoritması büyük yüzlerde (masa üstü) yanılır; bu yüzden zemin
        önce, sonra kablolar, sonra nesneler model model (uzaktan yakına) ve her modelde çıkartmalar en son."""
        if self.palette is None:
            self.palette = default_palette()
        pal = self.palette
        pr = self.projector()
        eye = pr.eye
        layers = {0: [], 1: [], 2: []}
        for m in self.models:
            pts = [pr(p) for p in m.mesh.v]
            body, decals = [], []
            for f in m.mesh.f:
                vs = [m.mesh.v[i] for i in f.idx]
                c = centroid(vs)
                if not f.double and dot(f.normal, sub(c, eye)) >= 0:
                    continue                                   # arka yüz
                depth = pr.depth(c)
                if depth <= 1.0:
                    continue
                poly = QPolygonF([pts[i][0] for i in f.idx])
                n = f.normal
                if f.double and dot(n, sub(c, eye)) > 0:
                    n = mul(n, -1)
                base = QColor(f.role) if f.role.startswith("#") else pal.get(f.role, pal["body"])
                col = base if f.role.startswith("#") else shade(base, n, pal["dark_theme"])
                (decals if f.decal else body).append((depth, poly, col, f.alpha * (0.32 if m.ghost else 1.0),
                                                      m, f))
            body.sort(key=lambda it: (it[5].zorder, -it[0]))
            decals.sort(key=lambda it: (it[5].zorder, -it[0]))
            if any(it[5].zorder for it in body + decals):          # içi görünen model: katmanlar kesin sırada
                body = sorted(body + decals, key=lambda it: (it[5].zorder, it[5].decal, -it[0]))
                decals = []
            if m.layer < 2:
                layers[m.layer].extend(body + decals)
            else:
                ctr = ((m.lo[0] + m.hi[0]) / 2, (m.lo[1] + m.hi[1]) / 2, (m.lo[2] + m.hi[2]) / 2)
                layers[2].append((pr.depth(ctr), body + decals))
        items = sorted(layers[0], key=lambda it: -it[0]) + sorted(layers[1], key=lambda it: -it[0])
        for _d, faces in sorted(layers[2], key=lambda g: -g[0]):
            items.extend(faces)
        self._frame = items
        return items

    # ---- çizim
    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.palette is None:
            self.palette = default_palette()
        p.fillRect(self.rect(), self.palette["bg"])
        if not self.models:
            self.paint_empty(p)
            p.end()
            return
        frame = self._frame if self._frame is not None else self.build_frame()
        pr = self.projector()
        self._hot = []
        small = QFont(self.font())
        small.setBold(True)
        if small.pixelSize() > 0:
            small.setPixelSize(max(8, small.pixelSize() - 4))
        else:
            small.setPointSizeF(max(6.0, small.pointSizeF() - 3))
        for depth, poly, col, alpha, m, f in frame:
            p.setOpacity(alpha)
            p.setPen(QPen(col, 0.7))
            p.setBrush(col)
            p.drawPolygon(poly)
            if f.text and alpha > 0.5:
                self._face_text(p, poly, f.text, small)
        p.setOpacity(1.0)
        self.overlay(p, pr)
        for ident, w, style in ((self.hover, 1.2, "text3"), (self.selected, 1.8, "text2")):
            if ident is None or (style == "text3" and ident == self.selected):
                continue
            m = next((m for m in self.models if m.id == ident), None)
            if m is not None:
                self._outline(p, pr, m, self.palette[style], w)
        self._paint_labels(p, pr)
        p.end()

    def paint_empty(self, p):
        pass

    def overlay(self, p, pr):
        pass

    def add_hot(self, rect, ident, pick, tip=None):
        self._hot.append((QRectF(rect), _Hot(ident, pick, tip)))

    def _face_text(self, p, poly, text, font):
        a, b, c = poly[0], poly[1], poly[2]
        # yüzün uzun kenarı yazı yönü
        e1, e2 = b - a, c - b
        l1, l2 = math.hypot(e1.x(), e1.y()), math.hypot(e2.x(), e2.y())
        edge, w, h = (e1, l1, l2) if l1 >= l2 else (e2, l2, l1)
        if w < 18 or h < 6:
            return
        ang = math.degrees(math.atan2(edge.y(), edge.x()))
        if ang > 90:
            ang -= 180
        elif ang < -90:
            ang += 180
        ctr = QPointF(sum(q.x() for q in poly) / len(poly), sum(q.y() for q in poly) / len(poly))
        p.save()
        p.translate(ctr)
        p.rotate(ang)
        p.setFont(font)
        fm = p.fontMetrics()
        tw = fm.horizontalAdvance(text)
        if tw > w * 0.92:
            k = w * 0.92 / tw
            p.scale(k, k)
        p.setPen(QColor("#ffffff"))
        p.drawText(QRectF(-tw / 2 - 2, -fm.height() / 2, tw + 4, fm.height()), Qt.AlignmentFlag.AlignCenter, text)
        p.restore()

    def _outline(self, p, pr, m, col, width):
        hull = convex_hull([pr(v)[0] for v in m.mesh.v])
        if len(hull) < 3:
            return
        path = QPainterPath(QPointF(*hull[0]))
        for q in hull[1:]:
            path.lineTo(QPointF(*q))
        path.closeSubpath()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(col, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)

    def _paint_labels(self, p, pr):
        pal = self.palette
        if not self.show_labels:
            self._labels = []
            return
        f = QFont(self.font())
        fs = QFont(f)
        if fs.pixelSize() > 0:
            fs.setPixelSize(max(8, fs.pixelSize() - 3))
        else:
            fs.setPointSizeF(max(6.0, fs.pointSizeF() - 2))
        fm, fms = p.fontMetrics(), None
        p.setFont(fs)
        fms = p.fontMetrics()
        p.setFont(f)
        fm = p.fontMetrics()
        boxes = []
        for m in self.models:
            if not m.label:
                continue
            pt, z = pr(m.anchor)
            name = fm.elidedText(m.label, Qt.TextElideMode.ElideRight, 170)
            w = max(fm.horizontalAdvance(name), fms.horizontalAdvance(m.sub or "")) + 16
            h = fm.height() + (fms.height() if m.sub else 0) + 6
            boxes.append([QRectF(pt.x() - w / 2, pt.y() - h - 4, w, h), m, name, z, pt])
        # çakışanları dikey kaydır (önce yakındakiler yerinde kalır)
        boxes.sort(key=lambda b: b[3])
        placed = []
        for b in boxes:
            r = b[0]
            for _ in range(12):
                hit = next((o for o in placed if o.adjusted(-2, -2, 2, 2).intersects(r)), None)
                if hit is None:
                    break
                r.moveBottom(hit.top() - 3)
            placed.append(r)
        self._labels = []
        for r, m, name, _z, pt in reversed(boxes):
            sel = m.id == self.selected
            p.setOpacity(0.55 if m.ghost else 1.0)
            p.setPen(QPen(pal["text3"] if not sel else pal["text2"], 0.8))
            if r.bottom() + 6 < pt.y():
                p.drawLine(QPointF(pt.x(), r.bottom()), pt)
            p.setBrush(pal["card"])
            p.setPen(QPen(pal["text2"] if sel else pal["edge"], 1.2 if sel else 1))
            p.drawRoundedRect(r, 7, 7)
            p.setPen(pal["text"])
            p.setFont(f)
            p.drawText(QRectF(r.left(), r.top() + 3, r.width(), fm.height()), Qt.AlignmentFlag.AlignCenter, name)
            if m.sub:
                p.setFont(fs)
                p.setPen(pal["text2"])
                p.drawText(QRectF(r.left(), r.top() + 3 + fm.height(), r.width(), fms.height()),
                           Qt.AlignmentFlag.AlignCenter, m.sub)
                p.setFont(f)
            self._labels.append((QRectF(r), m))
        p.setOpacity(1.0)

    # ---- isabet
    def hit(self, pos):
        """(model, pick) — en öndeki yüz ya da etiket."""
        pos = QPointF(pos)
        for r, h in reversed(self._hot):
            if r.contains(pos):
                return h, h.pick
        for r, m in reversed(self._labels):
            if r.contains(pos) and m.selectable:
                return m, m.pick
        frame = self._frame if self._frame is not None else self.build_frame()
        for _d, poly, _c, _a, m, f in reversed(frame):
            if f.alpha < 0.5 and not m.ghost:
                continue
            if poly.containsPoint(pos, Qt.FillRule.OddEvenFill):
                if not m.selectable:
                    return None
                return m, (f.pick if f.pick is not None else m.pick)
        return None

    def tooltip_for(self, model, pick):
        return model.label

    # ---- fare
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag = (e.position(), self.cam.yaw, self.cam.pitch, False)
        elif e.button() == Qt.MouseButton.RightButton:
            h = self.hit(e.position())
            if h:
                self.model_context.emit(h[0].id, h[1], e.globalPosition().toPoint())

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            start, yaw, pitch, moved = self._drag
            d = e.position() - start
            if moved or abs(d.x()) + abs(d.y()) > 4:
                self._drag = (start, yaw, pitch, True)
                self.cam.yaw = yaw - d.x() * 0.3
                self.cam.pitch = pitch + d.y() * 0.25
                self.cam.clamp()
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                QToolTip.hideText()
                self.invalidate()
            return
        h = self.hit(e.position())
        ident = h[0].id if h else None
        if ident != self.hover:
            self.hover = ident
            self.update()
        self.setCursor(Qt.CursorShape.PointingHandCursor if h else Qt.CursorShape.OpenHandCursor)
        tip = self.tooltip_for(*h) if h else None
        if tip:
            QToolTip.showText(e.globalPosition().toPoint(), tip, self)
        else:
            QToolTip.hideText()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or self._drag is None:
            return
        moved = self._drag[3]
        self._drag = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        if not moved:
            h = self.hit(e.position())
            if h:
                self.selected = h[0].id
                self.update()
                self.model_clicked.emit(h[0].id, h[1])

    def mouseDoubleClickEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        if self.hit(e.position()) is None:
            self.reset_view()

    def wheelEvent(self, e):
        d = e.angleDelta().y()
        if d:
            self.cam.zoom *= 1.1 ** (d / 120)
            self.cam.clamp()
            self.invalidate()

    def leaveEvent(self, e):
        if self.hover is not None:
            self.hover = None
            self.update()
        super().leaveEvent(e)
