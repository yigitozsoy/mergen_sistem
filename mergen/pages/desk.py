"""Sekme — Cihazlar: masadan bakıyormuş gibi bir çalışma ortamı. Ortada dizüstü / bilgisayar silüeti (kamera,
mikrofonlar, ekran, klavye, dokunmatik yüzey, yan girişler), çevresinde bağlı cihazların kartları ve kartlardan
bilgisayara giden bağlantı çizgileri (düz = kablo, kesikli = Bluetooth / 2.4 GHz / ağ). Bir karta, girişe ya da
silüetin bir parçasına tıklayınca sağda ayrıntı + ayarlar açılır (ses düzeyi ve deneme, mikrofon düzeyi, kamera
önizlemesi, fare / klavye hızı, klavye ışığı, Wi-Fi sinyali, giriş sürümleri, sürücü / üretici yazılımı).

İki görünüm: 3B masa (desk3d/view.py, varsayılan) ve 2B şema (DeskScene); ikisi de aynı picked(tür, veri) sinyalini
yayar. bediz'in 3B yazıcı durum dosyaları salt okunur eklenir; Windows'un göremediği şeyler "Masaya ekle" ile elle
eklenir (tercih: desk_items).

Girişlerin gövdenin hangi yanında olduğu Windows'a bildirilmez → yerleşim şematiktir. Veriler arka planda toplanır."""
import os
import threading
import time
import uuid

from PyQt6.QtCore import QObject, QPointF, QRectF, QSize, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QColor, QDesktopServices, QFont, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QMenu, QPushButton, QScrollArea,
                             QSlider, QSplitter, QStackedWidget,
                             QToolTip, QVBoxLayout, QWidget)

from .. import actions, icons
from ..config import log_error, prefs
from ..i18n import t
from ..theme import color, theme
from .base import Page

KIND_ICON = {"monitor": "monitor_icon", "camera": "camera", "headset": "headset", "speaker": "speaker",
             "microphone": "mic", "mouse": "mouse", "keyboard": "keyboard", "gamepad": "gamepad", "storage": "usb_drive",
             "phone": "phone", "hub": "hub", "printer": "printer", "printer3d": "printer", "tv": "tv",
             "optical": "volume_disk", "dock": "hub", "tablet": "touchpad", "vr": "visibility", "router": "network",
             "macropad": "keyboard", "lamp": "sun", "cardreader": "sd_card", "other": "usb"}
ZONE = {"monitor": "top", "camera": "top", "tv": "top", "headset": "left", "speaker": "left", "microphone": "left",
        "phone": "left", "mouse": "right", "gamepad": "right", "storage": "right", "hub": "right",
        "keyboard": "bottom", "printer": "bottom", "printer3d": "bottom", "optical": "right", "dock": "right",
        "tablet": "bottom", "vr": "left", "router": "top", "macropad": "bottom", "lamp": "top", "cardreader": "right",
        "other": "bottom"}
PORT_SHORT = {"usb_a": "USB-A", "usb_c": "USB-C", "thunderbolt": "TB", "hdmi": "HDMI", "dp": "DP", "minidp": "mDP",
              "audio": "3.5", "mic": "MIC", "sd": "SD", "lan": "LAN", "other": "•"}
SETTINGS = {"mouse": "ms-settings:mousetouchpad", "keyboard": "ms-settings:typing", "headset": "ms-settings:sound",
            "speaker": "ms-settings:sound", "microphone": "ms-settings:sound", "camera": "ms-settings:camera",
            "monitor": "ms-settings:display", "printer": "ms-settings:printers", "phone": "ms-settings:mobile-devices",
            "gamepad": "ms-settings:devices", "storage": "ms-settings:storagesense"}
CARD_W, CARD_H = 210, 62
MANUAL_KINDS = ("printer3d", "printer", "speaker", "headset", "microphone", "monitor", "keyboard", "mouse", "camera",
                "phone", "gamepad", "storage", "optical", "hub", "dock", "cardreader", "tablet", "macropad", "vr",
                "router", "lamp", "tv", "other")
PRINTER3D_MODELS = ("P1S", "X1C", "P1P", "A1", "A1 mini")
P3_STATES = ("printing", "preparing", "paused", "finished", "failed", "idle", "offline")


def manual_items():
    """Elle eklenen masa öğeleri (tercih desk_items) → cihaz kayıtları."""
    out = []
    for it in prefs.get("desk_items", []) or []:
        if not isinstance(it, dict) or not it.get("id"):
            continue
        kind = it.get("kind") if it.get("kind") in MANUAL_KINDS else "other"
        out.append({"id": "manual:" + it["id"], "kind": kind, "name": it.get("name") or t("desk_kind_" + kind),
                    "connection": "manual", "connected": True, "manual": True, "printer_model": it.get("model"),
                    "slot": it.get("slot", 0), "members": [],
                    "brand": "bambu" if kind == "printer3d" and it.get("model") in PRINTER3D_MODELS else None})
    return out


def add_manual_item(kind, name, model=None):
    items = list(prefs.get("desk_items", []) or [])
    it = {"id": uuid.uuid4().hex[:10], "kind": kind, "name": name}
    if model:
        it["model"] = model
    items.append(it)
    prefs.set("desk_items", items)
    return it


def remove_manual_item(ident):
    ident = ident.split(":", 1)[-1]
    prefs.set("desk_items", [it for it in prefs.get("desk_items", []) or [] if it.get("id") != ident])


def move_manual_item(ident):
    ident = ident.split(":", 1)[-1]
    items = [dict(it) for it in prefs.get("desk_items", []) or []]
    for it in items:
        if it.get("id") == ident:
            it["slot"] = int(it.get("slot", 0)) + 1
    prefs.set("desk_items", items)


def device_label(d):
    """3B sahnedeki ad: Type-C girişe takılı çoklayıcı "USB-C çoklayıcı" (yonga adı "Generic SuperSpeed USB Hub"
    gibi bir şey söylemez)."""
    if d.get("kind") == "hub" and (d.get("_port") or {}).get("kind") in ("usb_c", "thunderbolt"):
        return t("desk_hub_typec")
    return d.get("name")


def duration(minutes):
    if minutes is None:
        return None
    h, m = divmod(int(minutes), 60)
    return t("desk_hm", h=h, m=m) if h else t("desk_m", m=m)


def label_sub(d):
    """3B sahnede etiketin (ve kartın) ikinci satırı."""
    if d.get("manual"):
        return t("desk_manual")
    b = d.get("bediz")
    if b:
        st = t("desk_p3_" + b["state"]) if b.get("state") in P3_STATES else b.get("caption") or ""
        parts = [st]
        if b.get("progress") is not None:
            parts.append(f"%{b['progress']}")
        if b.get("remaining"):
            parts.append(duration(b["remaining"]))
        return " · ".join(x for x in parts if x)
    if not d.get("connected", True):
        return t("desk_not_connected")
    if d.get("battery") is not None:
        return f"%{d['battery']}"
    if d.get("problem"):
        return t("desk_driver_problem")
    return None
BRAND_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets", "brands")


class _Bridge(QObject):
    done = pyqtSignal(object)


def _pill(text, slot, tip=None):
    b = QPushButton(text.replace("&", "&&"))
    b.setObjectName("Pill")
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if tip:
        b.setToolTip(tip)
    b.clicked.connect(lambda _c=False: slot())
    return b


def open_url(url):
    """Varsayılan tarayıcıda (actions.open_url; Edge'e zorlamaz); olmazsa Qt."""
    if not url:
        return
    try:
        if actions.open_url(url):
            return
    except Exception as e:
        log_error(f"desk open_url: {e!r}")
    QDesktopServices.openUrl(QUrl(url))


# ---- masa özelleştirme (tercihler): desk_styles {id: biçim}, desk_slots {id: n}, desk_hidden {id: ad},
#      desk_pc {"form": auto/laptop/tower, "cooling": air/liquid}, desk_show {"labels", "cables", "links"}
def _pref_dict(key):
    v = prefs.get(key, {}) or {}
    return dict(v) if isinstance(v, dict) else {}


def set_style(ident, style):
    st = _pref_dict("desk_styles")
    if style:
        st[ident] = style
    else:
        st.pop(ident, None)
    prefs.set("desk_styles", st)


def move_device(ident):
    sl = _pref_dict("desk_slots")
    sl[ident] = int(sl.get(ident, 0)) + 1
    prefs.set("desk_slots", sl)


def hide_device(ident, name, hidden=True):
    h = _pref_dict("desk_hidden")
    if hidden:
        h[ident] = name or ident
    else:
        h.pop(ident, None)
    prefs.set("desk_hidden", h)


def pc_pref():
    p = _pref_dict("desk_pc")
    return {"form": p.get("form", "auto"), "cooling": p.get("cooling", "air")}


def set_pc_pref(**kw):
    p = pc_pref()
    p.update(kw)
    prefs.set("desk_pc", p)


def show_pref():
    s = _pref_dict("desk_show")
    return {k: bool(s.get(k, True)) for k in ("labels", "cables", "links")}


def compose(raw):
    """Toplanan veri + elle eklenenler + kullanıcının masa özelleştirmeleri → sahnelerin verisi."""
    styles, slots, hidden = _pref_dict("desk_styles"), _pref_dict("desk_slots"), _pref_dict("desk_hidden")
    data = dict(raw)
    ext = []
    for d in list(raw.get("external", [])) + manual_items():
        if d.get("id") in hidden:
            continue
        d = dict(d)
        if d.get("id") in styles:
            d["style"] = styles[d["id"]]
        if d.get("id") in slots and not d.get("manual"):
            d["slot"] = slots[d["id"]]
        ext.append(d)
    data["external"] = ext
    pc, show = pc_pref(), show_pref()
    data["pc_form"], data["cooling"] = pc["form"], pc["cooling"]
    data["show_cables"], data["show_links"] = show["cables"], show["links"]
    return data


class BrandBadge(QPushButton):
    """Marka rozeti (marka renginde yazı rozeti; assets/brands/<anahtar>.png varsa o resim). Tıklayınca üreticinin
    sürücü / destek sayfası tarayıcıda açılır."""

    def __init__(self, key, product=None, parent=None):
        super().__init__(parent)
        from ..collect import brands
        b = brands.info(key) or {"name": key, "color": "#6d6d6d"}
        self.url = brands.driver_url(key, product)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(t("desk_brand_tip", b=b["name"]) + "\n" + self.url)
        self.clicked.connect(lambda _c=False: open_url(self.url))
        img = next((os.path.join(BRAND_DIR, key + e) for e in (".png", ".svg")
                    if os.path.exists(os.path.join(BRAND_DIR, key + e))), None)
        if img:
            from PyQt6.QtGui import QIcon
            self.setIcon(QIcon(img))
            self.setIconSize(QSize(48, 16))
            self.setStyleSheet("QPushButton { background: transparent; border: none; padding: 0 2px; }")
        else:
            self.setText(b["name"])
            f = self.font()
            f.setBold(True)
            f.setPointSizeF(max(6.5, f.pointSizeF() - 1.5))
            self.setFont(f)
            self.setStyleSheet(f"QPushButton {{ background: {b['color']}; color: #ffffff; border: none; "
                               f"border-radius: 4px; padding: 1px 6px; }} QPushButton:hover {{ border: 1px solid "
                               f"#ffffff; }}")
        self.setFixedHeight(18)
        self.setFixedWidth(self.sizeHint().width())


class DeviceCard(QFrame):
    clicked = pyqtSignal(object)

    def __init__(self, dev, parent=None):
        super().__init__(parent)
        self.dev = dev
        self.selected = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(CARD_W, CARD_H)
        g = QGridLayout(self)
        g.setContentsMargins(10, 7, 8, 7)
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(1)
        self.ic = QLabel()
        self.ic.setFixedSize(26, 26)
        g.addWidget(self.ic, 0, 0, 2, 1, Qt.AlignmentFlag.AlignVCenter)
        self.name = QLabel()
        self.name.setObjectName("RowValue")
        g.addWidget(self.name, 0, 1, 1, 2)
        self.sub = QLabel()
        self.sub.setObjectName("Secondary")
        g.addWidget(self.sub, 1, 1)
        g.setColumnStretch(1, 1)
        bw = 0
        if dev.get("brand"):
            badge = BrandBadge(dev["brand"], dev.get("name"))
            bw = badge.width() + 8
            g.addWidget(badge, 1, 2, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.name.setText(self.name.fontMetrics().elidedText(device_label(dev) or "—", Qt.TextElideMode.ElideRight,
                                                             CARD_W - 62))
        self.name.setToolTip(dev.get("name") or "")
        self.sub.setText(self.sub.fontMetrics().elidedText(self._subline(), Qt.TextElideMode.ElideRight,
                                                           CARD_W - 62 - bw))
        self.restyle()

    def _subline(self):
        d = self.dev
        if d.get("manual") or d.get("bediz"):
            return label_sub(d) or ""
        parts = [t("desk_conn_" + d.get("connection", "other"))]
        if d.get("battery") is not None:
            parts.append(f"%{d['battery']}")
        if not d.get("connected", True):
            parts.append(t("desk_not_connected"))
        elif d.get("problem"):
            parts.append(t("desk_driver_problem"))
        return " · ".join(parts)

    def restyle(self):
        dim = not self.dev.get("connected", True)
        border = color("text2") if self.selected else color("divider")
        self.setStyleSheet(f"DeviceCard {{ background: {color('card')}; border: 1px solid {border}; "
                           f"border-radius: 10px; }}")
        self.ic.setPixmap(icons.icon(KIND_ICON.get(self.dev.get("kind"), "usb"),
                                     color("text3") if dim else color("text"), 24).pixmap(24, 24))
        eff = None
        if dim:
            from PyQt6.QtWidgets import QGraphicsOpacityEffect
            eff = QGraphicsOpacityEffect(self)
            eff.setOpacity(0.55)
        self.setGraphicsEffect(eff)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.dev)


class DeskScene(QWidget):
    """Silüet + kartlar + çizgiler. Kartlar alt pencere; silüet ve çizgiler paintEvent'te (önce çizgiler, üstüne
    bilgisayar: çizgiler gövdenin altından geçmez, kenarında biter)."""
    picked = pyqtSignal(str, object)        # tür ("device", "port", "internal", "wifi", "bluetooth", "screen"), veri

    def __init__(self, parent=None):
        super().__init__(parent)
        self.data = None
        self.cards = []
        self.zones = {}
        self.hot = []                # [(QRectF, tür, veri, ipucu)]
        self.sel = None
        self.setMouseTracking(True)
        self.setMinimumSize(880, 660)

    # ---- veri
    def set_data(self, data):
        self.data = data
        for c in self.cards:
            c.setParent(None)
            c.deleteLater()
        self.cards = []
        for d in data.get("external", []):
            c = DeviceCard(d, self)
            c.clicked.connect(lambda dev: self.picked.emit("device", dev))
            c.show()
            self.cards.append(c)
        self._mark()
        self._layout()
        self.update()

    def select(self, kind, ident):
        self.sel = (kind, ident)
        self._mark()
        self.update()

    def _mark(self):
        for c in self.cards:
            c.selected = self.sel == ("device", c.dev.get("id"))
            c.restyle()

    def restyle(self):
        for c in self.cards:
            c.restyle()
        self.update()

    # ---- yerleşim
    def _laptop_rect(self):
        w, h = self.width(), self.height()
        lw = min(w - 2 * (CARD_W + 90), 520, (h - 2 * (CARD_H + 70)) / 0.98)
        lw = max(300, lw)
        lh = lw * 0.98
        return QRectF((w - lw) / 2, (h - lh) / 2 + 10, lw, lh)

    def _layout(self):
        if not self.cards:
            return
        L = self._laptop_rect()
        w, h = self.width(), self.height()
        zones = {"top": [], "left": [], "right": [], "bottom": []}
        hub_zone = [ZONE.get(c.dev.get("kind"), "bottom") for c in self.cards
                    if c.dev.get("behind_hub") and c.dev.get("kind") != "hub"]
        hub_zone = next((z for z in hub_zone if z in ("left", "right")), None)
        for c in self.cards:                    # çoklayıcı, arkasındaki cihazların yanında dursun
            z = hub_zone if c.dev.get("kind") == "hub" and hub_zone else ZONE.get(c.dev.get("kind"), "bottom")
            zones[z].append(c)
        gap = 12
        cap_side = max(1, int((h - 2 * (CARD_H + 30)) // (CARD_H + gap)))
        cap_row = max(1, int((w - 40) // (CARD_W + gap)))
        for z, other in (("left", "bottom"), ("right", "bottom"), ("top", "left"), ("bottom", "right"),
                         ("right", "top"), ("left", "top")):
            cap = cap_side if z in ("left", "right") else cap_row
            while len(zones[z]) > cap and len(zones[other]) < (cap_side if other in ("left", "right") else cap_row):
                zones[other].append(zones[z].pop())
        mx = max(16, (L.left() - CARD_W) / 2 - 20)
        for z in ("left", "right"):
            cs = zones[z]
            tot = len(cs) * CARD_H + (len(cs) - 1) * gap
            y0 = L.top() + L.height() * 0.6 - tot / 2
            y0 = max(CARD_H + 30, min(y0, h - CARD_H - 30 - tot))
            x = mx if z == "left" else w - mx - CARD_W
            for i, c in enumerate(cs):
                c.move(int(x), int(y0 + i * (CARD_H + gap)))
        for z in ("top", "bottom"):
            cs = zones[z]
            tot = len(cs) * CARD_W + (len(cs) - 1) * gap
            x0 = (w - tot) / 2
            y = 8 if z == "top" else h - CARD_H - 8
            for i, c in enumerate(cs):
                c.move(int(x0 + i * (CARD_W + gap)), int(y))
        self.zones = {c: z for z, cs in zones.items() for c in cs}

    def resizeEvent(self, e):
        self._layout()
        super().resizeEvent(e)

    def _assign_sides(self, ports):
        """Girişleri gövdenin sol / sağ kenarına dağıt: bağlı cihazların kartları çoğunlukla hangi yandaysa o yana
        (şematik; Windows girişin yerini bildirmez)."""
        votes = {}
        for c in self.cards:
            p = c.dev.get("_port")
            if p is None or c.dev.get("connection") not in ("usb", "wireless", "display"):
                continue
            z = self.zones.get(c, "bottom")
            if z == "top":
                continue
            left = z == "left" or (z == "bottom" and c.geometry().center().x() < self.width() / 2)
            votes.setdefault(id(p), [0, 0])[0 if left else 1] += 1
        left, right, free = [], [], []
        for p in ports:
            v = votes.get(id(p))
            if not v or v[0] == v[1]:
                free.append(p)
            else:
                (left if v[0] > v[1] else right).append(p)
        for p in free:
            (left if len(left) <= len(right) else right).append(p)
        return left, right

    def _geometry(self):
        """Bilgisayar parçalarının, girişlerin ve amblemlerin yerleri (çizimden önce: çizgiler bunlara bağlanır)."""
        L = self._laptop_rect()
        sh = L.height() * 0.56
        scr = QRectF(L.left() + L.width() * 0.06, L.top(), L.width() * 0.88, sh)
        top_y = scr.bottom() + 4
        deck_h = L.bottom() - top_y
        g = {"L": L, "scr": scr, "top_y": top_y, "deck_h": deck_h, "ports": {}, "emblems": {}}
        left, right = self._assign_sides(self.data.get("ports", []))
        for side, lst in (("left", left), ("right", right)):
            step = min(26.0, (deck_h * 0.82) / max(1, len(lst)))
            for i, port in enumerate(lst):
                y = top_y + deck_h * 0.1 + i * step
                frac = (y - top_y) / max(1, deck_h)
                edge = (L.left() + L.width() * 0.03 * (1 - frac)) if side == "left" else \
                    (L.right() - L.width() * 0.03 * (1 - frac))
                r = QRectF(edge - 40 if side == "left" else edge + 4, y, 36, 17)
                g["ports"][id(port)] = (r, side, port)
        x = scr.left()
        fm = self.fontMetrics()
        wifi = (self.data.get("wifi") or [None])[0]
        inner = self.data.get("internal", {})
        if wifi or inner.get("wifi"):
            txt = f"Wi-Fi {wifi['rssi_dbm']} dBm" if wifi and wifi.get("rssi_dbm") is not None else "Wi-Fi"
            w = fm.horizontalAdvance(txt) + 38
            g["emblems"]["wifi"] = (QRectF(x, scr.top() - 34, w, 24), "wifi", txt)
            x += w + 8
        if inner.get("bluetooth"):
            txt = t("desk_bluetooth")
            w = fm.horizontalAdvance(txt) + 38
            g["emblems"]["bluetooth"] = (QRectF(x, scr.top() - 34, w, 24), "bluetooth", txt)
        return g

    # ---- çizim
    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.hot = []
        if self.data is None:
            p.setPen(QColor(color("text2")))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, t("loading"))
            return
        g = self._geometry()
        for c in self.cards:
            if c.isVisible():
                self._wire(p, c, g)
        self._computer(p, g)
        self._ports(p, g)
        self._emblems(p, g)
        p.end()

    def _small_font(self, delta=2.5, bold=False):
        f = QFont(self.font())
        if f.pixelSize() > 0:                      # tema yazı boyunu piksel olarak verir
            f.setPixelSize(max(9, round(f.pixelSize() - delta * 1.33)))
        else:
            f.setPointSizeF(max(6.5, f.pointSizeF() - delta))
        f.setBold(bold)
        return f

    def _computer(self, p, g):
        fg, fg2, fg3 = QColor(color("text")), QColor(color("text2")), QColor(color("text3"))
        card, surf = QColor(color("card")), QColor(color("surface"))
        L, scr, top_y, deck_h = g["L"], g["scr"], g["top_y"], g["deck_h"]
        p.setPen(QPen(fg2, 1.4))
        p.setBrush(card)
        p.drawRoundedRect(scr, 12, 12)
        inner = scr.adjusted(10, 18, -10, -10)
        p.setBrush(QColor(color("bg2")))
        p.setPen(QPen(QColor(color("divider")), 1))
        p.drawRoundedRect(inner, 4, 4)
        self._hot(inner, "screen", None, t("desk_screen"))
        disp = next((d for d in self.data.get("displays", []) if d.get("internal")), None)
        if disp:
            p.setPen(fg3)
            p.setFont(self._small_font(0.5))
            txt = f"{disp.get('width')}×{disp.get('height')} · {round(disp.get('refresh') or 0)} Hz"
            if disp.get("diagonal"):
                txt = f"{disp['diagonal']:.1f}\" · " + txt
            p.drawText(inner, Qt.AlignmentFlag.AlignCenter, txt)
            p.setFont(self.font())
        internal = self.data.get("internal", {})
        cam_c = QPointF(scr.center().x(), scr.top() + 9)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(fg if internal.get("camera") else fg3)
        p.drawEllipse(cam_c, 3.2, 3.2)
        self._hot(QRectF(cam_c.x() - 9, cam_c.y() - 8, 18, 16), "internal", "camera", t("desk_int_camera"))
        if internal.get("microphone"):
            p.setBrush(fg3)
            for dx in (-28, 28):
                c = QPointF(cam_c.x() + dx, cam_c.y())
                for k in (-2.4, 0, 2.4):
                    p.drawEllipse(QPointF(c.x() + k, c.y()), 0.9, 0.9)
                self._hot(QRectF(c.x() - 9, c.y() - 7, 18, 14), "internal", "microphone", t("desk_int_mic"))
        if not self.data.get("is_laptop", True):
            stand = QRectF(L.center().x() - 40, top_y, 80, deck_h * 0.4)
            p.setPen(QPen(fg2, 1.4))
            p.setBrush(card)
            p.drawRoundedRect(stand, 6, 6)
            return
        path = QPainterPath()
        path.moveTo(L.left() + L.width() * 0.03, top_y)
        path.lineTo(L.right() - L.width() * 0.03, top_y)
        path.lineTo(L.right(), L.bottom() - 8)
        path.quadTo(L.right(), L.bottom(), L.right() - 8, L.bottom())
        path.lineTo(L.left() + 8, L.bottom())
        path.quadTo(L.left(), L.bottom(), L.left(), L.bottom() - 8)
        path.closeSubpath()
        p.setPen(QPen(fg2, 1.4))
        p.setBrush(card)
        p.drawPath(path)
        kb = QRectF(L.left() + L.width() * 0.1, top_y + deck_h * 0.1, L.width() * 0.8, deck_h * 0.48)
        p.setPen(Qt.PenStyle.NoPen)
        rows, cols = 5, 15
        kw, kh = kb.width() / cols, kb.height() / rows
        p.setBrush(surf)
        for r in range(rows):
            for c in range(cols):
                if r == rows - 1 and 4 <= c <= 9:
                    if c == 4:
                        p.drawRoundedRect(QRectF(kb.left() + c * kw + 1, kb.top() + r * kh + 1, kw * 6 - 2, kh - 2),
                                          2, 2)
                    continue
                p.drawRoundedRect(QRectF(kb.left() + c * kw + 1, kb.top() + r * kh + 1, kw - 2, kh - 2), 2, 2)
        self._hot(kb, "internal", "keyboard", t("desk_int_keyboard"))
        tp = QRectF(L.center().x() - L.width() * 0.16, kb.bottom() + deck_h * 0.07, L.width() * 0.32, deck_h * 0.28)
        p.setPen(QPen(QColor(color("divider")), 1))
        p.setBrush(surf)
        p.drawRoundedRect(tp, 6, 6)
        self._hot(tp, "internal", "touchpad", t("desk_int_touchpad"))
        self._stickers(p, QRectF(L.left() + L.width() * 0.06, tp.top(), L.width() * 0.22, tp.height()), "left")
        self._stickers(p, QRectF(L.right() - L.width() * 0.28, tp.top(), L.width() * 0.22, tp.height()), "right")

    def _ports(self, p, g):
        fg, fg2, fg3 = QColor(color("text")), QColor(color("text2")), QColor(color("text3"))
        for r, _side, port in g["ports"].values():
            used = bool((port.get("usb") or {}).get("device")) or port.get("_display")
            sel = self.sel == ("port", port.get("designator"))
            p.setPen(QPen(fg if sel else fg2 if used else fg3, 1.6 if sel else 1))
            p.setBrush(QColor(color("surface_hover")) if used else QColor(color("card")))
            p.drawRoundedRect(r, 4, 4)
            p.setFont(self._small_font(2.5, True))
            p.setPen(fg if used else fg2)
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, PORT_SHORT.get(port.get("kind"), "•"))
            p.setFont(self.font())
            tip = " · ".join(x for x in (port.get("label"), port.get("max_version") or port.get("usb_cap")) if x)
            self._hot(r, "port", port, tip)

    def _stickers(self, p, area, side):
        from ..collect import brands
        if side == "left":
            keys = [("cpu", self.data.get("cpu_brand"), self.data.get("cpu_name"))]
        else:
            keys = [("gpu", g.get("brand"), g.get("name")) for g in self.data.get("gpus", []) if g.get("brand")][:2]
        y = area.top() + 2
        for kind, key, name in keys:
            b = brands.info(key) if key else None
            if not b:
                continue
            p.setFont(self._small_font(2.5, True))
            tw = p.fontMetrics().horizontalAdvance(b["name"]) + 12
            r = QRectF(area.left() + (area.width() - tw) / 2, y, tw, 16)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(b["color"]))
            p.drawRoundedRect(r, 3, 3)
            p.setPen(QColor("#ffffff"))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, b["name"])
            p.setFont(self.font())
            self._hot(r, "sticker", {"key": key, "name": name, "kind": kind},
                      t("desk_brand_tip", b=b["name"]) + f"\n{name or ''}")
            y += 20

    def _emblems(self, p, g):
        for kind, (r, ic, txt) in g["emblems"].items():
            sel = self.sel is not None and self.sel[0] == kind
            p.setPen(QPen(QColor(color("text2") if sel else color("divider")), 1))
            p.setBrush(QColor(color("card")))
            p.drawRoundedRect(r, 12, 12)
            icons.icon(ic, color("text"), 16).paint(p, int(r.left() + 9), int(r.top() + 4), 16, 16)
            p.setPen(QColor(color("text")))
            p.drawText(r.adjusted(30, 0, -6, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, txt)
            self._hot(r, kind, None, txt)

    def _edge_point(self, g, start, z):
        """Kablosuz cihaz çizgisinin bittiği yer: bilgisayarın karta bakan kenarı."""
        L, scr = g["L"], g["scr"]
        if z == "left":
            return QPointF(scr.left(), max(scr.top() + 20, min(start.y(), scr.bottom() - 10)))
        if z == "right":
            return QPointF(scr.right(), max(scr.top() + 20, min(start.y(), scr.bottom() - 10)))
        if z == "top":
            return QPointF(max(scr.left() + 20, min(start.x(), scr.right() - 20)), scr.top())
        return QPointF(max(L.left() + 30, min(start.x(), L.right() - 30)), L.bottom())

    def _wire(self, p, c, g):
        d = c.dev
        geo = c.geometry()
        z = self.zones.get(c, "bottom")
        start = {"left": QPointF(geo.right(), geo.center().y()), "right": QPointF(geo.left(), geo.center().y()),
                 "top": QPointF(geo.center().x(), geo.bottom()), "bottom": QPointF(geo.center().x(), geo.top())}[z]
        conn = d.get("connection")
        port = g["ports"].get(id(d.get("_port"))) if d.get("_port") is not None else None
        mark = None
        if port is not None:
            r, side, _p = port
            end = QPointF(r.left() if side == "left" else r.right(), r.center().y())
            dashed = conn == "wireless"
        elif conn == "display":
            end, dashed = QPointF(g["scr"].center().x(), g["scr"].top()), False
        else:
            end, dashed = self._edge_point(g, start, z), True
            mark = "bluetooth" if conn == "bluetooth" else "wifi" if conn == "network" else None
        on = d.get("connected", True)
        sel = self.sel == ("device", d.get("id"))
        pen = QPen(QColor(color("text") if sel else color("text3")), 1.6 if sel else 1.1)
        pen.setStyle(Qt.PenStyle.DotLine if not on else Qt.PenStyle.DashLine if dashed else Qt.PenStyle.SolidLine)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        path = QPainterPath(start)
        if z in ("left", "right") or (port is not None and z == "bottom"):
            if z == "bottom":                     # alttan yan girişe: önce yukarı, sonra yana
                path.cubicTo(QPointF(start.x(), end.y()), QPointF(start.x(), end.y()), end)
            else:
                mid = (start.x() + end.x()) / 2
                path.cubicTo(QPointF(mid, start.y()), QPointF(mid, end.y()), end)
        else:
            mid = (start.y() + end.y()) / 2
            path.cubicTo(QPointF(start.x(), mid), QPointF(end.x(), mid), end)
        p.drawPath(path)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color("text2")))
        p.drawEllipse(end, 2.2, 2.2)
        lab = "2.4 GHz" if conn == "wireless" else None
        if mark or lab:
            m = path.pointAtPercent(0.5)
            p.setFont(self._small_font(2.5))
            w = (p.fontMetrics().horizontalAdvance(lab) + 14) if lab else 20
            r = QRectF(m.x() - w / 2, m.y() - 9, w, 18)
            p.setPen(QPen(QColor(color("divider")), 1))
            p.setBrush(QColor(color("bg")))
            p.drawRoundedRect(r, 9, 9)
            if lab:
                p.setPen(QColor(color("text2")))
                p.drawText(r, Qt.AlignmentFlag.AlignCenter, lab)
            else:
                icons.icon(mark, color("text2"), 12).paint(p, int(r.left() + 4), int(r.top() + 3), 12, 12)
            p.setFont(self.font())

    def _hot(self, rect, kind, payload, tip):
        self.hot.append((QRectF(rect), kind, payload, tip))

    def _hit(self, pos):
        for r, kind, payload, tip in reversed(self.hot):
            if r.adjusted(-3, -3, 3, 3).contains(QPointF(pos)):
                return kind, payload, tip
        return None

    def mouseMoveEvent(self, e):
        h = self._hit(e.position())
        self.setCursor(Qt.CursorShape.PointingHandCursor if h else Qt.CursorShape.ArrowCursor)
        if h and h[2]:
            QToolTip.showText(e.globalPosition().toPoint(), h[2], self)
        else:
            QToolTip.hideText()

    def mousePressEvent(self, e):
        h = self._hit(e.position())
        if not h:
            return
        kind, payload, _tip = h
        if kind == "sticker":
            from ..collect import brands
            if payload["kind"] == "gpu":
                self.picked.emit("screen", None)
            open_url(brands.driver_url(payload["key"], payload.get("name")))
            return
        self.picked.emit(kind, payload)


class DeskPage(Page):
    key = "desk"
    icon = "headset"

    def build(self):
        self.data = None
        self.raw = None
        self._busy = False
        self._visible = False
        self.current = None
        self.live = []                # ayrıntı panelindeki canlı parçalar (ses / kamera) — kapatılırken durdurulur
        self.bridge = _Bridge()
        self.bridge.done.connect(self._on_data)

        bar = QHBoxLayout()
        bar.setSpacing(10)
        from ..widgets import Chip
        self.view_chips = {}
        for key in ("3d", "2d"):
            c = Chip(t("desk_view_" + key))
            c.clicked.connect(lambda _c=False, k=key: self.set_view(k))
            bar.addWidget(c)
            self.view_chips[key] = c
        bar.addSpacing(6)
        self.status = QLabel("")
        self.status.setObjectName("Secondary")
        bar.addWidget(self.status)
        bar.addStretch(1)
        bar.addWidget(_pill(t("desk_custom"), self._desk_menu))
        bar.addWidget(_pill(t("desk_add"), self._add_menu))
        for key, fn in (("desk_bt_settings", lambda: open_url("ms-settings:bluetooth")),
                        ("desk_sound_settings", lambda: open_url("ms-settings:sound")),
                        ("refresh", self.load)):
            bar.addWidget(_pill(t(key), fn))
        self.root.addLayout(bar)
        self.root.addSpacing(6)

        self.scene = DeskScene()
        self.scene.picked.connect(self.show_detail)
        sscroll = QScrollArea()
        sscroll.setWidgetResizable(True)
        sscroll.setFrameShape(QFrame.Shape.NoFrame)
        sscroll.setWidget(self.scene)
        from ..desk3d.view import DeskScene3D
        self.scene3d = DeskScene3D()
        self.scene3d.label_fn = device_label
        self.scene3d.sub_fn = label_sub
        self.scene3d.picked.connect(self.show_detail)
        self.scene3d.item_menu.connect(self._item_menu)
        self.scene3d.pc_menu.connect(lambda gpos: self._pc_menu(QMenu(self)).exec(gpos))
        self.stack = QStackedWidget()
        self.stack.addWidget(self.scene3d)
        self.stack.addWidget(sscroll)

        self.detail = QWidget()
        self.dlay = QVBoxLayout(self.detail)
        self.dlay.setContentsMargins(16, 4, 8, 8)
        self.dlay.setSpacing(8)
        dscroll = QScrollArea()
        dscroll.setWidgetResizable(True)
        dscroll.setFrameShape(QFrame.Shape.NoFrame)
        dscroll.setWidget(self.detail)
        dscroll.setMinimumWidth(340)
        dscroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self.split = QSplitter(Qt.Orientation.Horizontal)
        self.split.addWidget(self.stack)
        self.split.addWidget(dscroll)
        self.split.setStretchFactor(0, 3)
        self.split.setStretchFactor(1, 1)
        self.split.setChildrenCollapsible(False)
        self._sized = False
        self.root.addWidget(self.split, 1)
        self.note = QLabel()
        self.note.setObjectName("Secondary")
        self.note.setWordWrap(True)
        self.root.addWidget(self.note)
        self.set_view(prefs.get("desk_view", "3d"), save=False)
        self.timer = QTimer(self)
        self.timer.setInterval(15000)
        self.timer.timeout.connect(self.load)
        self.wifi_timer = QTimer(self)
        self.wifi_timer.setInterval(2000)
        self.wifi_timer.timeout.connect(self._wifi_tick)
        self._clear(t("desk_pick"))
        theme.bind(self, lambda w: (w.scene.restyle(), w.scene3d.restyle()))

    def set_view(self, key, save=True):
        key = "2d" if key == "2d" else "3d"
        for k, c in self.view_chips.items():
            c.setChecked(k == key)
        self.stack.setCurrentIndex(0 if key == "3d" else 1)
        self.note.setText(t("desk_3d_hint") if key == "3d" else t("desk_schematic"))
        if save:
            prefs.set("desk_view", key)

    # ---- elle eklenen öğeler
    def _add_menu(self):
        m = QMenu(self)
        for kind in MANUAL_KINDS:
            if kind == "printer3d":
                sub = m.addMenu(icons.icon("printer", color("text"), 16), t("desk_kind_printer3d"))
                for model in PRINTER3D_MODELS:
                    sub.addAction(model, lambda mo=model: self._add_item("printer3d", mo))
                sub.addAction(t("desk_p3_other"), lambda: self._add_item("printer3d", None))
                continue
            m.addAction(icons.icon(KIND_ICON.get(kind, "usb"), color("text"), 16), t("desk_kind_" + kind),
                        lambda k=kind: self._add_item(k))
        m.exec(self.cursor().pos())

    def _add_item(self, kind, model=None):
        default = f"Bambu Lab {model}" if model else t("desk_kind_" + kind)
        name, ok = QInputDialog.getText(self, t("desk_add"), t("desk_add_name"), text=default)
        if not ok:
            return
        it = add_manual_item(kind, name.strip() or default, model)
        self._refresh_manual()
        dev = next((d for d in (self.data or {}).get("external", []) if d["id"] == "manual:" + it["id"]), None)
        if dev:
            self.show_detail("device", dev)

    def _item_menu(self, dev, gpos):
        """Sahnedeki bir cihazda sağ tık: 3B biçim, yer değiştir, gizle (elle eklenende kaldır)."""
        m = QMenu(self)
        self._style_menu(m, dev)
        m.addAction(t("desk_move"), lambda: self._move(dev))
        m.addAction(t("desk_hide"), lambda: self._hide(dev))
        if dev.get("manual"):
            m.addAction(t("desk_remove"), lambda: self._remove_item(dev))
        m.exec(gpos)

    def _style_menu(self, menu, dev):
        from ..desk3d import models as M
        kind = dev.get("kind")
        if kind not in M.STYLES:
            return
        sub = menu.addMenu(t("desk_look"))
        cur = dev.get("style")
        auto = M.auto_style(kind, dev)
        a = sub.addAction(t("desk_style_auto", s=t(f"desk_style_{kind}_{auto}")),
                          lambda: self._set_style(dev, None))
        a.setCheckable(True)
        a.setChecked(not cur)
        sub.addSeparator()
        for st in M.STYLES[kind]:
            a = sub.addAction(t(f"desk_style_{kind}_{st}"), lambda s=st: self._set_style(dev, s))
            a.setCheckable(True)
            a.setChecked(cur == st)

    def _set_style(self, dev, style):
        set_style(dev["id"], style)
        self._refresh_manual()

    def _move(self, dev):
        if dev.get("manual"):
            move_manual_item(dev["id"])
        else:
            move_device(dev["id"])
        self._refresh_manual()

    def _hide(self, dev):
        hide_device(dev["id"], dev.get("name"))
        if self.current == ("device", dev["id"]):
            self._clear(t("desk_pick"))
            self.current = None
        self._refresh_manual()

    def _pc_menu(self, m):
        """Bilgisayar biçimi (dizüstü / kasa) ve kasada soğutma."""
        pc = pc_pref()
        sub = m.addMenu(t("desk_pc_form"))
        for f in ("auto", "laptop", "tower"):
            a = sub.addAction(t("desk_pc_" + f), lambda f=f: (set_pc_pref(form=f), self._refresh_manual()))
            a.setCheckable(True)
            a.setChecked(pc["form"] == f)
        sub = m.addMenu(t("desk_cooling"))
        for c in ("air", "liquid"):
            a = sub.addAction(t("desk_cooling_" + c), lambda c=c: (set_pc_pref(cooling=c), self._refresh_manual()))
            a.setCheckable(True)
            a.setChecked(pc["cooling"] == c)
        return m

    def _desk_menu(self):
        """Masa menüsü: bilgisayar biçimi, soğutma, etiket / kablo / kablosuz yay, gizlenenler, sıfırla."""
        m = QMenu(self)
        self._pc_menu(m)
        m.addSeparator()
        show = show_pref()
        for k in ("labels", "cables", "links"):
            a = m.addAction(t("desk_show_" + k), lambda k=k: self._toggle_show(k))
            a.setCheckable(True)
            a.setChecked(show[k])
        hidden = _pref_dict("desk_hidden")
        sub = m.addMenu(t("desk_hidden", n=len(hidden)))
        sub.setEnabled(bool(hidden))
        for ident, name in hidden.items():
            sub.addAction(t("desk_unhide", n=name), lambda i=ident: (hide_device(i, None, False),
                                                                      self._refresh_manual()))
        if len(hidden) > 1:
            sub.addSeparator()
            sub.addAction(t("desk_unhide_all"), lambda: (prefs.set("desk_hidden", {}), self._refresh_manual()))
        m.addSeparator()
        m.addAction(t("desk_reset"), self._reset_desk)
        m.exec(self.cursor().pos())

    def _toggle_show(self, key):
        s = show_pref()
        s[key] = not s[key]
        prefs.set("desk_show", s)
        self._refresh_manual()

    def _reset_desk(self):
        for k in ("desk_styles", "desk_slots", "desk_hidden", "desk_pc", "desk_show"):
            prefs.set(k, {})
        self.scene3d.reset_view()
        self._refresh_manual()

    def _remove_item(self, dev):
        remove_manual_item(dev["id"])
        if self.current == ("device", dev["id"]):
            self._clear(t("desk_pick"))
            self.current = None
        self._refresh_manual()

    def _refresh_manual(self):
        if self.raw is not None:
            self._on_data(self.raw, manual_only=True)

    # ---- görünürlük
    def on_shown(self):
        self._visible = True
        if not self._sized:
            w = max(1100, self.split.width())
            self.split.setSizes([int(w * 0.7), int(w * 0.3)])
            self._sized = True
        self.load()
        self.timer.start()

    def on_hidden(self):
        self._visible = False
        self.timer.stop()
        self.wifi_timer.stop()
        self._stop_live()

    def ensure_loaded(self):
        if self.data is None:
            self.load()

    # ---- veri
    def load(self):
        if self._busy:
            return
        self._busy = True
        self.status.setText(t("loading"))
        threading.Thread(target=self._work, daemon=True, name="mergen-desk").start()

    def _work(self):
        self.bridge.done.emit(collect())

    def _on_data(self, data, manual_only=False):
        if not manual_only:
            self._busy = False
        self.raw = data
        data = compose(data)
        self.data = data
        self.scene3d.show_labels = show_pref()["labels"]
        n = len([d for d in data.get("external", []) if d.get("connected", True) and not d.get("manual")])
        self.status.setText(t("desk_status", n=n))
        self.scene.set_data(data)
        self.scene3d.set_data(data)
        if self.current:                                    # seçim yenilemeden sonra da kalsın
            self.scene3d.select(*self.current)

    # ---- ayrıntı paneli
    def _stop_live(self):
        for w in self.live:
            try:
                w.stop()
            except Exception as e:
                log_error(f"desk stop: {e!r}")
        self.live = []

    def _clear(self, hint=None):
        self._stop_live()
        self.wifi_timer.stop()
        while self.dlay.count():
            it = self.dlay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.deleteLater()
            elif it.layout() is not None:
                _drop_layout(it.layout())
        if hint:
            lbl = QLabel(hint)
            lbl.setObjectName("EmptyHint")
            lbl.setWordWrap(True)
            self.dlay.addWidget(lbl)
            self.dlay.addStretch(1)

    def _title(self, text, ic=None, brand=None, product=None):
        row = QHBoxLayout()
        row.setSpacing(8)
        if ic:
            lab = QLabel()
            lab.setPixmap(icons.icon(ic, color("text"), 22).pixmap(22, 22))
            row.addWidget(lab)
        lbl = QLabel(text or "—")
        lbl.setObjectName("CardTitle")
        lbl.setWordWrap(True)
        row.addWidget(lbl, 1)
        if brand:
            row.addWidget(BrandBadge(brand, product), 0, Qt.AlignmentFlag.AlignTop)
        self.dlay.addLayout(row)

    def _badge(self, text):
        b = QLabel(text)
        b.setObjectName("Badge")
        self.dlay.addWidget(b, 0, Qt.AlignmentFlag.AlignLeft)

    def _note(self, text):
        n = QLabel(text)
        n.setObjectName("Secondary")
        n.setWordWrap(True)
        self.dlay.addWidget(n)
        return n

    def _head(self, key):
        self.dlay.addSpacing(6)
        h = QLabel(t(key))
        h.setObjectName("RowLabel")
        self.dlay.addWidget(h)

    def _grid(self, rows):
        g = QGridLayout()
        g.setHorizontalSpacing(14)
        g.setVerticalSpacing(5)
        g.setColumnStretch(1, 1)
        n = 0
        vals = {}
        for k, v in rows:
            if v in (None, ""):
                continue
            a = QLabel(t(k))
            a.setObjectName("RowLabel")
            a.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
            b = QLabel(str(v))
            b.setObjectName("RowValue")
            b.setWordWrap(True)
            b.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            g.addWidget(a, n, 0)
            g.addWidget(b, n, 1)
            vals[k] = b
            n += 1
        self.dlay.addLayout(g)
        return vals

    def _buttons(self, items):
        """Düğmeler ikişer ikişer satırlara (dar panelde yana taşmasın)."""
        g = QGridLayout()
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(6)
        for i, (text, fn, tip) in enumerate(items):
            g.addWidget(_pill(text, fn, tip), i // 2, i % 2, Qt.AlignmentFlag.AlignLeft)
        g.setColumnStretch(2, 1)
        self.dlay.addLayout(g)

    def show_detail(self, kind, payload):
        ident = payload.get("id") if kind == "device" else payload.get("designator") if kind == "port" else payload
        self.current = (kind, ident)
        self.scene.select(kind, ident)
        self.scene3d.select(kind, ident)
        self._clear()
        try:
            {"device": self._d_device, "port": self._d_port, "internal": self._d_internal, "wifi": self._d_wifi,
             "bluetooth": self._d_bluetooth, "screen": self._d_screen}[kind](payload)
        except Exception as e:
            log_error(f"desk detail {kind}: {e!r}")
            self._note(str(e))
        if kind == "device":
            self._look_row(payload)
        elif kind == "screen":
            self._head("desk_pc_form")
            self._pc_row()
        self.dlay.addStretch(1)

    def _look_row(self, dev):
        """Ayrıntı panelinin sonunda: 3B masadaki biçim seçimi + yer değiştir / gizle."""
        from PyQt6.QtWidgets import QComboBox
        from ..desk3d import models as M
        kind = dev.get("kind")
        self._head("desk_look")
        if kind in M.STYLES:
            cb = QComboBox()
            auto = M.auto_style(kind, dev)
            cb.addItem(t("desk_style_auto", s=t(f"desk_style_{kind}_{auto}")), None)
            for st in M.STYLES[kind]:
                cb.addItem(t(f"desk_style_{kind}_{st}"), st)
            cb.setCurrentIndex(max(0, cb.findData(dev.get("style"))) if dev.get("style") else 0)
            cb.currentIndexChanged.connect(lambda _i: self._set_style(dev, cb.currentData()))
            self.dlay.addWidget(cb)
        self._buttons([(t("desk_move"), lambda: self._move(dev), None),
                       (t("desk_hide"), lambda: self._hide(dev), None)])

    def _pc_row(self):
        from PyQt6.QtWidgets import QComboBox
        pc = pc_pref()
        row = QHBoxLayout()
        for key, opts, cur in (("form", ("auto", "laptop", "tower"), pc["form"]),
                               ("cooling", ("air", "liquid"), pc["cooling"])):
            cb = QComboBox()
            for o in opts:
                cb.addItem(t(("desk_pc_" if key == "form" else "desk_cooling_") + o), o)
            cb.setCurrentIndex(max(0, cb.findData(cur)))
            cb.currentIndexChanged.connect(lambda _i, k=key, c=cb: (set_pc_pref(**{k: c.currentData()}),
                                                                    self._refresh_manual()))
            row.addWidget(cb)
        row.addStretch(1)
        self.dlay.addLayout(row)

    # ---- dış cihaz
    def _d_device(self, d):
        from ..collect import brands
        if d.get("bediz"):
            return self._d_printer3d(d)
        if d.get("manual"):
            return self._d_manual(d)
        self._title(d.get("name"), KIND_ICON.get(d.get("kind")), d.get("brand"), d.get("name"))
        st = [t("desk_kind_" + d.get("kind", "other")), t("desk_conn_" + d.get("connection", "other"))]
        if not d.get("connected", True):
            st.append(t("desk_not_connected"))
        elif d.get("problem"):
            st.append(t("desk_driver_problem"))
        self._badge(" · ".join(st))
        u = d.get("usb") or {}
        port = d.get("_port")
        bat = None
        if d.get("battery") is not None:
            bat = f"%{d['battery']}"
        elif d.get("connection") == "wireless":
            bat = t("desk_battery_na")
        speed = None
        if u.get("speed_mbps"):
            speed = f"{u.get('speed_name') or ''} ({u['speed_mbps']:g} Mb/s)".strip()
        rows = [("desk_battery", bat),
                ("desk_port", (port.get("label") if port else None) and
                 f"{port['label']}" + (f" · {t('desk_via_hub')}" if d.get("behind_hub") else "")),
                ("desk_usb_version", u.get("version")), ("desk_usb_speed", speed),
                ("desk_power", f"{u['max_power_ma']} mA" if u.get("max_power_ma") else None),
                ("desk_vidpid", f"{u['vid']}:{u['pid']}" if u.get("vid") and u.get("pid") else None),
                ("desk_maker", u.get("manufacturer")),
                ("col_provider", (d.get("driver") or {}).get("provider")),
                ("col_version", (d.get("driver") or {}).get("version"))]
        self._grid(rows)
        if d.get("kind") == "hub":
            behind = [x.get("name") for x in (self.data or {}).get("external", [])
                      if x.get("behind_hub") and x.get("kind") != "hub" and x.get("connected", True)
                      and x.get("connection") in ("usb", "wireless")]
            if (d.get("_port") or {}).get("kind") in ("usb_c", "thunderbolt"):
                self._note(t("desk_hub_typec_note", n=d.get("name") or ""))
            if behind:
                self._head("desk_hub_devices")
                self._note("\n".join(behind))
        if d.get("kind") == "monitor":
            m = self._monitor_for(d)
            if m:
                self._monitor_rows(m)
        # ses
        for ep in d.get("audio") or []:
            self._audio(ep)
        if d.get("kind") in ("headset", "speaker"):
            self._audio_notes(d)
        if d.get("kind") == "camera":
            self._camera([d.get("name")])
        if d.get("kind") == "mouse":
            self._mouse()
        if d.get("kind") == "keyboard":
            self._keyboard_speed()
        # sürücü / yazılım
        self._head("desk_driver_sw")
        b = brands.info(d.get("brand")) if d.get("brand") else None
        if d.get("problem"):
            self._note(t("desk_driver_missing"))
        btns = [(t("desk_driver_page", b=b["name"] if b else d.get("name") or ""),
                 lambda: open_url(brands.driver_url(d.get("brand"), d.get("name"))), None)]
        sw = (b or {}).get("software")
        if sw:
            if d.get("software"):
                self._note(t("desk_sw_installed", s=sw["name"]))
            else:
                self._note(t("desk_sw_missing", s=sw["name"]))
                if sw.get("url"):
                    btns.append((t("desk_sw_get", s=sw["name"]), lambda: open_url(sw["url"]), sw["url"]))
        if d.get("kind") in SETTINGS:
            btns.append((t("desk_win_settings"), lambda: open_url(SETTINGS[d["kind"]]), None))
        inst = next((m["inst"] for m in d.get("members", []) if m["inst"].upper().startswith(("USB\\", "BTH", "DISPLAY"))),
                    None)
        if inst:
            btns.append((t("dev_properties"), lambda: actions.shell_execute(
                "rundll32.exe", f'devmgr.dll,DeviceProperties_RunDLL /DeviceID "{inst}"'), None))
        self._buttons(btns)

    def _d_printer3d(self, d):
        b = d["bediz"]
        self._title(d.get("name"), "printer", "bambu", b.get("model"))
        st = t("desk_p3_" + b["state"]) if b.get("state") in P3_STATES else (b.get("caption") or "")
        self._badge(" · ".join(x for x in (t("desk_kind_printer3d"), b.get("model"), st) if x))
        if b.get("stale"):
            self._note(t("desk_p3_stale"))
        temps = " · ".join(f"{x['label']} {x['value']}" + (f" / {x['target']}" if x.get("target") else "")
                           for x in b.get("temps") or [] if x.get("value"))
        last = b.get("last_job") or {}
        saved = time.strftime("%H:%M", time.localtime(b["saved_at"])) if b.get("saved_at") else None
        self._grid([("desk_p3_model", b.get("model")), ("desk_p3_job", b.get("headline")),
                    ("desk_p3_state", b.get("state_line") or b.get("reason")),
                    ("desk_p3_progress", f"%{b['progress']}" if b.get("progress") is not None else None),
                    ("desk_p3_remaining", duration(b.get("remaining")) if b.get("remaining") else None),
                    ("desk_p3_layers", b.get("layers")), ("desk_p3_temps", temps or None),
                    ("desk_p3_ams", " · ".join(x for x in (b.get("ams"), b.get("humidity")) if x) or None),
                    ("desk_p3_spool", b.get("spool")), ("desk_p3_issue", b.get("issue")),
                    ("desk_p3_last", " · ".join(str(x) for x in (last.get("name"), last.get("outcome"),
                                                                 last.get("ago")) if x) or None),
                    ("desk_p3_saved", saved)])
        self._note(t("desk_p3_note"))
        self._buttons([(t("desk_p3_open"), lambda: open_url(b.get("url")), b.get("url"))])

    def _d_manual(self, d):
        self._title(d.get("name"), KIND_ICON.get(d.get("kind"), "usb"), d.get("brand"), d.get("name"))
        self._badge(" · ".join(x for x in (t("desk_kind_" + d.get("kind", "other")), d.get("printer_model"),
                                           t("desk_manual")) if x))
        self._note(t("desk_manual_note"))
        self._buttons([(t("desk_move"), lambda: (move_manual_item(d["id"]), self._refresh_manual()), None),
                       (t("desk_remove"), lambda: self._remove_item(d), None)])

    def _audio_notes(self, d):
        from ..collect import audio
        sur = {audio.surround(e) for e in d.get("audio") or []} - {None}
        txt = t("desk_surround_virtual") if "virtual" in sur else \
            t("desk_surround_yes", s=sorted(sur)[0]) if sur else t("desk_surround_no")
        self._note(txt)
        self._note(t("desk_watt_na"))

    def _audio(self, ep):
        from ..widgets.avtest import AudioControl
        w = AudioControl(ep)
        self.dlay.addWidget(w)
        self.live.append(w)

    def _camera(self, names):
        from ..widgets.avtest import CameraView
        self._head("desk_cam_test")
        w = CameraView([n for n in names if n])
        self.dlay.addWidget(w)
        self.live.append(w)

    def _mouse(self):
        from ..collect import inputs
        self._head("desk_pointer")
        v = inputs.mouse_speed()
        self._slider(1, 20, v or 10, lambda x: inputs.set_mouse_speed(x))
        self._note(t("desk_pointer_note"))

    def _keyboard_speed(self):
        from ..collect import inputs
        k = inputs.keyboard()
        self._head("desk_kb_delay")
        self._slider(0, 3, k.get("delay") or 1, lambda x: inputs.set_keyboard(delay=x))
        self._head("desk_kb_rate")
        self._slider(0, 31, k.get("speed") if k.get("speed") is not None else 31,
                     lambda x: inputs.set_keyboard(speed=x))

    def _slider(self, lo, hi, val, fn):
        row = QHBoxLayout()
        s = QSlider(Qt.Orientation.Horizontal)
        s.setRange(lo, hi)
        s.setValue(int(val))
        lab = QLabel(str(int(val)))
        lab.setMinimumWidth(28)
        s.valueChanged.connect(lambda x: lab.setText(str(x)))
        s.sliderReleased.connect(lambda: fn(s.value()))
        row.addWidget(s, 1)
        row.addWidget(lab)
        self.dlay.addLayout(row)
        return s

    def _monitor_for(self, d):
        disps = self.data.get("displays", [])
        n = (d.get("name") or "").lower()
        return next((m for m in disps if not m.get("internal") and m.get("name") and m["name"].lower() in n), None) \
            or next((m for m in disps if not m.get("internal")), None)

    def _monitor_rows(self, m):
        hdr = t("yes") if m.get("hdr_supported") else t("no")
        self._grid([("desk_resolution", f"{m.get('width')}×{m.get('height')}" if m.get("width") else None),
                    ("desk_refresh", f"{m['refresh']:.0f} Hz" if m.get("refresh") else None),
                    ("desk_size", f"{m['diagonal']:.1f}\" ({m.get('size_cm')})" if m.get("diagonal") else None),
                    ("desk_hdr", hdr), ("desk_bits", f"{m['bits']} bit" if m.get("bits") else None),
                    ("desk_scale", f"%{m['scale']}" if m.get("scale") else None),
                    ("desk_link", t("desk_internal") if m.get("internal") else m.get("connection")),
                    ("desk_made", f"{m['year']}" + (f" / {t('desk_week', w=m['week'])}" if m.get("week") else "")
                     if m.get("year") else None)])

    # ---- giriş
    def _d_port(self, port):
        self._title(port.get("label") or port.get("designator"), "usb" if "usb" in (port.get("kind") or "") else "plug")
        self._badge(t("desk_portkind_" + (port.get("kind") or "other")))
        u = port.get("usb") or {}
        devs = [d for d in self.data.get("external", []) if d.get("_port") is port]
        rows = [("desk_designator", port.get("designator")),
                ("desk_max", port.get("max_version")), ("desk_usb_cap", port.get("usb_cap")),
                ("desk_typec", (t("yes") if u.get("type_c") else t("no")) if u else None),
                ("desk_connected_dev", ", ".join(d.get("name") or "—" for d in devs) or (t("desk_empty") if u else None))]
        if u.get("device"):
            from ..collect import ports as P
            rows.append(("desk_link_speed", P.usb_speed_text(u) if u.get("speed") is None else
                         {0: "Low Speed (1.5 Mb/s)", 1: "Full Speed (12 Mb/s)", 2: "High Speed (480 Mb/s)",
                          3: "SuperSpeed (5 Gb/s)", 4: "SuperSpeed+ (10 Gb/s)"}.get(u["speed"], str(u["speed"]))))
        self._grid(rows)
        if port.get("max_version"):
            self._note(t("desk_estimate"))
        if port.get("kind") == "thunderbolt" and not u:
            self._note(t("desk_tb_note"))
        if port.get("kind") == "sd" and not self.data.get("internal", {}).get("card_reader"):
            self._note(t("desk_sd_note"))

    # ---- dahili parçalar
    def _d_internal(self, part):
        inner = self.data.get("internal", {})
        items = inner.get(part) or []
        ic = {"camera": "camera", "microphone": "mic", "keyboard": "keyboard", "touchpad": "touchpad",
              "speaker": "speaker"}.get(part, "laptop")
        self._title(t("desk_int_" + ("mic" if part == "microphone" else part)), ic)
        if not items:
            self._note(t("desk_none_found"))
        names = [i.get("name") for i in items]
        if part not in ("microphone", "speaker"):
            for i in items:
                self._badge(i.get("name") or "—")
        if part == "camera":
            self._camera(names)
        elif part == "microphone":
            for ep in items:
                self._audio(ep)
            spk = inner.get("speaker") or []
            if spk:
                self._head("desk_int_speaker")
                for ep in spk:
                    self._audio(ep)
                self._note(t("desk_watt_na"))
            self._buttons([(t("desk_win_settings"), lambda: open_url("ms-settings:sound"), None)])
        elif part == "keyboard":
            if self.data.get("vendor") is not None and getattr(self.data["vendor"], "set_keyboard", None):
                self._head("dev_keyboard")
                from ..widgets.kblight import KbLight
                self.dlay.addWidget(KbLight(self.data["vendor"], compact=True))
            self._keyboard_speed()
            self._buttons([(t("desk_win_settings"), lambda: open_url("ms-settings:typing"), None)])
        elif part == "touchpad":
            from ..collect import inputs
            tp = inputs.touchpad()
            yn = {True: t("yes"), False: t("no")}
            self._grid([("desk_tp_taps", yn.get(tp.get("taps"))), ("desk_tp_two", yn.get(tp.get("two_finger_tap"))),
                        ("desk_tp_drag", yn.get(tp.get("tap_drag"))), ("desk_tp_zoom", yn.get(tp.get("zoom"))),
                        ("desk_tp_reverse", yn.get(tp.get("scroll_reverse"))),
                        ("desk_tp_sens", t("desk_tp_sens_" + tp["sensitivity"]) if tp.get("sensitivity") else None),
                        ("desk_tp_mouse", yn.get(tp.get("off_with_mouse")))])
            self._mouse()
            self._buttons([(t("desk_win_settings"), lambda: open_url("ms-settings:devices-touchpad"), None)])

    # ---- kablosuz
    def _d_wifi(self, _p):
        self._title("Wi-Fi", "wifi")
        self.wifi_vals = None
        self._wifi_fill()
        self.wifi_timer.start()
        self._buttons([(t("desk_win_settings"), lambda: open_url("ms-settings:network-wifi"), None)])

    def _wifi_fill(self):
        from ..collect import wifi as W
        info = W.info()
        w = next((x for x in info if x.get("state") == "connected"), info[0] if info else None)
        if not w:
            self._note(t("desk_wifi_none"))
            return
        q = W.quality_text(w.get("rssi_dbm")) if w.get("rssi_dbm") is not None else None
        rows = [("desk_wifi_ssid", w.get("ssid")), ("desk_wifi_signal",
                 f"{w['rssi_dbm']} dBm" + (f" · {t('desk_q_' + q)}" if q else "") if w.get("rssi_dbm") is not None
                 else None),
                ("desk_wifi_pct", f"%{w['signal_pct']}" if w.get("signal_pct") is not None else None),
                ("desk_wifi_band", " · ".join(x for x in (w.get("band"), f"{t('desk_channel')} {w['channel']}"
                                                          if w.get("channel") else None) if x) or None),
                ("desk_wifi_std", w.get("phy")),
                ("desk_wifi_rate", f"↓ {w['rx_mbps']} / ↑ {w['tx_mbps']} Mb/s" if w.get("rx_mbps") else None),
                ("desk_wifi_auth", w.get("auth")), ("desk_wifi_adapter", w.get("adapter"))]
        if self.wifi_vals is None:
            self._badge(t("desk_conn_ok") if w.get("state") == "connected" else w.get("state") or "—")
            self.wifi_vals = (self._grid(rows), rows)
        else:
            vals = self.wifi_vals[0]
            for k, v in rows:
                if k in vals and v is not None:
                    vals[k].setText(str(v))

    def _wifi_tick(self):
        if self.current and self.current[0] == "wifi" and self._visible:
            try:
                self._wifi_fill()
            except Exception as e:
                log_error(f"wifi tick: {e!r}")
        else:
            self.wifi_timer.stop()

    def _d_bluetooth(self, _p):
        self._title(t("desk_bluetooth"), "bluetooth")
        for i in self.data.get("internal", {}).get("bluetooth", []):
            self._badge(i.get("name") or "—")
        bt = [d for d in self.data.get("external", []) if d.get("connection") == "bluetooth"]
        rows = []
        for d in bt:
            st = t("desk_conn_ok") if d.get("connected") else t("desk_not_connected")
            if d.get("battery") is not None:
                st += f" · {t('desk_battery')} %{d['battery']}"
            rows.append((d.get("name"), st))
        g = QGridLayout()
        g.setHorizontalSpacing(14)
        g.setColumnStretch(1, 1)
        for n, (a, b) in enumerate(rows):
            la, lb = QLabel(a or "—"), QLabel(b)
            la.setObjectName("RowLabel")
            lb.setObjectName("RowValue")
            g.addWidget(la, n, 0)
            g.addWidget(lb, n, 1)
        self.dlay.addLayout(g)
        if not bt:
            self._note(t("desk_none_found"))
        self._note(t("desk_bt_battery_note"))
        self._buttons([(t("desk_win_settings"), lambda: open_url("ms-settings:bluetooth"), None)])

    # ---- ekran + ekran kartları
    def _d_screen(self, _p):
        from ..collect import brands
        self._title(t("desk_screen"), "monitor_icon")
        m = next((x for x in self.data.get("displays", []) if x.get("internal")), None)
        if m:
            self._monitor_rows(m)
        for g in self.data.get("gpus", []):
            self.dlay.addSpacing(6)
            row = QHBoxLayout()
            lab = QLabel(g.get("name") or "—")
            lab.setObjectName("RowValue")
            lab.setWordWrap(True)
            row.addWidget(lab, 1)
            if g.get("brand"):
                row.addWidget(BrandBadge(g["brand"], g.get("name")))
            self.dlay.addLayout(row)
            self._grid([("col_version", g.get("driver")), ("desk_driver_state", t("desk_driver_ok") if not g.get("problem")
                                                           else t("desk_driver_problem"))])
            b = brands.info(g.get("brand")) if g.get("brand") else None
            btns = [(t("desk_driver_page", b=b["name"] if b else ""), lambda g=g: open_url(
                brands.driver_url(g.get("brand"), g.get("name"))), None)]
            sw = (b or {}).get("software")
            if sw:
                self._note(t("desk_sw_installed" if g.get("software") else "desk_sw_missing_short", s=sw["name"]))
                if not g.get("software") and sw.get("url"):
                    btns.append((t("desk_sw_get", s=sw["name"]), lambda u=sw["url"]: open_url(u), sw["url"]))
            self._buttons(btns)
        self._buttons([(t("desk_win_settings"), lambda: open_url("ms-settings:display"), None)])

    def set_filter(self, text):
        super().set_filter(text)
        q = text.strip().casefold()
        for c in self.scene.cards:
            hay = " ".join(str(x) for x in (c.dev.get("name"), c.dev.get("kind"), c.dev.get("brand")) if x).casefold()
            c.setVisible(not q or q in hay)
        self.scene3d.set_filter(q)


def collect():
    """Masa görünümünün tüm verisi (arka plan iş parçacığında). Her parça ayrı denenir; biri başarısızsa boş kalır."""
    from ..collect import audio, bediz, brands, edid, peripherals, ports, programs, wifi, wmi
    out = {"external": [], "internal": {}, "ports": [], "groups": [], "displays": [], "gpus": [], "wifi": [],
           "vendor": None, "is_laptop": True}

    def step(name, fn):
        try:
            return fn()
        except Exception as e:
            log_error(f"desk {name}: {e!r}")
            return None
    names = [p.get("name") for p in step("programs", programs.collect) or [] if p.get("name")]
    eps = step("audio", audio.endpoints) or []
    with wmi.com_thread():
        vc = step("gpus", lambda: wmi.query("SELECT Name,PNPDeviceID,DriverVersion,ConfigManagerErrorCode "
                                            "FROM Win32_VideoController", quiet=True)) or []
        enc = step("chassis", lambda: wmi.query("SELECT ChassisTypes FROM Win32_SystemEnclosure", quiet=True)) or []
        bat = step("battery", lambda: wmi.query("SELECT Name FROM Win32_Battery", quiet=True)) or []
        ram = step("ram", lambda: wmi.query("SELECT Capacity FROM Win32_PhysicalMemory", quiet=True)) or []
    out["ram_sticks"] = len(ram) or 2
    for g in vc:
        key = brands.detect(g.get("Name"), [g.get("PNPDeviceID") or ""])
        out["gpus"].append({"name": g.get("Name"), "brand": key, "driver": g.get("DriverVersion"),
                            "problem": g.get("ConfigManagerErrorCode") or 0,
                            "software": brands.software_installed(key, names) if key else None})
    ch = set()
    for e in enc:
        ch |= set(e.get("ChassisTypes") or [])
    out["is_laptop"] = bool(bat) or bool(ch & {8, 9, 10, 11, 14, 30, 31, 32})
    pc = step("ports", lambda: ports.collect([g["name"] for g in out["gpus"] if g.get("name")])) or {}
    out["ports"], out["groups"] = pc.get("ports", []), pc.get("groups", [])
    per = step("peripherals", lambda: peripherals.collect(eps, names, out["groups"])) or {}
    out["external"], out["internal"] = per.get("external", []), per.get("internal", {})
    out["external"] += [bediz.as_device(p) for p in step("bediz", bediz.printers) or []]
    out["displays"] = step("displays", edid.displays) or []
    out["wifi"] = step("wifi", wifi.info) or []
    cpu = ports.cpu_name()
    out["cpu_name"], out["cpu_brand"] = cpu, brands.detect(cpu)
    try:
        from ..vendors import detect_any
        out["vendor"] = detect_any()
    except Exception as e:
        log_error(f"desk vendor: {e!r}")
    # cihazları girişlere / hub kartına bağla
    by_usb2 = {(p.get("usb") or {}).get("usb2"): p for p in out["ports"] if p.get("usb")}
    for d in out["external"]:
        d["_port"] = by_usb2.get(d.get("port")) if d.get("port") is not None else None
        if d.get("connection") == "display":
            m = next((m for m in out["displays"] if not m.get("internal") and m.get("name")
                      and m["name"].lower() in (d.get("name") or "").lower()), None)
            link = ((m or {}).get("connection") or "").lower()
            kind = "hdmi" if "hdmi" in link else "dp" if ("displayport" in link or link == "dp") else None
            p = next((p for p in out["ports"] if p.get("kind") == kind or (kind == "dp" and p.get("kind") == "minidp")),
                     None)
            if p is not None:
                d["_port"] = p
                p["_display"] = True
    return out


def _drop_layout(lay):
    while lay.count():
        it = lay.takeAt(0)
        w = it.widget()
        if w is not None:
            w.hide()
            w.deleteLater()
        elif it.layout() is not None:
            _drop_layout(it.layout())
