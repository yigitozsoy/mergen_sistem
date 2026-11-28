"""Tür başına sade, parametrik 3B modeller (cm). Gerçek ürünlerin birebir kopyası değil: her tür için birkaç
yaygın biçim ailesi (ör. fare: sağ el ergonomik, simetrik hafif, ofis ergonomik, dikey, kompakt), gri tonları;
renk yalnızca marka çıkartması (yazı rozeti) ve durum ışıklarında. Cam yüzler (kasa yan kapağı, 3B yazıcı kapısı)
yarı saydamdır; içleri görünür.

Her üretici yerel koordinatta bir Mesh döndürür: taban masada (y = 0), ortası x = z = 0, önü +z."""
import math
import re

from ..widgets.scene3d import (Mesh, arc, box, cylinder, decal, decal_front, ellipse, extrude, loft, quad_bezier,
                               rbox, rounded_rect, tube)

KINDS = ("monitor", "keyboard", "mouse", "headset", "speaker", "phone", "printer", "printer3d", "hub", "storage",
         "gamepad", "camera", "microphone", "tv", "optical", "dock", "tablet", "vr", "router", "macropad", "lamp",
         "cardreader", "other")
# kind → biçimler (ilki varsayılan); adları locales'te desk_style_<tür>_<biçim>
STYLES = {
    "mouse": ("superlight", "ergo", "office", "vertical", "compact"),
    "headset": ("gaming", "wireless", "anc", "studio", "earbuds"),
    "microphone": ("usb", "arm", "compact"),
    "keyboard": ("tkl", "full", "compact", "low"),
    "speaker": ("round", "portable", "bookshelf", "soundbar"),
    "monitor": ("flat", "curved"),
    "phone": ("flat", "stand"),
    "printer": ("inktank", "laser"),
    "printer3d": ("enclosed", "open_box", "open_frame"),
    "gamepad": ("offset", "symmetric"),
    "tv": ("stand", "wall"),
    "storage": ("ssd", "hdd", "stick"),
    "optical": ("tray", "closed"),
}
PC_FORMS = ("auto", "laptop", "tower")
COOLING = ("air", "liquid")
PRINTER3D_SHAPES = {"P1S": "enclosed", "X1C": "enclosed", "X1E": "enclosed", "X1": "enclosed", "H2D": "enclosed",
                    "P1P": "open_box", "A1": "open_frame", "A1 MINI": "open_frame"}
AUTO = {   # ada göre biçim tahmini (kullanıcı her zaman değiştirebilir)
    "headset": ((r"airpods(?! max)|buds|earbuds|wf-|freebuds|pixel buds", "earbuds"),
                (r"airpods max|wh-1000|bose|qc ?\d|momentum|sony wh", "anc"),
                (r"hd ?\d{3}|dt ?\d{3}|ath-|studio|monitor", "studio"),
                (r"arctis|nova|wireless|lightspeed|kraken v", "wireless")),
    "mouse": ((r"mx master|mx anywhere|m720|ergo", "office"), (r"vertical|lift", "vertical"),
              (r"pebble|m240|m185|travel|mini", "compact"), (r"g502|deathadder|basilisk|ec\d|zowie", "ergo")),
    "keyboard": ((r"mx keys|k380|low|slim|magic", "low"), (r"tkl|tenkeyless|87", "tkl"), (r"60|65|mini|compact", "compact")),
    "speaker": ((r"\bgo\b|clip|flip|charge|soundcore|wonderboom", "portable"), (r"soundbar|bar\b", "soundbar"),
                (r"bookshelf|studio|monitor|r1280|pebble", "bookshelf")),
    "monitor": ((r"ultrawide|curved|\bc\d{2}|odyssey|34wk|g9|49", "curved"),),
    "storage": ((r"flash|cruzer|datatraveler|stick|usb drive", "stick"), (r"elements|expansion|my book|hdd|desktop", "hdd")),
    "printer": ((r"laser|laserjet|m\d{3}|xpress|sec[0-9a-f]{12}", "laser"),),
}


def printer3d_shape(model):
    m = (model or "").upper().replace("-", " ").strip()
    if m in PRINTER3D_SHAPES:
        return PRINTER3D_SHAPES[m]
    if m.startswith(("X1", "P1S", "H2")):
        return "enclosed"
    if m.startswith("P1"):
        return "open_box"
    if m.startswith("A1"):
        return "open_frame"
    return "enclosed"


def auto_style(kind, dev=None):
    """Cihazın adına göre varsayılan biçim (STYLES'ta yoksa None)."""
    dev = dev or {}
    if kind not in STYLES:
        return None
    if kind == "printer3d":
        return printer3d_shape((dev.get("bediz") or {}).get("model") or dev.get("printer_model"))
    name = str(dev.get("name") or "")
    for rx, style in AUTO.get(kind, ()):
        if re.search(rx, name, re.I):
            return style
    return STYLES[kind][0]


def style_of(kind, dev):
    st = (dev or {}).get("style")
    return st if st in STYLES.get(kind, ()) else auto_style(kind, dev)


# ---------------------------------------------------------------- yardımcılar
def brand_mark(key):
    from ..collect import brands
    b = brands.info(key) if key else None
    return (b["name"], b["color"]) if b else (None, None)


def _brand_top(m, key, x0, z0, x1, z1, y):
    name, col = brand_mark(key)
    if name:
        m.merge(decal(x0, z0, x1, z1, y + 0.03, col, name))
    return m


def _brand_front(m, key, x0, y0, x1, y1, z):
    name, col = brand_mark(key)
    if name:
        m.merge(decal_front(x0, y0, x1, y1, z + 0.03, col, name))
    return m


def _key_grid(m, x0, z0, x1, z1, y, rows, cols, pick=None, space_row=True):
    kw, kh = (x1 - x0) / cols, (z1 - z0) / rows
    g = min(kw, kh) * 0.14
    for r in range(rows):
        c = 0
        while c < cols:
            span = 1
            if space_row and r == rows - 1 and c == int(cols * 0.3):
                span = max(1, int(cols * 0.4))
            m.merge(decal(x0 + c * kw + g, z0 + r * kh + g, x0 + (c + span) * kw - g, z0 + (r + 1) * kh - g, y,
                          "key", pick=pick))
            c += span
    return m


def cyl_x(cx, cy, cz, r, length, role, seg=16, rz=None, top=None):
    """x eksenli silindir (ortası cx)."""
    return cylinder(0, 0, r, -length / 2, length / 2, role, seg=seg, rz=rz, top=top).turn_z(90).move(cx, cy, cz)


def cyl_z(cx, cy, cz, r, length, role, seg=16, ry=None, top=None):
    """z eksenli silindir (ortası cz)."""
    return cylinder(0, 0, r, -length / 2, length / 2, role, seg=seg, rz=ry, top=top).turn_x(90).move(cx, cy, cz)


def disk_x(cx, cy, cz, r, out, role, seg=16, alpha=1.0, text=None):
    """x'e dik düz daire (out = +1 / -1 bakış yönü)."""
    pts = [(cx, cy + r * math.cos(2 * math.pi * k / seg), cz + r * math.sin(2 * math.pi * k / seg))
           for k in range(seg)]
    return Mesh().face(pts, role, None, text, hint=(cx - out, cy, cz), decal=True, alpha=alpha)


def disk_z(cx, cy, cz, r, out, role, seg=16, ry=None):
    pts = [(cx + r * math.cos(2 * math.pi * k / seg), cy + (ry or r) * math.sin(2 * math.pi * k / seg), cz)
           for k in range(seg)]
    return Mesh().face(pts, role, hint=(cx, cy, cz - out), decal=True)


def disk_y(cx, cy, cz, r, role, seg=16, rz=None):
    pts = [(x, cy, z) for x, z in ellipse(cx, cz, r, rz or r, seg)]
    return Mesh().face(pts, role, hint=(cx, cy - 1, cz), decal=True)


def hollow(shell, interior, glass_mesh, center):
    """İçi görünen kutu (kasa, kapalı 3B yazıcı): kabuğun içe bakan yüzleri önce, sonra iç parçalar, sonra
    kabuğun dış yüzleri, en son cam. Tek modelde derinlik sıralaması büyük yüzlerde yanıldığı için."""
    from ..widgets.scene3d import centroid, dot, newell, sub
    for f in shell.f:
        n = newell([shell.v[i] for i in f.idx])
        f.zorder = -2 if dot(n, sub(centroid([shell.v[i] for i in f.idx]), center)) < 0 else 0
    interior.set_zorder(-1)
    glass_mesh.set_zorder(1)
    return shell.merge(interior).merge(glass_mesh)


def glass(pts, hint, alpha=0.22):
    return Mesh().face(pts, "glass", hint=hint, decal=True, alpha=alpha)


# ---------------------------------------------------------------- bilgisayar: dizüstü
def laptop(ports=(), cpu_brand=None, gpu_brands=(), lid_deg=108.0, internal=None):
    """Dizüstü: gövde, klavye, dokunmatik yüzey, ekran kapağı, kamera; girişler.
    ports: [(port, yan "left"/"right"/"back", konum)] — yanlarda konum z, arkada x."""
    internal = internal or {}
    W, D, H = 36.0, 25.0, 1.9
    m = rbox(-W / 2, 0, -D / 2, W / 2, H, D / 2, 1.2, "body")
    _key_grid(m, -15.5, -10.0, 15.5, 1.2, H + 0.02, 6, 15, pick=("internal", "keyboard"))
    m.merge(decal(-5.6, 3.0, 5.6, 10.4, H + 0.02, "key", pick=("internal", "touchpad")))
    name, col = brand_mark(cpu_brand)
    if name:
        m.merge(decal(-15.0, 6.0, -9.0, 8.2, H + 0.03, col, name, pick=("sticker", ("cpu", cpu_brand))))
    for i, gb in enumerate(list(gpu_brands)[:2]):
        name, col = brand_mark(gb)
        if name:
            m.merge(decal(9.0, 5.0 + i * 2.8, 15.0, 7.2 + i * 2.8, H + 0.03, col, name,
                          pick=("sticker", ("gpu", gb))))
    lid = box(-W / 2, 0, -0.7, W / 2, 23.5, 0, "body")
    lid.merge(decal_front(-16.6, 1.3, 16.6, 21.6, 0.02, "screen", pick="screen"))
    cam = "light" if internal.get("camera") else "dark"
    lid.merge(decal_front(-0.45, 22.3, 0.45, 23.0, 0.03, cam, pick=("internal", "camera")))
    if internal.get("microphone"):
        for dx in (-3.2, 3.2):
            lid.merge(decal_front(dx - 0.6, 22.45, dx + 0.6, 22.85, 0.03, "dark", pick=("internal", "microphone")))
    lid.turn_x(-(lid_deg - 90.0)).move(0, H, -D / 2 + 0.7)
    m.merge(lid)
    port_pos = {}
    for port, side, pos in ports:
        used = bool((port.get("usb") or {}).get("device")) or port.get("_display")
        role = "light" if used else "dark"
        if side == "back":
            z = -D / 2 - 0.03
            pts = [(pos - 0.9, 0.45, z), (pos + 0.9, 0.45, z), (pos + 0.9, 1.35, z), (pos - 0.9, 1.35, z)]
            m.face(pts, role, ("port", port), hint=(pos, H / 2, 0.0), decal=True)
            port_pos[id(port)] = (pos, 0.9, z)
        else:
            x = -W / 2 - 0.03 if side == "left" else W / 2 + 0.03
            pts = [(x, 0.45, pos - 0.9), (x, 0.45, pos + 0.9), (x, 1.35, pos + 0.9), (x, 1.35, pos - 0.9)]
            m.face(pts, role, ("port", port), hint=(0.0, H / 2, pos), decal=True)
            port_pos[id(port)] = (x, 0.9, pos)
    return m, port_pos


# ---------------------------------------------------------------- bilgisayar: kasa
def tower(ports=(), gpu_brand=None, ram=2, cooling="air", cpu_brand=None):
    """Orta boy ATX kasa, cam yan kapak solda (-x), önü +z. İçinde gerçek yerleşim: anakart sağ yan duvarda,
    işlemci soğutucusu üstte ortada, RAM'ler soğutucunun önünde, ekran kartı altında yatay, PSU altta örtünün
    içinde, fanlar önde (giriş) ve arkada (çıkış). Sıvı soğutmada pompa işlemcinin üstünde, radyatör tavanda.
    ports: [(port, "back", sıra)] → arka panelde I/O ve ekran kartı çıkışları."""
    W, H, D = 21.0, 46.0, 45.0
    x0, x1, z0, z1 = -W / 2, W / 2, -D / 2, D / 2
    m = Mesh()
    m.merge(box(x0, 0, z0, x1, 1.2, z1, "body"))                                   # taban
    m.merge(box(x0, H - 0.8, z0, x1, H, z1, "body"))                               # tavan
    m.merge(decal(x0 + 2, z0 + 3, x1 - 2, z1 - 3, H + 0.02, "dark"))               # tavan filtresi
    m.merge(box(x0, 1.2, z0, x1, H - 0.8, z0 + 0.8, "body"))                       # arka
    m.merge(box(x1 - 0.8, 1.2, z0 + 0.8, x1, H - 0.8, z1, "body"))                 # sağ yan
    m.merge(box(x0, 1.2, z1 - 0.8, x1, H - 0.8, z1, "body"))                       # ön
    m.merge(decal_front(x0 + 2.5, 3.5, x1 - 2.5, H - 5, z1 + 0.02, "dark"))         # ön ızgara
    m.merge(decal_front(x1 - 4.5, H - 3.2, x1 - 3.2, H - 1.9, z1 + 0.03, "#d8d8d8", pick="power"))
    for a, b, c, d in ((1.2, 2.2, z0 + 0.8, z1 - 0.8), (H - 1.8, H - 0.8, z0 + 0.8, z1 - 0.8)):
        m.merge(box(x0, a, c, x0 + 0.6, b, d, "metal"))                            # cam çerçevesi
    gl = glass([(x0 - 0.02, 2.2, z0 + 0.8), (x0 - 0.02, 2.2, z1 - 0.8), (x0 - 0.02, H - 1.8, z1 - 0.8),
                (x0 - 0.02, H - 1.8, z0 + 0.8)], hint=(0, H / 2, 0), alpha=0.16)
    # ---- iç
    shell, m = m, Mesh()
    xi = x1 - 0.8                                                                   # anakart tepsisi
    m.merge(box(xi - 0.3, 13.0, z0 + 1.2, xi, 43.5, z0 + 1.2 + 24.4, "key"))      # anakart (ATX 30.5 × 24.4)
    m.merge(Mesh().face([(xi - 0.32, 18.5, -9.5), (xi - 0.32, 18.5, -1.5), (xi - 0.32, 19.6, -1.5),
                         (xi - 0.32, 19.6, -9.5)], "metal", hint=(20, 19, -5), decal=True))   # M.2 soğutucusu
    m.merge(box(x0 + 0.6, 1.2, z0 + 0.8, xi, 10.5, z1 - 0.8, "metal"))              # PSU örtüsü
    m.merge(decal(x0 + 3, z1 - 12, x0 + 9, z1 - 4, 10.53, "dark"))                  # örtüdeki delik
    cpu = (xi - 0.3, 36.5, -11.5)                                                   # soket merkezi
    if cooling == "liquid":
        m.merge(cyl_x(cpu[0] - 1.0, cpu[1], cpu[2], 3.4, 2.0, "metal", seg=18))     # pompa bloğu
        m.merge(disk_x(cpu[0] - 2.02, cpu[1], cpu[2], 2.4, -1, "light", seg=18))
        rad = (x0 + 1.5, H - 4.6, z0 + 2.5, x0 + 15.5, H - 1.8, z1 - 6.5)           # radyatör tavanda
        m.merge(box(*rad, "metal"))
        for k in range(3):
            fz = rad[2] + 6.0 + k * 11.8
            m.merge(cylinder((rad[0] + rad[3]) / 2, fz, 5.6, rad[1] - 1.2, rad[1], "key", seg=16))
        for dz in (-1.2, 1.2):
            a = (cpu[0] - 1.6, cpu[1] + 2.0, cpu[2] + dz)
            b = (rad[0] + 2.0, rad[1] - 0.2, rad[5] - 2.0 + dz)
            m.merge(tube(quad_bezier(a, (a[0] - 6, a[1] + 1, a[2] + 6), b, 10), 0.55, "key", sides=6))
    else:
        m.merge(box(cpu[0] - 15.5 + 7.5, cpu[1] - 6.0, cpu[2] - 6.5, cpu[0] - 0.3, cpu[1] + 7.0, cpu[2] + 3.5,
                    "metal"))                                                       # kule soğutucu (kanatlar)
        m.merge(cyl_z(cpu[0] - 4.2, cpu[1] + 0.5, cpu[2] + 4.0, 5.6, 1.0, "key", seg=16))   # fan
        m.merge(disk_z(cpu[0] - 4.2, cpu[1] + 0.5, cpu[2] + 4.52, 1.6, 1, "body", seg=12))
    # RAM (çift kanal: 2 modülde 2. ve 4. yuva)
    n = max(1, min(4, int(ram or 2)))
    slots = {1: [1], 2: [1, 3], 3: [0, 1, 3], 4: [0, 1, 2, 3]}[n]
    for s in slots:
        z = -3.6 + s * 0.95
        m.merge(box(xi - 3.6, 29.0, z, xi - 0.3, 42.5, z + 0.6, "light"))
    # ekran kartı (anakarta dik, yatay; arkadaki yuvadan öne)
    if gpu_brand:
        g = (xi - 13.0, 21.0, z0 + 0.9, xi - 0.3, 25.8, z0 + 30.5)
        m.merge(box(*g, "light", pick="screen"))
        m.merge(decal(g[0] + 0.5, g[2] + 1, g[3] - 0.5, g[5] - 1, g[4] + 0.02, "dark", pick="screen"))  # arka plaka
        name, col = brand_mark(gpu_brand)
        if name:
            m.merge(Mesh().face([(g[0] - 0.02, 22.4, g[5] - 13), (g[0] - 0.02, 22.4, g[5] - 3),
                                 (g[0] - 0.02, 24.4, g[5] - 3), (g[0] - 0.02, 24.4, g[5] - 13)], col, "screen", name,
                                hint=(20, 23, g[5] - 8), decal=True))
    # fanlar: önde üç giriş (ön panelin içinde), arkada bir çıkış
    for fy in (16.5, 28.5, 40.0) if cooling == "air" else (16.5, 28.5):
        m.merge(cyl_z(-1.0, fy, z1 - 1.6, 5.6, 1.4, "key", seg=16))
        m.merge(disk_z(-1.0, fy, z1 - 2.32, 1.6, -1, "light", seg=10))
    m.merge(cyl_z(-2.0, 36.5, z0 + 1.5, 5.4, 1.4, "key", seg=16))
    m.merge(disk_z(-2.0, 36.5, z0 + 2.22, 1.6, 1, "light", seg=10))
    m = hollow(shell, m, gl, (0.0, H / 2, 0.0))
    name, col = brand_mark(cpu_brand)
    if name:
        m.merge(decal_front(x0 + 1.5, H - 3.4, x0 + 6.5, H - 1.8, z1 + 0.03, col, name,
                            pick=("sticker", ("cpu", cpu_brand))))
    # arka girişler: ekran kartı çıkışları yuvada, gerisi anakart I/O'sunda
    port_pos = {}
    disp = [p for p, _s, _i in ports if p.get("kind") in ("hdmi", "dp", "minidp")] if gpu_brand else []
    io = [p for p, _s, _i in ports if p not in disp]
    zb = z0 - 0.03
    for i, p in enumerate(disp):
        x = xi - 11.5 + i * 2.4
        port_pos[id(p)] = _back_port(m, p, x, 23.4, zb)
    for i, p in enumerate(io):
        x = xi - 1.8 - (i % 2) * 2.4
        y = 42.0 - (i // 2) * 1.5
        port_pos[id(p)] = _back_port(m, p, x, y, zb)
    return m, port_pos


def _back_port(m, port, x, y, z):
    used = bool((port.get("usb") or {}).get("device")) or port.get("_display")
    m.face([(x - 0.9, y - 0.4, z), (x + 0.9, y - 0.4, z), (x + 0.9, y + 0.4, z), (x - 0.9, y + 0.4, z)],
           "light" if used else "dark", ("port", port), hint=(x, y, 0.0), decal=True)
    return (x, y, z)


# ---------------------------------------------------------------- monitör, klavye, fare
def monitor(brand=None, style="flat"):
    if style == "curved":
        m = rbox(-15, 0, -9, 15, 1.0, 9, 3, "body", seg=3)
        m.merge(box(-2.6, 1.0, -7.5, 2.6, 21, -4.0, "body"))
        R, width, N = 95.0, 80.0, 10
        span = width / R
        for i in range(N):
            a = (i + 0.5) / N * span - span / 2
            w = R * span / N * 1.02
            seg = box(-w / 2, 0, -1.2, w / 2, 34, 1.2, "dark")
            seg.merge(decal_front(-w / 2 - 0.01, 1.8, w / 2 + 0.01, 32.8, 1.22, "screen"))
            if i == N // 2:
                _brand_front(seg, brand, -3.5, 0.4, 3.5, 1.6, 1.2)
            seg.turn_y(-math.degrees(a)).move(R * math.sin(a), 10.5, R * (1 - math.cos(a)) - 2.0)
            m.merge(seg)
        return m
    m = rbox(-11, 0, -8, 11, 1.0, 8, 3, "body", seg=3)
    m.merge(box(-2.2, 1.0, -6.5, 2.2, 22, -3.5, "body"))
    panel = box(-31, 0, -1.4, 31, 36, 1.4, "dark")
    panel.merge(decal_front(-30.0, 2.2, 30.0, 35.0, 1.42, "screen"))
    _brand_front(panel, brand, -3.5, 0.5, 3.5, 1.8, 1.4)
    panel.move(0, 10.5, -3.5 + 1.4 + 1.2)
    return m.merge(panel)


KEYBOARDS = {"tkl": (36, 13.2, 2.6, 6, 17), "full": (44, 13.6, 2.6, 6, 22), "compact": (29.5, 10.4, 2.6, 5, 15),
             "low": (43, 12.0, 1.3, 6, 21)}


def keyboard(brand=None, style="tkl"):
    w, d, h, rows, cols = KEYBOARDS.get(style, KEYBOARDS["tkl"])
    m = rbox(-w / 2, 0, -d / 2, w / 2, h, d / 2, 0.9 if style != "low" else 0.6, "body")
    _key_grid(m, -w / 2 + 1, -d / 2 + 0.8, w / 2 - 1, d / 2 - 0.8, h + 0.02, rows, cols)
    _brand_top(m, brand, w / 2 - 8, -d / 2 + 0.15, w / 2 - 1.5, -d / 2 + 0.7, h)
    return m


MICE = {   # (y, yarıçap x, yarıçap z, kayma x, kayma z) halkaları, tekerlek yüksekliği
    "superlight": (((0.0, 3.0, 6.2, 0, 0), (1.2, 3.1, 6.25, 0, 0), (2.5, 2.8, 5.6, 0, 0.3), (3.4, 2.1, 4.2, 0, 0.7),
                    (3.8, 1.1, 2.2, 0, 0.9)), 3.5),
    "ergo": (((0.0, 3.4, 6.4, 0, 0), (1.4, 3.6, 6.5, 0.15, 0), (2.8, 3.2, 5.9, 0.35, 0.5), (3.9, 2.4, 4.4, 0.5, 1.0),
              (4.4, 1.3, 2.4, 0.55, 1.3)), 3.9),
    "office": (((0.0, 3.6, 6.0, 0, 0), (1.5, 3.9, 6.1, 0.3, 0), (3.0, 3.4, 5.4, 0.6, 0.4), (4.2, 2.5, 4.0, 0.8, 0.8),
                (4.8, 1.3, 2.1, 0.9, 1.0)), 4.2),
    "vertical": (((0.0, 3.6, 5.8, 0, 0), (2.5, 3.0, 5.4, 0.4, 0), (5.0, 2.2, 4.8, 0.9, 0.3), (6.8, 1.4, 3.8, 1.2, 0.5),
                  (7.6, 0.6, 2.4, 1.3, 0.6)), None),
    "compact": (((0.0, 2.9, 5.3, 0, 0), (0.9, 3.0, 5.4, 0, 0), (1.9, 2.6, 4.8, 0, 0.2), (2.5, 1.6, 3.2, 0, 0.3)), 2.2),
}


def mouse(brand=None, style="superlight"):
    rings, wheel = MICE.get(style, MICE["superlight"])
    m = loft([(y, ellipse(dx, dz, rx, rz, 16)) for y, rx, rz, dx, dz in rings], "body")
    if wheel:
        m.merge(box(-0.35, wheel - 0.6, -4.0, 0.35, wheel + 0.25, -2.2, "dark"))
    if style == "ergo":
        m.merge(rbox(-4.5, 0, -1.5, -3.0, 1.0, 3.8, 0.6, "dark"))                     # başparmak yeri
        m.merge(Mesh().face([(-3.62, 1.9, -1.4), (-3.62, 1.9, 0.6), (-3.62, 2.5, 0.6), (-3.62, 2.5, -1.4)], "dark",
                            hint=(0, 2, 0), decal=True))                                 # yan tuşlar
    elif style == "office":
        m.merge(extrude(ellipse(-3.6, 1.6, 1.8, 3.2, 12), 0, 1.6, "body"))               # başparmak rafı
        m.merge(cyl_z(-3.7, 2.3, -0.6, 0.7, 0.4, "dark", seg=10))                       # yan tekerlek
    elif style == "vertical":
        m.merge(Mesh().face([(1.7, 4.0, -3.6), (1.7, 4.0, -1.0), (1.7, 6.4, -1.0), (1.7, 6.4, -3.6)], "dark",
                            hint=(0, 4, 0), decal=True))
    name, col = brand_mark(brand)
    if name and style != "vertical":
        top = rings[-1][0]
        m.merge(decal(-0.9, rings[-1][4] + 0.2, 0.9, rings[-1][4] + 1.4, top + 0.02, col))
    return m


# ---------------------------------------------------------------- kulaklık, mikrofon, hoparlör
def _stand(top=28.0):
    m = cylinder(0, 0, 6.0, 0, 1.0, "body", seg=18)
    m.merge(cylinder(0, 0, 0.8, 1.0, top - 1.5, "metal", seg=8))
    return m.merge(box(-2.2, top - 1.5, -1.2, 2.2, top, 1.2, "metal"))


def _cups(m, x, y, ry, rz, thick, role="body", pad="dark"):
    for sx in (-1, 1):
        m.merge(cyl_x(sx * (x + thick / 2), y, 0, ry, thick, role, seg=16, rz=rz))
        m.merge(cyl_x(sx * (x - 0.6), y, 0, ry * 0.82, 1.2, pad, seg=14, rz=rz * 0.85))
    return m


def headset(brand=None, style="gaming"):
    if style == "earbuds":                                       # şarj kutusu (gerçek boyut ~4.6 × 5.4 × 2.2)
        m = rbox(-2.3, 0, -1.1, 2.3, 5.4, 1.1, 1.0, "light", seg=3)
        m.merge(decal_front(-2.25, 3.95, 2.25, 4.05, 1.12, "dark"))                    # kapak çizgisi
        m.merge(decal_front(-0.12, 2.5, 0.12, 2.74, 1.12, "#e6e6e6"))                  # ışık
        return m
    m = _stand(29.0)
    if style == "anc":
        m.merge(tube(arc((0, 20.5, 0), 8.6, 0, 180, "xy", 16), 0.65, "body", sides=6))
        _cups(m, 8.6, 16.6, 3.8, 5.0, 2.3)
    elif style == "studio":
        m.merge(tube(arc((0, 20.0, 0), 9.6, 0, 180, "xy", 16), 0.45, "metal", sides=5))
        m.merge(tube(arc((0, 20.0, 0), 8.4, 15, 165, "xy", 14), 0.95, "dark", sides=5))
        _cups(m, 9.6, 16.2, 5.0, 5.0, 2.6)
        for sx in (-1, 1):
            m.merge(disk_x(sx * 12.23, 16.2, 0, 3.8, sx, "dark"))                      # açık arka ızgara
    elif style == "wireless":
        m.merge(tube(arc((0, 20.5, 0), 9.8, 0, 180, "xy", 16), 0.45, "metal", sides=5))
        m.merge(tube(arc((0, 20.0, 0), 8.2, 25, 155, "xy", 12), 1.1, "dark", sides=4))  # askı bandı
        _cups(m, 9.4, 16.4, 4.2, 5.0, 2.8)
    else:                                                        # gaming: kapalı, mikrofon çubuklu
        m.merge(tube(arc((0, 20.5, 0), 9.0, 0, 180, "xy", 14), 1.0, "body", sides=5))
        _cups(m, 9.0, 17.0, 4.4, 5.2, 3.2)
        boom = quad_bezier((-12.0, 15.0, 2.5), (-12.0, 11.5, 8.5), (-7.5, 11.5, 10.5), 8)
        m.merge(tube(boom, 0.32, "dark", sides=4))
        m.merge(cyl_x(-7.0, 11.5, 10.6, 0.7, 1.6, "dark", seg=8))
    name, col = brand_mark(brand)
    if name:
        xo = {"anc": 10.93, "studio": 12.24, "wireless": 12.23}.get(style, 12.23)
        if style != "studio":
            m.merge(Mesh().face([(xo, 15.6, -2.6), (xo, 15.6, 2.6), (xo, 17.6, 2.6), (xo, 17.6, -2.6)], col, None,
                                name, hint=(0, 16.6, 0), decal=True))
    return m


def microphone(brand=None, style="usb"):
    if style == "arm":                                           # masaya kelepçeli yayın kolu
        m = box(-2, 0, -13, 2, 4, -9, "metal")
        arm = [(0, 4, -11), (0, 20, -13), (0, 33, -10), (0, 34, 0), (0, 30, 8)]
        m.merge(tube(arm, 0.6, "metal", sides=5))
        m.merge(cyl_z(0, 26.5, 13.0, 3.0, 15.0, "body", seg=16))
        m.merge(disk_z(0, 26.5, 20.52, 2.4, 1, "dark", seg=16))
        m.merge(tube([(0, 30, 8), (0, 29.5, 9.5)], 0.6, "metal", sides=5))
        return m
    if style == "compact":
        m = cylinder(0, 0, 5.0, 0, 1.4, "body", seg=16)
        m.merge(cylinder(0, 0, 0.6, 1.4, 14, "metal", seg=6))
        m.merge(cylinder(0, 0, 2.4, 14, 25, "body", seg=14, top="dark"))
        _brand_front(m, brand, -1.6, 15.5, 1.6, 16.6, 2.3)
        return m
    m = rbox(-6, 0, -5, 6, 1.6, 5, 2, "body")                     # USB kondansatör: ayak + çatal + kapsül
    for sx in (-1, 1):
        m.merge(box(sx * 4.6 - 0.6, 1.6, -0.8, sx * 4.6 + 0.6, 15, 0.8, "metal"))
    m.merge(cylinder(0, 0, 3.4, 5.0, 24.0, "body", seg=18, top="dark"))
    m.merge(disk_z(0, 18.0, 3.42, 0.5, 1, "#e6e6e6", seg=8))
    _brand_front(m, brand, -2.0, 7.0, 2.0, 8.4, 3.35)
    return m


def speaker(brand=None, style="round"):
    if style == "portable":
        m = rbox(-4.4, 0, -2.1, 4.4, 7.5, 2.1, 1.6, "body", seg=3)
        m.merge(decal_front(-3.6, 1.0, 3.6, 6.4, 2.12, "dark"))
        _brand_front(m, brand, -1.8, 3.2, 1.8, 4.2, 2.13)
        return m
    if style == "bookshelf":
        m = box(-8, 0, -10, 8, 25, 10, "body")
        m.merge(disk_z(0, 8.5, 10.02, 5.2, 1, "dark", seg=20))
        m.merge(disk_z(0, 19.0, 10.02, 1.6, 1, "dark", seg=12))
        _brand_front(m, brand, -2.5, 1.2, 2.5, 2.4, 10.0)
        return m
    if style == "soundbar":
        m = rbox(-45, 0, -4.5, 45, 6.5, 4.5, 2.0, "body", seg=3)
        m.merge(decal_front(-43, 0.8, 43, 5.7, 4.52, "dark"))
        _brand_front(m, brand, -3, 2.6, 3, 3.9, 4.53)
        return m
    m = cylinder(0, 0, 5.2, 0, 7.0, "body", seg=20)
    m.merge(disk_y(0, 7.03, 0, 4.2, "dark", seg=20))
    _brand_front(m, brand, -2.2, 1.4, 2.2, 2.6, 5.1)
    return m


# ---------------------------------------------------------------- telefon, yazıcılar
def phone(brand=None, style="flat"):
    m = rbox(-3.7, 0, -7.6, 3.7, 0.85, 7.6, 1.0, "dark", top="screen", seg=3)
    m.merge(decal(-1.2, -7.1, 1.2, -6.75, 0.88, "dark"))
    if style == "stand":
        a = math.radians(70)
        m.turn_x(70).move(0, 7.6 * math.sin(a) + 1.2, 0)
        st = box(-4.2, 0, -3.5, 4.2, 1.2, 4.5, "body")
        st.merge(box(-3.0, 1.2, -3.5, 3.0, 9.0, -2.4, "body"))
        st.merge(box(-4.2, 1.2, 3.2, 4.2, 2.2, 4.5, "body"))
        m.merge(st)
    return m


def printer(brand=None, connected=True, style="inktank"):
    led = "#e6e6e6" if connected else "dark"
    if style == "laser":
        m = rbox(-18, 0, -15, 18, 24, 15, 1.2, "body", top="light")
        m.merge(decal(-12, -10, 12, 4, 24.02, "dark"))                                  # çıkış tepsisi
        m.merge(decal_front(-15, 2.0, 15, 6.0, 15.02, "light"))                         # kağıt kaseti
        m.merge(decal_front(9, 16, 16, 21, 15.02, "dark"))                              # panel
        m.merge(decal_front(14.4, 14.4, 15.4, 15.0, 15.03, led))
        _brand_front(m, brand, -16, 19.5, -9, 21.5, 15)
        return m
    m = rbox(-19, 0, -14, 19, 13, 14, 1.2, "body", top="light")
    m.merge(box(-15, 13, -14, 15, 14.2, -10, "light"))
    tray = box(-14, 0, 0, 14, 0.5, 14, "light")
    tray.turn_x(-62).move(0, 13.6, -12.5)
    m.merge(tray)
    m.merge(decal_front(-14, 3.0, 10, 4.2, 14.03, "dark"))
    m.merge(decal_front(11.5, 7.0, 17.5, 11.0, 14.03, "dark"))
    for i in range(4):
        m.merge(decal_front(-17.5 + i * 1.7, 6.5, -16.3 + i * 1.7, 11.0, 14.03, "glass"))
    m.merge(decal_front(16.2, 5.0, 17.4, 5.6, 14.04, led))
    _brand_top(m, brand, -3.5, 10.5, 3.5, 12.0, 13)
    return m


def _print_part(m, x, y, z, progress):
    """Tabladaki parça: ilerlemeyle büyür (yazdırmıyorsa yok)."""
    if not progress:
        return
    h = 0.4 + 7.6 * max(0.0, min(1.0, progress / 100))
    m.merge(rbox(x - 3.2, y, z - 3.2, x + 3.2, y + h, z + 3.2, 1.2, "light", seg=2))


def printer3d(shape="enclosed", brand="bambu", progress=None, light=None, ams=False):
    """3B yazıcı (tür başına genel biçim): kapalı kutu (cam kapı + cam tavan, içi görünür), açık kutu, açık çerçeve.
    Tabla, kafa, raylar ve makara; yazdırırken tablada büyüyen parça ve önde ilerleme ışığı."""
    m = Mesh()
    if shape == "open_frame":
        m.merge(rbox(-17, 0, -19, 17, 6, 19, 1.5, "body"))
        m.merge(box(-13, 6.2, -13, 13, 6.9, 13, "metal"))                              # tabla
        _print_part(m, 0, 6.9, 0, progress)
        m.merge(box(-21, 0, -3, -16, 40, 3, "body"))                                    # dikey sütun
        m.merge(box(-16, 30, -1.6, 15, 33, 1.6, "body"))                                # yatay kol
        m.merge(tube([(-16, 31.5, 2.0), (15, 31.5, 2.0)], 0.35, "metal", sides=5))
        hy = 23.5 if not progress else 15.5 + 0.08 * progress
        m.merge(box(-1.0, hy, -3.0, 5.0, 33.5, 3.0, "light"))                           # kafa
        m.merge(box(1.6, hy - 1.2, -0.4, 2.4, hy, 0.4, "dark"))                         # meme
        m.merge(cyl_x(-18.5, 49.5, 0, 9.0, 5.6, "light", seg=20))                       # makara
        m.merge(cyl_x(-18.5, 49.5, 0, 3.2, 6.4, "dark", seg=12))
        m.merge(box(-19.5, 40, -1, -17.5, 41, 1, "metal"))
        m.merge(decal_front(5, 1.4, 14, 4.4, 19.03, "screen"))
        bar = (-15, 0.8, 1.6, 19.04)
    elif shape == "open_box":
        m.merge(box(-19, 0, -19, 19, 7, 19, "body"))
        for x in (-19, 16):
            for z in (-19, 16):
                m.merge(box(x, 7, z, x + 3, 44, z + 3, "body"))
        for a in ((-19, 44, -19, 19, 46, -16), (-19, 44, 16, 19, 46, 19), (-19, 44, -16, -16, 46, 16),
                  (16, 44, -16, 19, 46, 16)):
            m.merge(box(*a, "body"))
        by = 28.0 - 0.1 * (progress or 0)
        m.merge(box(-14, by, -14, 14, by + 0.8, 14, "metal"))
        _print_part(m, 0, by + 0.8, 0, progress)
        for z in (-15, 15):
            m.merge(tube([(-15.5, 42, z), (15.5, 42, z)], 0.35, "metal", sides=5))
        m.merge(tube([(-15.5, 41, 2), (15.5, 41, 2)], 0.4, "metal", sides=5))
        m.merge(box(-3, 36, -1, 3, 43, 5, "light"))
        m.merge(decal_front(-16, 1.5, -6, 5.5, 19.03, "screen"))
        m.merge(cyl_x(0, 30, -23.5, 9.0, 6.0, "light", seg=20))
        m.merge(box(-1, 29, -19.5, 1, 31, -20.5, "metal"))
        bar = (-4, 1.5, 0.9, 19.04)
    else:
        W = 19.5
        shell = box(-W, 0, -W, W, 6, W, "body")                                         # taban
        shell.merge(box(-W, 6, -W, W, 44, -W + 0.8, "body"))                            # arka
        for sx in (-1, 1):
            shell.merge(box(sx * W - (0.8 if sx > 0 else 0), 6, -W + 0.8, sx * W + (0 if sx > 0 else 0.8), 44, W,
                            "body"))
        for a in ((-W, 44, -W, W, 46, -W + 2), (-W, 44, W - 2, W, 46, W), (-W, 44, -W + 2, -W + 2, 46, W - 2),
                  (W - 2, 44, -W + 2, W, 46, W - 2)):
            shell.merge(box(*a, "body"))                                                # tavan çerçevesi
        # iç: tabla (yazdırırken aşağı iner), parça, raylar, kafa
        inner = Mesh()
        by = 30.0 - 0.18 * (progress or 0)
        inner.merge(box(-13, by, -13, 13, by + 0.8, 13, "metal"))
        inner.merge(box(-1.2, 6, -16.5, 1.2, by, -15.0, "metal"))                       # Z vidası
        _print_part(inner, 0, by + 0.8, 0, progress)
        for x in (-17.5, 17.5):
            inner.merge(tube([(x, 41.5, -17), (x, 41.5, 17)], 0.35, "metal", sides=5))
        inner.merge(tube([(-17.5, 40.5, 2.5), (17.5, 40.5, 2.5)], 0.4, "metal", sides=5))
        inner.merge(box(-3.5, 35.0, -0.5, 3.5, 42.0, 5.5, "light"))                      # kafa
        inner.merge(box(-0.4, 33.8, 2.1, 0.4, 35.0, 2.9, "dark"))
        gl = glass([(-W + 0.8, 6, W + 0.02), (W - 0.8, 6, W + 0.02), (W - 0.8, 44, W + 0.02),
                    (-W + 0.8, 44, W + 0.02)], hint=(0, 25, 0), alpha=0.2)               # cam kapı
        if not ams:
            gl.merge(glass([(-W + 2, 46.02, -W + 2), (-W + 2, 46.02, W - 2), (W - 2, 46.02, W - 2),
                            (W - 2, 46.02, -W + 2)], hint=(0, 0, 0), alpha=0.2))        # cam tavan
        m.merge(hollow(shell, inner, gl, (0.0, 25.0, 0.0)))
        m.merge(box(W - 3.2, 22, W + 0.02, W - 2.4, 33, W + 0.7, "metal"))               # kulp
        if ams:
            ashell = box(-18.5, 46, -14, 18.5, 47, 14, "light")
            ashell.merge(box(-18.5, 47, -14, 18.5, 57, -13.2, "light"))
            for sx in (-1, 1):
                ashell.merge(box(sx * 18.5 - (0.8 if sx > 0 else 0), 47, -13.2, sx * 18.5 + (0 if sx > 0 else 0.8),
                                 57, 14, "light"))
            ashell.merge(box(-18.5, 56.2, -13.2, 18.5, 57, 14, "light"))
            spools = Mesh()
            for i in range(4):
                spools.merge(cyl_z(-12.6 + i * 8.4, 51.8, 0, 4.0, 7.0, "body", seg=16))
            m.merge(hollow(ashell, spools, glass([(-17.7, 47, 14.02), (17.7, 47, 14.02), (17.7, 56.2, 14.02),
                                                  (-17.7, 56.2, 14.02)], hint=(0, 52, 0), alpha=0.25),
                           (0.0, 52.0, 0.0)))
        else:
            m.merge(cyl_x(0, 30, -24.0, 9.0, 6.0, "light", seg=20))                     # arkada makara
            m.merge(box(-1, 29, -19.5, 1, 31, -21.0, "metal"))
        m.merge(decal_front(-16.5, 1.6, -8.5, 5.0, W + 0.04, "screen"))
        bar = (-6, 1.6, 0.9, W + 0.04)
    x0, y0, h, z = bar
    if light:
        m.merge(decal_front(x0, y0 + 0.05, x0 + 20, y0 + h * 0.35, z, "dark"))
        w = 20 * max(0.03, min(1.0, (progress or 0) / 100)) if progress else 1.2
        xs = x0 if progress else x0 + 18.8
        m.merge(decal_front(xs, y0 + 0.05, xs + w, y0 + h * 0.35, z + 0.01, light))
    name, col = brand_mark(brand)
    if name:
        if shape == "enclosed":
            m.merge(decal_front(2, 1.6, 12, 4.4, 19.54, col, name))
        elif shape == "open_frame":
            m.merge(decal_front(-14, 1.4, -6, 4.2, 19.03, col, name))
        else:
            m.merge(decal_front(6, 2.0, 15, 5.0, 19.03, col, name))
    return m


# ---------------------------------------------------------------- küçük cihazlar
def hub(brand=None):
    """Type-C çoklayıcı (dongle): sade, girişleri yalnızca dış (+x) yanında."""
    m = rbox(-1.6, 0, -5.0, 1.6, 1.3, 5.0, 0.7, "metal", top="light", seg=2)
    for i in range(3):
        z = -3.4 + i * 2.6
        m.face([(1.63, 0.4, z), (1.63, 0.4, z + 1.4), (1.63, 0.9, z + 1.4), (1.63, 0.9, z)], "dark",
               hint=(0, 0.65, z + 0.7), decal=True)
    return m


def storage(brand=None, style="ssd"):
    if style == "hdd":
        m = rbox(-6, 0, -2.4, 6, 17, 2.4, 0.8, "body", top="light")
        m.merge(decal_front(-0.4, 14.5, 0.4, 15.1, 2.42, "#e6e6e6"))
        _brand_front(m, brand, -3, 2, 3, 3.2, 2.4)
        return m
    if style == "stick":
        m = rbox(-0.9, 0, -2.6, 0.9, 0.8, 2.6, 0.3, "body")
        return m.merge(box(-0.6, 0.15, -3.8, 0.6, 0.6, -2.6, "metal"))
    m = rbox(-2.9, 0, -4.8, 2.9, 1.1, 4.8, 0.9, "body", top="dark")
    m.merge(decal(-0.3, 3.8, 0.3, 4.2, 1.12, "#e6e6e6"))
    return m


def gamepad(brand=None, style="offset"):
    poly = rounded_rect(-7.5, -3.6, 7.5, 2.4, 2.4, 3)
    m = extrude(poly, 1.2, 4.2, "body")
    for sx in (-1, 1):
        m.merge(cylinder(sx * 5.6, 2.6, 2.6, 0.0, 4.0, "body", seg=12))
    sticks = ((-5.0, -1.4), (2.4, 1.0)) if style == "offset" else ((-2.4, 1.0), (2.4, 1.0))
    for x, z in sticks:
        m.merge(cylinder(x, z, 1.1, 4.2, 5.0, "dark", seg=10))
    for x, z in ((5.0, -1.4), (-2.4 if style == "offset" else -5.0, 1.0 if style == "offset" else -1.4)):
        m.merge(cylinder(x, z, 0.9, 4.2, 4.6, "dark", seg=8))
    return m


def camera(brand=None, on_monitor=False):
    m = Mesh()
    if not on_monitor:
        m.merge(cylinder(0, 0, 3.0, 0, 0.8, "body", seg=14))
        m.merge(cylinder(0, 0, 0.5, 0.8, 9.0, "metal", seg=6))
        base = 9.0
    else:
        base = 0.0
    body = rbox(-4.8, base, -1.6, 4.8, base + 3.0, 1.6, 1.2, "body")
    body.merge(disk_z(0, base + 1.5, 1.63, 1.0, 1, "glass", seg=12))
    body.merge(decal_front(2.6, base + 1.2, 3.2, base + 1.8, 1.63, "dark"))
    return m.merge(body)


def tv(brand=None, style="stand"):
    m = box(-55, 0, -2, 55, 63, 2, "dark")
    m.merge(decal_front(-53.5, 1.5, 53.5, 61.5, 2.02, "screen"))
    _brand_front(m, brand, -3.5, 0.2, 3.5, 1.3, 2.0)
    if style != "wall":
        m.move(0, 7, 0)
        for x in (-40, 40):
            m.merge(box(x - 2, 0, -9, x + 2, 1.2, 9, "metal"))
            m.merge(box(x - 1.2, 1.2, -1.2, x + 1.2, 8, 1.2, "metal"))
    return m


# ---------------------------------------------------------------- eklentiler (yalnızca "Masaya ekle"den)
def optical(brand=None, style="tray"):
    """Harici ince CD/DVD sürücüsü; 'tray' kapağı açık, içinde disk."""
    m = rbox(-7, 0, -7, 7, 1.6, 7, 0.6, "body", top="light")
    if style == "tray":
        m.merge(box(-6.2, 0.35, 7, 6.2, 0.85, 13.2, "dark"))
        m.merge(cylinder(0, 10.0, 5.9, 0.85, 0.95, "light", seg=28))
        m.merge(disk_y(0, 0.97, 10.0, 0.8, "dark", seg=12))
        m.merge(disk_y(0, 0.97, 10.0, 2.0, "metal", seg=16))
    else:
        m.merge(decal_front(-5.5, 0.7, 5.5, 0.95, 7.02, "dark"))
    m.merge(decal_front(5.2, 0.6, 5.9, 1.0, 7.03, "#e6e6e6"))
    return m


def dock(brand=None):
    m = rbox(-10, 0, -4, 10, 2.6, 4, 1.0, "metal", top="body")
    for i in range(6):
        x = -8.5 + i * 2.6
        m.merge(decal_front(x, 0.8, x + 1.6, 1.6, 4.02, "dark"))
    return m.merge(decal_front(8.2, 1.9, 8.8, 2.2, 4.03, "#e6e6e6"))


def tablet(brand=None):
    m = rbox(-13, 0, -8.5, 13, 0.8, 8.5, 1.2, "dark")
    m.merge(decal(-11, -6.8, 9, 6.8, 0.82, "screen"))
    m.merge(tube([(15.5, 0.6, -7), (15.5, 0.6, 6)], 0.55, "body", sides=6))
    return m


def vr(brand=None):
    m = rbox(-9, 0, -5, 9, 9.5, 5, 3.0, "body", seg=3)
    m.merge(decal_front(-8, 1.0, 8, 8.5, 5.02, "dark"))
    strap = [(9.5 * math.cos(math.radians(a)), 4.75, -3 - 10 * math.sin(math.radians(a))) for a in range(0, 181, 15)]
    return m.merge(tube(strap, 0.9, "dark", sides=4))


def router(brand=None):
    m = box(-11, 0, -7, 11, 3.5, 7, "body")
    for x in (-8, -3, 3, 8):
        m.merge(box(x - 0.6, 3.5, -7.6, x + 0.6, 18, -6.4, "dark"))
    for i in range(5):
        m.merge(decal_front(-7 + i * 3, 2.0, -6.4 + i * 3, 2.4, 7.02, "#e6e6e6"))
    return m


def macropad(brand=None):
    m = rbox(-7, 0, -5, 7, 2.4, 5, 1.0, "body")
    for r in range(3):
        for c in range(5):
            x, z = -6 + c * 2.5, -3.6 + r * 2.5
            m.merge(box(x + 0.1, 2.4, z + 0.1, x + 2.1, 3.0, z + 2.1, "key"))
    return m


def lamp(brand=None):
    m = cylinder(0, 0, 7.0, 0, 1.5, "body", seg=18)
    m.merge(tube([(0, 1.5, -4), (0, 24, -8), (0, 38, 6)], 0.7, "metal", sides=5))
    m.merge(cylinder(0, 9.0, 5.0, 33.0, 37.0, "body", seg=16))
    m.merge(tube([(0, 38, 6), (0, 37, 9)], 0.7, "metal", sides=5))
    return m.merge(Mesh().face([(x, 32.97, z) for x, z in reversed(ellipse(0, 9.0, 4.2, 4.2, 16))], "#e6e6e6",
                               hint=(0, 40, 9), decal=True))


def cardreader(brand=None):
    m = rbox(-3, 0, -4, 3, 1.2, 4, 0.6, "body")
    return m.merge(decal_front(-2.2, 0.4, 2.2, 0.7, 4.02, "dark"))


def other(brand=None):
    return rbox(-4, 0, -3, 4, 2.2, 3, 0.8, "body")


def side_table(z0, z1, x0, x1):
    return rbox(x0, -2.4, z0, x1, 0, z1, 1.5, "desk")


def desk(w=160.0, d=75.0):
    return rbox(-w / 2, -2.6, -d / 2, w / 2, 0, d / 2, 2.0, "desk", seg=3)


BUILDERS = {"hub": hub, "camera": camera, "dock": dock, "tablet": tablet, "vr": vr, "router": router,
            "macropad": macropad, "lamp": lamp, "cardreader": cardreader, "other": other}
STYLED = {"monitor": monitor, "keyboard": keyboard, "mouse": mouse, "headset": headset, "microphone": microphone,
          "speaker": speaker, "phone": phone, "gamepad": gamepad, "tv": tv, "storage": storage, "optical": optical}


def build(kind, dev=None, **kw):
    """Türün modeli (yerel koordinat), dev['style'] (ya da ada göre) biçimiyle. Bilinmeyen tür → 'other'."""
    dev = dev or {}
    brand = dev.get("brand")
    style = style_of(kind, dev)
    if kind == "printer":
        return printer(brand, dev.get("connected", True), style)
    if kind == "printer3d":
        info = dev.get("bediz") or {}
        return printer3d(style, brand or "bambu", info.get("progress"), info.get("light"),
                         bool(info.get("ams")) and style == "enclosed" and "lite" not in str(info.get("ams")).lower())
    if kind == "camera":
        return camera(brand, kw.get("on_monitor", False))
    if kind in STYLED:
        return STYLED[kind](brand, style)
    return BUILDERS.get(kind, other)(brand)
