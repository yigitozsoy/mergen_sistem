"""Masa yerleşimi: cihazları türe göre yuvalara koyar, girişleri bilgisayara dağıtır, kabloları (masada yatan ince
tüp) ve kablosuz bağlantıları (havada kesikli yay — çizimi sahnede) üretir.

Yuva = (yer, x, z, yaw°): yer "desk" masa, "L"/"R" masanın solundaki / sağındaki sehpa (x yok sayılır; sıra
numarası z'de), "wall" arka duvar, "monitor" monitörün üstü. Aynı türden ikincisi bir sonraki boş yuvaya gider.
Bilgisayar dizüstü (ortada) ya da kasa (masanın sağ arkasında, cam yanı ortaya bakar) olabilir."""
import math

from ..widgets.scene3d import Mesh, Model, add, box, quad_bezier, rot_y, tube
from . import models as M

DESK_W, DESK_D = 160.0, 75.0
TABLE_X, TABLE_W, TABLE_D = 112.0, 50.0, 50.0
WALL_Z, WALL_Y, TV_SCALE = -56.0, 50.0, 0.58
LAPTOP_Z = 2.0
LID_TOP = (0.0, 24.2, -19.0 + LAPTOP_Z)
TOWER_POS = (60.0, 0.0, -14.0)
CABLE_R = 0.26
BACK_KINDS = ("hdmi", "dp", "minidp", "lan")        # dizüstünde arkada duran girişler

SPOTS = {
    "monitor": [("desk", 0, -26, 0), ("desk", -50, -22, 20), ("desk", 50, -22, -20)],
    "keyboard": [("desk", 0, 25, 0), ("desk", -40, 27, 4)],
    "mouse": [("desk", 30, 26, -8), ("desk", 44, 27, -4)],
    "headset": [("desk", -62, 4, 30), ("desk", -62, 26, 30)],
    "earbuds": [("desk", 67, 15, -14), ("desk", 47, 31, 0), ("desk", -46, 31, 10)],
    "speaker": [("desk", -40, -29, 20), ("desk", 37, -31, -20), ("desk", -55, -25, 20), ("desk", 72, 26, 0)],
    "phone": [("desk", 58, 22, -14), ("desk", 70, 6, -8), ("desk", -40, 29, 10)],
    # büyük cihazlar masanın yanındaki sehpalarda: yazıcılar sağda, 3B yazıcı ve TV solda
    "printer": [("R", 0, 0, -10), ("R", 0, 1, -10), ("R", 0, 2, -10), ("L", 0, 2, 10)],
    "printer3d": [("L", 0, 0, 10), ("L", 0, 2, 10), ("R", 0, 2, -10), ("R", 0, 3, -10)],
    "tv": [("L", 0, 1, 25), ("R", 0, 1, -25), ("L", 0, 3, 25), ("wall", 0, 0, 0)],
    "hub": [("desk", 27, 3, 0), ("desk", -27, 3, 180)],
    "dock": [("desk", -28, -12, 10), ("desk", 28, -12, -10)],
    "storage": [("desk", -27, 15, 10), ("desk", -38, 10, 6)],
    "optical": [("desk", -30, 13, 8), ("desk", 44, 8, -8)],
    "cardreader": [("desk", -22, 13, 0), ("desk", 22, 13, 0)],
    "gamepad": [("desk", -46, 27, 12), ("desk", 48, 10, -8)],
    "tablet": [("desk", -44, 22, 6), ("desk", 48, 10, -6)],
    "macropad": [("desk", -24, 27, 6), ("desk", 47, 12, -6)],
    "vr": [("desk", -66, 26, 20), ("desk", 66, 4, -20)],
    "router": [("desk", -66, -26, 15), ("R", 0, 2, 0)],
    "lamp": [("desk", -70, -28, 30), ("desk", 72, -28, -30)],
    "camera": [("monitor", 0, 0, 0), ("desk", -22, -24, 10)],
    "microphone": [("desk", -27, -22, 15), ("desk", 22, -22, -15)],
    "other": [("desk", -66, 30, 0), ("desk", 66, 32, 0), ("desk", -52, 32, 0), ("desk", 52, 33, 0)],
}
OVERFLOW = [("desk", -68, 20, 0), ("desk", 68, 14, 0), ("L", 0, 0, 0), ("R", 0, 0, 0), ("L", 0, 1, 0),
            ("R", 0, 1, 0), ("L", 0, 2, 0), ("R", 0, 2, 0), ("L", 0, 3, 0), ("R", 0, 3, 0)]
WIRED = ("usb", "display", "wireless")


class Placed:
    def __init__(self, dev, kind, spot, pos, yaw, mesh):
        self.dev, self.kind, self.spot, self.pos, self.yaw, self.mesh = dev, kind, spot, pos, yaw, mesh

    def world(self, local):
        return add(rot_y(local, math.radians(self.yaw)), self.pos)


def _spot_key(s):
    return (s[0], s[1], s[2]) if s[0] in ("desk", "wall", "monitor") else (s[0], s[2])


def _spot_pos(s, monitor=None):
    where, x, z, yaw = s
    if where in ("L", "R"):
        sx = -1 if where == "L" else 1
        return (sx * TABLE_X, 0.0, -z * (TABLE_D + 4)), yaw
    if where == "wall":
        return (x, WALL_Y, WALL_Z), 0
    if where == "monitor":
        if monitor is None:
            return None, 0
        return monitor.world((0.0, 46.6, -0.9)), monitor.yaw
    return (float(x), 0.0, float(z)), yaw


def spot_kind(d):
    kind = d.get("kind") if d.get("kind") in M.KINDS else "other"
    if kind == "headset" and M.style_of("headset", d) == "earbuds":
        return "earbuds"
    return kind


def place(devices, tower=False):
    """Cihazları yuvalara koy. 'slot' (Yer değiştir) o türün boş yuvalarından kaçıncısına gideceğini seçer."""
    used = set()
    if tower:                                           # kasanın kapladığı yuvalar dolu sayılır
        used |= {("desk", x, z) for x, z in ((72, -28), (70, 6), (66, 4), (50, -22), (48, 10), (47, 12), (44, 8))}
    placed = []
    order = sorted(devices, key=lambda d: (0 if d.get("kind") == "monitor" else 1, not d.get("connected", True)))
    monitor = None
    for d in order:
        kind = d.get("kind") if d.get("kind") in M.KINDS else "other"
        skind = spot_kind(d)
        spots = [s for s in SPOTS.get(skind, SPOTS["other"]) if s[0] != "monitor" or monitor is not None]
        free = [s for s in spots if _spot_key(s) not in used]
        if not free:
            free = [s for s in OVERFLOW if _spot_key(s) not in used]
        if not free:
            continue
        s = free[int(d.get("slot") or 0) % len(free)]
        used.add(_spot_key(s))
        pos, yaw = _spot_pos(s, monitor)
        if pos is None:
            continue
        mesh = M.build(kind, d, on_monitor=s[0] == "monitor")
        if kind == "tv":
            mesh.scale(TV_SCALE)
        p = Placed(d, kind, s, pos, yaw, mesh)
        mesh.turn_y(yaw).move(*pos)
        placed.append(p)
        if kind == "monitor" and monitor is None:
            monitor = p
    return placed


def assign_ports(ports, placed, tower=False):
    """Girişlerin yeri (şematik; Windows bildirmez). Kasada hepsi arkada. Dizüstünde ekran / ağ girişleri arkada,
    gerisi bağlı cihaz hangi yandaysa o yanda. → [(port, yan, konum)]"""
    if tower:
        return [(p, "back", i) for i, p in enumerate(ports)]
    votes = {}
    for p in placed:
        port = p.dev.get("_port")
        if port is None:
            continue
        votes.setdefault(id(port), [0, 0])[0 if p.pos[0] < 0 else 1] += 1
    left, right, free, back = [], [], [], []
    for port in ports:
        if port.get("kind") in BACK_KINDS:
            back.append(port)
            continue
        v = votes.get(id(port))
        if not v or v[0] == v[1]:
            free.append(port)
        else:
            (left if v[0] > v[1] else right).append(port)
    for port in free:
        (left if len(left) <= len(right) else right).append(port)
    out = []
    for side, lst in (("left", left), ("right", right)):
        step = min(2.6, 19.0 / max(1, len(lst)))
        z0 = -step * (len(lst) - 1) / 2 + 1.0
        for i, port in enumerate(lst):
            out.append((port, side, z0 + i * step))
    step = 3.0
    x0 = 6.0                                           # arkada sağa yakın (menteşenin ortası boş)
    for i, port in enumerate(back):
        out.append((port, "back", x0 + i * step))
    return out


def _plug(p):
    """Cihazın kablosunun çıktığı nokta."""
    if p.kind == "mouse":
        return p.world((0.0, 0.8, -6.0))
    if p.kind == "monitor":                             # panelin arkası
        return p.world((0.0, 14.0, -2.6))
    if p.kind == "hub":                                 # bilgisayara bakan yanından
        return p.world((-1.7, 0.65, 0.0))
    if p.kind == "headset":
        return p.world((10.5, 15.0, 0.0)) if M.style_of("headset", p.dev) != "earbuds" else p.world((0, 0.4, -1.2))
    depth = {"keyboard": 6.6, "storage": 4.8, "gamepad": 3.6, "printer": 14, "speaker": 5.2, "microphone": 5.0,
             "camera": 1.6, "dock": 4.0, "optical": 7.0, "macropad": 5.0, "tablet": 8.5}.get(p.kind, 2.0)
    return p.world((0.0, 0.6, -depth))


def _cable(a, b, side):
    """a cihazdan b girişine: masaya iner, girişin önüne gelir, girişe girer."""
    if side == "back":
        e = (b[0], 0.35, b[2] - 4.5)
    elif side in ("left", "right"):
        e = (b[0] + (5.0 if side == "right" else -5.0), 0.35, b[2])
    else:
        e = (b[0], 0.35, b[2] + 4)
    a0 = (a[0], 0.35, a[2])
    path = [a] if abs(a[1] - 0.35) > 0.3 else []
    if side in ("left", "right") and a0[0] * e[0] < 0 and abs(a0[0]) > 18 and abs(e[0]) > 15:
        zb = -20.0                                      # öbür yana: gövdenin altından değil arkasından
        mid = (0.0, 0.35, zb)
        path += quad_bezier(a0, (a0[0], 0.35, zb), mid, 8)[:-1] + quad_bezier(mid, (e[0], 0.35, zb), e, 8)
    elif side == "back":
        path += quad_bezier(a0, (a0[0], 0.35, e[2]), e, 8)
    else:
        path += quad_bezier(a0, (e[0], 0.35, a0[2]), e, 10)
    if abs(e[1] - b[1]) > 3:                            # kasada giriş yukarıda: arka panelden dik çık
        path.append((b[0], b[1], e[2]))
    path.append(b)
    return path


def pc_form(data):
    f = data.get("pc_form") or "auto"
    if f == "auto":
        return "laptop" if data.get("is_laptop", True) else "tower"
    return f


def build_scene(data, label_fn=None, sub_fn=None):
    """Tüm sahne: masa, sehpalar, bilgisayar, cihazlar, kablolar. → (models, links, port_pos)
    links: [(tür "bluetooth"/"wifi"/"24", başlangıç, bitiş, cihaz_id)] — havada çizilecek kesikli yaylar.
    data'da isteğe bağlı: pc_form ("auto"/"laptop"/"tower"), cooling ("air"/"liquid"), ram_sticks,
    show_cables / show_links (False = çizme)."""
    form = pc_form(data)
    tower = form == "tower"
    placed = place(list(data.get("external", [])), tower)
    models = [Model("desk", M.desk(DESK_W, DESK_D), selectable=False, layer=0)]
    for side in ("L", "R"):
        rows = [p.spot[2] for p in placed if p.spot[0] == side]
        if rows:
            sx = -1 if side == "L" else 1
            z1 = TABLE_D / 2
            z0 = -max(rows) * (TABLE_D + 4) - TABLE_D / 2
            x0 = sx * TABLE_X - TABLE_W / 2
            models.append(Model("table_" + side, M.side_table(z0, z1, x0, x0 + TABLE_W), selectable=False, layer=0))
    gpus = data.get("gpus", [])
    gpu_brands = [g.get("brand") for g in gpus if g.get("brand")]
    ports = assign_ports(data.get("ports", []), placed, tower)
    if tower:
        dgpu = next((b for b in gpu_brands if b in ("nvidia", "amd")), None) or (gpu_brands[0] if gpu_brands else None)
        mesh, port_pos = M.tower(ports, dgpu, data.get("ram_sticks") or 2, data.get("cooling") or "air",
                                 data.get("cpu_brand"))
        mesh.move(*TOWER_POS)
        port_pos = {k: add(v, TOWER_POS) for k, v in port_pos.items()}
        lid_top = (TOWER_POS[0], 46.0, TOWER_POS[2])
    else:
        mesh, port_pos = M.laptop(ports, data.get("cpu_brand"), gpu_brands, internal=data.get("internal"))
        mesh.move(0, 0, LAPTOP_Z)
        port_pos = {k: (v[0], v[1], v[2] + LAPTOP_Z) for k, v in port_pos.items()}
        lid_top = LID_TOP
    models.append(Model("laptop", mesh, pick="screen"))
    hub = next((p for p in placed if p.kind == "hub" and p.dev.get("connected", True)), None)
    hub_i = 0
    cables = Mesh()
    links = []
    for p in placed:
        d = p.dev
        on = d.get("connected", True) and not d.get("manual")
        label = label_fn(d) if label_fn else d.get("name")
        sub = sub_fn(d) if sub_fn else None
        lo, hi = p.mesh.bounds()
        top = hi[1]
        anchor = ((lo[0] + hi[0]) / 2, top + 2.5, (lo[2] + hi[2]) / 2)
        models.append(Model(d.get("id") or id(d), p.mesh, pick=("device", d), label=label, sub=sub,
                            ghost=not d.get("connected", True) and not d.get("manual"), anchor=anchor))
        if not on:
            continue
        conn = d.get("connection")
        port = d.get("_port")
        end, side = None, None
        if d.get("behind_hub") and hub is not None and p is not hub and conn in WIRED:
            end = hub.world((1.7, 0.65, -2.7 + (hub_i % 3) * 2.6))     # çoklayıcının dış yanındaki girişler
            side = "right" if end[0] > hub.pos[0] else "left"
            hub_i += 1
        elif port is not None and id(port) in port_pos:
            end = port_pos[id(port)]
            side = "back" if tower or port.get("kind") in BACK_KINDS else ("left" if end[0] < 0 else "right")
        if conn == "wireless":
            if end is not None:
                if side in ("left", "right"):          # alıcı (dongle) girişte
                    sx = -1 if side == "left" else 1
                    cables.merge(box(min(end[0], end[0] + sx * 1.4), 0.55, end[2] - 0.6,
                                     max(end[0], end[0] + sx * 1.4), 1.25, end[2] + 0.6, "dark"))
                    end = (end[0] + sx * 1.4, 0.9, end[2])
                links.append(("24", (anchor[0], top, anchor[2]), end, d.get("id")))
            continue
        if conn in ("usb", "display") and (end is not None or port_pos):
            if end is None:                             # giriş bilinmiyor: yakın yana
                if tower:
                    side, end = "back", (TOWER_POS[0], 30.0, TOWER_POS[2] - 22.53)
                else:
                    side = "left" if p.pos[0] < 0 else "right"
                    end = (-18.03 if side == "left" else 18.03, 0.9, LAPTOP_Z)
            cables.merge(tube(_cable(_plug(p), end, side), CABLE_R, "cable", sides=4))
        elif conn in ("bluetooth", "network"):
            links.append(("bluetooth" if conn == "bluetooth" else "wifi", (anchor[0], top, anchor[2]), lid_top,
                          d.get("id")))
    if cables.f and data.get("show_cables", True):
        models.append(Model("cables", cables, selectable=False, layer=1))
    if not data.get("show_links", True):
        links = []
    return models, links, port_pos
