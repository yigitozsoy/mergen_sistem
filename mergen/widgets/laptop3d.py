"""Dizüstünün içi — 3B, canlı (Güç sekmesi): alt kapağı açılmış gövde; anakart, işlemci ve
ekran kartı (sıcaklığa göre renklenir, üstünde ısı parıltısı), bakır ısı boruları (çipten soğutucuya sıcaklık geçişi),
iki fan (kavisli kanatlar devirle döner), yan duvarlardaki soğutucu kanatçıklarından SOLA ve SAĞA çıkan hava akımı
(iz bırakan akım çizgileri: hız devirle, yoğunluk görev oranıyla, renk sıcaklıkla), arkada pil (doluluk çubuğu,
sağlık), bellek, SSD, Wi-Fi, hoparlörler.

Biçimler genel ve şematiktir (gerçek bir modelin birebir kopyası değil): fanlar arka köşelerde, sıcak hava yanlardan
çıkar, serin hava fanın üstünden / alttaki ızgaradan girer. Statik parçalar widgets/scene3d.py motoruyla, hareketli
olanlar (kanatlar, hava, parıltı) overlay'de aynı izdüşümle çizilir — çerçeve yalnızca veri / kamera değişince yeniden
kurulur; canlandırma sekme görünürken ~30 fps, kapatılabilir.

set_data({"cpu": {"temp", "load"}, "gpu": {"temp", "load"}, "fans": [{"name", "rpm", "duty", "temp"}],
          "battery": {"percent", "health", "charging", "ac", …} | None})
Değer yoksa None: o parça gri kalır, fan durur (bilinmiyor)."""
import math
import random
import time

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter, QPen, QPolygonF, QRadialGradient

from ..i18n import t
from . import scene3d as s3

W, D = 18.0, 12.5               # yarı genişlik / yarı derinlik (cm): 36 × 25 cm gövde
FLOOR, PCB = 0.3, 0.45
WALL_H = 2.3
FAN_R = 4.0
FAN_Y = 1.35                     # kanat düzlemi
FANS = (("cpu", -11.4, -6.2, -1), ("gpu", 11.4, -6.2, 1))     # (ad, x, z, çıkış yönü: -1 sol, +1 sağ)
FIN_Z = 3.4                      # soğutucunun z yarı boyu (fan merkezinden)
COOL = QColor("#a9c2d6")         # giren hava (serin)
COPPER = QColor("#b98a5e")
TEMP_STOPS = ((35, QColor("#8c9399")), (55, QColor("#cdb27a")), (72, QColor("#e3974a")), (88, QColor("#e5583a")))


def heat_color(temp):
    """°C → renk: gri (serin) → kum → turuncu → kırmızımsı (çok sıcak). Bilinmiyorsa gri."""
    if temp is None or temp <= TEMP_STOPS[0][0]:
        return QColor(TEMP_STOPS[0][1])
    for (ta, ca), (tb, cb) in zip(TEMP_STOPS, TEMP_STOPS[1:]):
        if temp <= tb:
            return s3.mix(ca, cb, (temp - ta) / (tb - ta))
    return QColor(TEMP_STOPS[-1][1])


def hexc(c):
    return QColor(c).name()


# ---------------------------------------------------------------------------------------------- parçalar
def _chassis():
    m = s3.rbox(-W, 0, -D, W, FLOOR, D, 1.6, "dark", seg=3)
    th = 0.35
    m.merge(s3.box(-W, FLOOR, D - th, W, WALL_H, D, "body"))                 # ön
    m.merge(s3.box(-W, FLOOR, -D, W, WALL_H, -D + th, "body"))               # arka
    for side in (-1, 1):                                                     # yanlar: soğutucu ağzında açık
        x0, x1 = (-W, -W + th) if side < 0 else (W - th, W)
        fz = FANS[0][2]
        for z0, z1 in ((-D + th, fz - FIN_Z - 0.2), (fz + FIN_Z + 0.2, D - th)):
            m.merge(s3.box(x0, FLOOR, z0, x1, WALL_H, z1, "body"))
        m.merge(s3.box(x0, WALL_H - 0.25, fz - FIN_Z - 0.2, x1, WALL_H, fz + FIN_Z + 0.2, "body"))
    # menteşeler
    for x in (-13.5, 13.5):
        m.merge(s3.box(x - 1.8, WALL_H - 0.1, -D - 0.2, x + 1.8, WALL_H + 0.6, -D + 1.2, "metal"))
    # vida yuvaları
    for x, z in ((-16.2, 10.8), (16.2, 10.8), (-16.4, 1.0), (16.4, 1.0), (0, 11.0), (-6, -11.6), (6, -11.6)):
        m.merge(s3.decal(x - 0.32, z - 0.32, x + 0.32, z + 0.32, FLOOR + 0.01, "metal"))
    return s3.Model("chassis", m, selectable=False, layer=0)


def _board():
    poly = [(-8.8, -11.6), (8.8, -11.6), (8.8, -2.0), (16.6, -2.0), (16.6, 6.4), (-16.6, 6.4), (-16.6, -2.0),
            (-8.8, -2.0)]
    m = s3.extrude(poly, FLOOR, PCB, "light")
    # devre izleri (ince çizgiler)
    for z in (-1.2, 4.6, 5.6):
        m.merge(s3.decal(-15.8, z, 15.8, z + 0.05, PCB + 0.005, "body"))
    for x in (-8.0, 8.0):
        m.merge(s3.decal(x, -10.8, x + 0.05, 6.0, PCB + 0.005, "body"))
    return s3.Model("board", m, selectable=False, layer=0)


def _chip(ident, x0, z0, x1, z1, temp, label, sub, extra=None):
    m = s3.box(x0, PCB, z0, x1, PCB + 0.18, z1, "dark")
    cx, cz = (x0 + x1) / 2, (z0 + z1) / 2
    dw, dd = (x1 - x0) * 0.33, (z1 - z0) * 0.33
    hc = heat_color(temp)
    m.merge(s3.box(cx - dw, PCB + 0.18, cz - dd, cx + dw, PCB + 0.34, cz + dd, hexc(hc)))
    m.merge(s3.decal(cx - dw * 0.55, cz - dd * 0.55, cx + dw * 0.55, cz + dd * 0.55, PCB + 0.345,
                     hexc(hc.lighter(118))))
    # soğutucu bakır plaka (çipin üstünde, borular buna bağlı)
    m.merge(s3.box(x0 - 0.3, PCB + 0.55, z0 - 0.3, x1 + 0.3, PCB + 0.7, z1 + 0.3,
                   hexc(s3.mix(COPPER, hc, 0.35)), pick=ident))
    for f in m.f[-6:]:
        f.alpha = 0.35                      # yarı saydam: altındaki çip görünsün
    if extra:
        m.merge(extra)
    return s3.Model(ident, m, pick=ident, label=label, sub=sub, anchor=(cx, 3.2, cz))


def _vram(x0, z0, x1, z1):
    m = s3.Mesh()
    for (a, b) in ((x0 - 1.7, z0 + 0.3), (x1 + 0.5, z0 + 0.3), (x0 - 1.7, z1 - 1.5), (x1 + 0.5, z1 - 1.5)):
        m.merge(s3.box(a, PCB, b, a + 1.2, PCB + 0.14, b + 1.2, "dark"))
    return m


def _heatpipe(points, t_hot, t_cold, ident):
    """Bakır ısı borusu: yol boyunca parça parça, sıcaktan soğuğa renk geçişi."""
    m = s3.Mesh()
    n = len(points) - 1
    for i in range(n):
        k = i / max(1, n - 1)
        th = None if t_hot is None else t_hot + (t_cold - t_hot) * k
        col = s3.mix(COPPER, heat_color(th), 0.45 if th is not None else 0.0)
        m.merge(s3.tube([points[i], points[i + 1]], 0.34, hexc(col), sides=6, caps=i in (0, n - 1)))
    return s3.Model(ident, m, selectable=False)


def _pipe(a, bend, b, y=PCB + 0.72, seg=10):
    return s3.quad_bezier((a[0], y, a[1]), (bend[0], y, bend[1]), (b[0], y, b[1]), seg)


def _fan(name, fx, fz, side, fan, label):
    """Fan yuvası (üstü açık), yana bakan çıkış ağzı, yan duvardaki soğutucu kanatçıkları. Kanatlar overlay'de."""
    m = s3.Mesh()
    seg = 24
    ring = s3.ellipse(fx, fz, FAN_R + 0.35, FAN_R + 0.35, seg)
    m.face([(x, PCB + 0.02, z) for x, z in reversed(ring)], "dark")
    m.face([(x, PCB + 0.02, z) for x, z in ring], "dark")
    # alttaki hava giriş ızgarası (halkalar)
    for rr in (1.8, 2.6, 3.4):
        pts = s3.ellipse(fx, fz, rr, rr, 20)
        for i in range(20):
            if i % 2:
                continue
            a, b = pts[i], pts[(i + 1) % 20]
            m.merge(s3.tube([(a[0], PCB + 0.04, a[1]), (b[0], PCB + 0.04, b[1])], 0.05, "body", sides=3,
                            caps=False))
    out_deg = 180 if side < 0 else 0                     # çıkış ağzı yönü
    for i in range(seg):
        mid = math.degrees(2 * math.pi * (i + 0.5) / seg)
        if abs((mid - out_deg + 180) % 360 - 180) <= 42:
            continue
        p, q = ring[i], ring[(i + 1) % seg]
        m.face([(p[0], PCB, p[1]), (q[0], PCB, q[1]), (q[0], 2.1, q[1]), (p[0], 2.1, p[1])], "body", double=True)
    # çıkış kanalı: fandan yan duvara
    xa = fx + side * (FAN_R - 0.4)
    xb = side * (W - 2.1)
    lo, hi = min(xa, xb), max(xa, xb)
    m.merge(s3.box(lo, PCB, fz - FIN_Z, hi, 2.1, fz - FIN_Z + 0.3, "body"))
    m.merge(s3.box(lo, PCB, fz + FIN_Z - 0.3, hi, 2.1, fz + FIN_Z, "body"))
    # soğutucu kanatçıkları (yan ağızda, x boyunca ince levhalar z'ye dizili)
    x0, x1 = sorted((side * (W - 2.1), side * (W - 0.15)))
    for k in range(14):
        z = fz - FIN_Z + 0.2 + k * (2 * FIN_Z - 0.4) / 13
        m.merge(s3.box(x0, PCB + 0.05, z - 0.06, x1, 2.0, z + 0.06, "metal"))
    m.merge(s3.box(x0, 2.0, fz - FIN_Z, x1, 2.1, fz + FIN_Z, "metal"))
    m.merge(s3.cylinder(fx, fz, 1.15, PCB, FAN_Y + 0.25, "light", seg=14))
    rpm = (fan or {}).get("rpm")
    sub = "—" if fan is None else (t("l3_fan_sub", rpm=rpm or 0, duty=fan.get("duty", 0)) if rpm
                                   else t("dev_fan_stopped"))
    return s3.Model("fan_" + name, m, pick="fan_" + name, label=label, sub=sub, anchor=(fx, 3.6, fz))


def _battery(bat):
    x0, x1, z0, z1 = -8.2, 8.2, -12.0, -3.4
    y1 = PCB + 1.15
    m = s3.rbox(x0, FLOOR, z0, x1, y1, z1, 0.6, "body", top="key")
    for k in range(1, 4):
        x = x0 + (x1 - x0) * k / 4
        m.merge(s3.decal(x - 0.06, z0 + 0.6, x + 0.06, z1 - 2.8, y1 + 0.01, "dark"))
    if bat and bat.get("percent") is not None:
        pct = max(0, min(100, bat["percent"]))
        col = "#8fbf7a" if bat.get("charging") else ("#d9a441" if pct < 20 else "#c8c8c8")
        bx0, bz0, bz1 = x0 + 1.2, z1 - 2.2, z1 - 1.0
        bw = (x1 - x0 - 2.4)
        m.merge(s3.decal(bx0, bz0, bx0 + bw, bz1, y1 + 0.015, "dark"))
        if pct > 0:
            m.merge(s3.decal(bx0, bz0, bx0 + bw * pct / 100, bz1, y1 + 0.02, col))
    m.merge(s3.box(-1.0, PCB, z1, 1.0, PCB + 0.3, z1 + 1.2, "dark"))
    if bat:
        parts = []
        if bat.get("percent") is not None:
            parts.append(f"%{bat['percent']}")
        if bat.get("health") is not None:
            parts.append(t("l3_health", v=round(bat["health"])))
        if bat.get("charging"):
            parts.append(t("l3_charging"))
        elif bat.get("ac"):
            parts.append(t("l3_on_ac"))
        sub = " · ".join(parts) or "—"
    else:
        sub = t("l3_no_battery")
    return s3.Model("battery", m, pick="battery", label=t("l3_battery"), sub=sub, anchor=(0, 3.0, (z0 + z1) / 2))


def _others():
    m = s3.Mesh()
    for z in (1.8, 4.1):                                  # iki SO-DIMM bellek
        m.merge(s3.box(-15.6, PCB + 0.1, z, -9.0, PCB + 0.3, z + 1.9, "dark"))
        for k in range(4):
            x = -15.1 + k * 1.55
            m.merge(s3.decal(x, z + 0.35, x + 1.2, z + 1.5, PCB + 0.31, "body"))
    m.merge(s3.box(9.0, PCB + 0.05, 3.4, 15.8, PCB + 0.22, 5.6, "dark"))       # M.2 SSD
    m.merge(s3.decal(9.7, 3.8, 11.8, 5.2, PCB + 0.23, "body"))
    m.merge(s3.decal(12.3, 3.8, 13.8, 5.2, PCB + 0.23, "body"))
    m.merge(s3.box(3.6, PCB + 0.05, 7.2, 6.2, PCB + 0.18, 9.3, "dark"))         # Wi-Fi
    for x in (-16.6, 12.6):                                                     # hoparlörler
        m.merge(s3.rbox(x, FLOOR, 8.8, x + 4.0, 1.4, 11.8, 0.5, "body", top="dark"))
        for k in range(5):
            m.merge(s3.decal(x + 0.5, 9.2 + k * 0.5, x + 3.5, 9.4 + k * 0.5, 1.41, "body"))
    m.merge(s3.box(-3.5, FLOOR, 7.8, 3.5, FLOOR + 0.08, 9.0, "metal"))           # dokunmatik yüzey kablosu
    return s3.Model("misc", m, selectable=False)


# ---------------------------------------------------------------------------------------------- hava yolları
def air_pos(fx, fz, side, s, sd):
    """Bir hava parçacığının konumu: s 0..1 yol üzerindeki yer, sd 0..1 parçacığa özgü tohum.
    0–0.30 üstten girer ve fan merkezine iner, 0.30–0.55 fanın içinde dönerek ağıza savrulur, 0.55–1 soğutucudan
    geçip yandan dışarı çıkar ve açılarak söner."""
    if s < 0.30:
        k = s / 0.30
        a = sd * 2 * math.pi + k * 1.4
        r = (FAN_R - 0.5) * (1 - 0.75 * k)
        return (fx + r * math.cos(a), 6.8 - 5.3 * k * k ** 0.5 - 0.1, fz + r * math.sin(a))
    if s < 0.55:
        k = (s - 0.30) / 0.25
        out = math.pi if side < 0 else 0.0
        a0 = out - side * (2.6 + sd * 2.0)                 # dönüş yönü: ağzın önünden dolaşır
        a = a0 + side * k * (2.6 + sd * 2.0)
        r = 1.5 + (FAN_R - 1.9) * k
        return (fx + r * math.cos(a), FAN_Y + 0.15, fz + r * math.sin(a))
    k = (s - 0.55) / 0.45
    x0 = fx + side * (FAN_R - 1.0)
    x1 = side * (W + 9.0)
    spread = (sd - 0.5) * (2 * FIN_Z - 0.8)
    z = fz + spread * (1 + 0.9 * k * k)
    return (x0 + (x1 - x0) * k, FAN_Y + 0.25 + 1.6 * k * k, z)


# ---------------------------------------------------------------------------------------------- sahne
class LaptopInterior(s3.Scene3D):
    FPS = 30
    PARTICLES = 64

    def __init__(self, parent=None):
        super().__init__(parent)
        self.home = (0.0, 50.0, 1.0)
        self.cam.yaw, self.cam.pitch = 0.0, 50.0
        self.cam.pitch_lim = (22.0, 85.0)
        self.cam.yaw_lim = (-65.0, 65.0)
        self.margin = (18, 40, 16)
        self.setMinimumSize(560, 380)
        self.data = {}
        self.angle = {f[0]: random.random() * 6.28 for f in FANS}
        self.parts = {f[0]: [random.random() for _ in range(self.PARTICLES)] for f in FANS}
        self.seed = {f[0]: [random.random() for _ in range(self.PARTICLES)] for f in FANS}
        self.animate = True
        self._t = time.monotonic()
        self.timer = QTimer(self)
        self.timer.setInterval(int(1000 / self.FPS))
        self.timer.timeout.connect(self._tick)
        self.set_data({})

    # ---- veri
    def set_data(self, d):
        d = d or {}
        self.data = d
        cpu, gpu = d.get("cpu") or {}, d.get("gpu") or {}
        fans = {f.get("name"): f for f in d.get("fans") or []}
        ct, gt = cpu.get("temp"), gpu.get("temp")
        models = [_chassis(), _board(), _others()]

        def chip_sub(c):
            parts = []
            if c.get("temp") is not None:
                parts.append(f"{round(c['temp'])} °C")
            if c.get("load") is not None:
                parts.append(f"%{round(c['load'])}")
            return " · ".join(parts) or "—"
        models.append(_chip("cpu", -5.6, -1.4, -1.4, 2.6, ct, t("l3_cpu"), chip_sub(cpu)))
        models.append(_chip("gpu", 2.0, -1.6, 7.0, 3.4, gt, t("l3_gpu"), chip_sub(gpu), _vram(2.0, -1.6, 7.0, 3.4)))

        def cold(x):                       # soğutucuya varınca
            return None if x is None else 0.55 * x + 0.45 * 35
        fz = FANS[0][2]
        lx, rx = -W + 1.2, W - 1.2
        models.append(_heatpipe(_pipe((-3.5, 0.2), (-16.0, 0.2), (lx, fz + 1.2)), ct, cold(ct), "hp1"))
        models.append(_heatpipe(_pipe((-3.0, 1.6), (-16.8, 1.6), (lx, fz + 2.3)), ct, cold(ct), "hp2"))
        models.append(_heatpipe(_pipe((4.5, 0.4), (16.0, 0.4), (rx, fz + 1.2)), gt, cold(gt), "hp3"))
        both = [x for x in (ct, gt) if x is not None]
        sh = sum(both) / len(both) if both else None
        models.append(_heatpipe(_pipe((-2.0, -0.9), (16.8, -0.9), (rx, fz + 2.3), seg=14), sh, cold(sh), "hp4"))
        for name, fx, fzz, side in FANS:
            models.append(_fan(name, fx, fzz, side, fans.get(name), t("l3_fan_" + name)))
        models.append(_battery(d.get("battery")))
        keep = (self.cam.yaw, self.cam.pitch, self.cam.zoom)
        self.set_models(models)
        self.cam.yaw, self.cam.pitch, self.cam.zoom = keep
        self.invalidate()

    def tooltip_for(self, model, pick):
        tips = {"cpu": "l3_tip_cpu", "gpu": "l3_tip_gpu", "battery": "l3_tip_battery", "fan_cpu": "l3_tip_fan",
                "fan_gpu": "l3_tip_fan"}
        if model.id in tips:
            return f"{model.label} — {model.sub}\n{t(tips[model.id])}"
        return model.label

    # ---- canlandırma
    def start(self):
        if self.animate:
            self._t = time.monotonic()
            self.timer.start()

    def stop(self):
        self.timer.stop()

    def set_animate(self, on):
        self.animate = on
        if on and self.isVisible():
            self.start()
        else:
            self.stop()
        self.update()

    def _fan(self, name):
        return next((f for f in self.data.get("fans") or [] if f.get("name") == name), None)

    def _tick(self):
        now = time.monotonic()
        dt = min(0.1, now - self._t)
        self._t = now
        for name, _x, _z, side in FANS:
            rpm = (self._fan(name) or {}).get("rpm") or 0
            # görsel hız: gerçek devir (≈80 tur/sn) ekranda çakışır; 5000 dev/dk ≈ 2,2 tur/sn gösterilir
            self.angle[name] = (self.angle[name] + side * dt * 2 * math.pi * 2.2 * rpm / 5000) % (2 * math.pi)
            speed = 0.30 * min(1.6, rpm / 4000)
            ps, sd = self.parts[name], self.seed[name]
            for i in range(len(ps)):
                ps[i] = (ps[i] + dt * speed * (0.75 + 0.5 * sd[i])) % 1.0
        self.update()

    # ---- hareketli katman
    def overlay(self, p, pr):
        cpu, gpu = self.data.get("cpu") or {}, self.data.get("gpu") or {}
        for cx, cz, temp in ((-3.5, 0.6, cpu.get("temp")), (4.5, 0.9, gpu.get("temp"))):
            self._glow(p, pr, cx, cz, temp)
        for name, fx, fz, side in FANS:
            f = self._fan(name)
            self._blades(p, pr, name, fx, fz, f)
        for name, fx, fz, side in FANS:
            self._air(p, pr, name, fx, fz, side, self._fan(name))

    def _glow(self, p, pr, cx, cz, temp):
        if temp is None or temp < 45:
            return
        k = max(0.0, min(1.0, (temp - 45) / 45))
        c, _z = pr((cx, PCB + 0.6, cz))
        edge, _z2 = pr((cx + 4.0 + 3.5 * k, PCB + 0.6, cz))
        r = max(8.0, abs(edge.x() - c.x()))
        g = QRadialGradient(c, r)
        col = QColor(heat_color(temp))
        col.setAlphaF(0.18 + 0.40 * k)
        g.setColorAt(0, col)
        mid = QColor(col)
        mid.setAlphaF(col.alphaF() * 0.35)
        g.setColorAt(0.55, mid)
        end = QColor(col)
        end.setAlphaF(0)
        g.setColorAt(1, end)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawEllipse(c, r, r * 0.72)

    def _circle(self, pr, fx, fz, r, y, n=28):
        return QPolygonF([pr((fx + r * math.cos(a), y, fz + r * math.sin(a)))[0]
                          for a in (2 * math.pi * k / n for k in range(n))])

    def _blades(self, p, pr, name, fx, fz, f):
        pal = self.palette
        rpm = (f or {}).get("rpm") or 0
        a0 = self.angle[name]
        blade = QColor(pal["light"])
        if rpm > 0:                                        # dönen fanda hafif bulanık disk
            dc = QColor(blade)
            dc.setAlphaF(min(0.30, 0.06 + rpm / 22000))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(dc)
            p.drawPolygon(self._circle(pr, fx, fz, FAN_R - 0.15, FAN_Y))
        n = 13
        p.setPen(QPen(pal["dark"], 0.5))
        for k in range(n):
            a = a0 + 2 * math.pi * k / n
            pts = []
            # kavisli kanat: iç kenardan dış kenara geriye kıvrılan 6 noktalı şerit
            for r, da in ((1.25, 0.00), (2.2, 0.10), (3.2, 0.26), (FAN_R - 0.2, 0.42),
                          (FAN_R - 0.2, 0.62), (3.1, 0.50), (2.1, 0.38), (1.25, 0.30)):
                pts.append(pr((fx + r * math.cos(a + da), FAN_Y, fz + r * math.sin(a + da)))[0])
            c = QColor(blade).lighter(100 + (k % 3) * 6)
            p.setBrush(c)
            p.drawPolygon(QPolygonF(pts))
        p.setPen(QPen(pal["text3"], 0.8))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPolygon(self._circle(pr, fx, fz, FAN_R - 0.12, FAN_Y))
        p.setPen(QPen(pal["dark"], 0.6))
        p.setBrush(pal["body"])
        p.drawPolygon(self._circle(pr, fx, fz, 1.15, FAN_Y + 0.27, 16))
        p.setBrush(pal["text3"])
        p.drawPolygon(self._circle(pr, fx, fz, 0.35, FAN_Y + 0.28, 10))

    def _air(self, p, pr, name, fx, fz, side, f):
        if not f or not f.get("rpm"):
            return
        duty = f.get("duty") or 0
        n = int(18 + (self.PARTICLES - 18) * min(1.0, duty / 100))
        hot = heat_color(f.get("temp"))
        glow = self.palette.get("dark_theme", True)
        if glow:
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        ps, sd = self.parts[name], self.seed[name]
        for i in range(n):
            s = ps[i]
            if s < 0.012:
                continue
            a = pr(air_pos(fx, fz, side, max(0.0, s - (0.07 if s >= 0.55 else 0.04)), sd[i]))[0]
            b, z = pr(air_pos(fx, fz, side, s, sd[i]))
            if s < 0.30:
                col = QColor(COOL)
            elif s < 0.55:
                col = s3.mix(COOL, hot, (s - 0.30) / 0.25 * 0.6)
            else:
                col = s3.mix(COOL, hot, 0.6 + 0.4 * min(1.0, (s - 0.55) / 0.2))
            fade = min(1.0, s / 0.06) * (1.0 - max(0.0, (s - 0.80) / 0.20))
            col.setAlphaF((0.55 if glow else 0.85) * fade)
            w = 2.6 if s >= 0.55 else 2.0
            pen = QPen(col, w)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawLine(a, b)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

    def paint_empty(self, p):
        p.setPen(self.palette["text3"])
        p.drawText(QRectF(self.rect()), Qt.AlignmentFlag.AlignCenter, "—")


__all__ = ["LaptopInterior", "heat_color", "air_pos", "QPointF"]
