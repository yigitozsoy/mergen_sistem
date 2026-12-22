"""Sekme — Cihazlar: Windows Ayarları'nın "Cihazlar" sayfası gibi düz, gruplu satırlar. Üstte Bluetooth, Wi-Fi ve
cihaz ekleme; altında Giriş, Ses, Ekran ve kamera, Yazıcılar, Diğer cihazlar, Bu bilgisayar (dahili parçalar) ve
Girişler. Satıra tıklayınca ayrıntı + ayarlar satırın altında açılır (ses düzeyi ve deneme, mikrofon düzeyi, kamera
önizlemesi, fare / klavye hızı, klavye ışığı, Wi-Fi sinyali, giriş sürümleri, sürücü / üretici yazılımı); aynı anda
tek satır açıktır.

bediz'in 3B yazıcı durum dosyaları salt okunur eklenir; Windows'un göremediği şeyler "Cihaz ekle" ile elle eklenir
(tercih: desk_items); gizlenen cihazlar desk_hidden'da. Veriler arka planda toplanır; 15 sn'lik tazeleme açık satırı
kapatmaz ve yeniden kurmaz."""
import os
import threading
import time
import uuid

from PyQt6.QtCore import QObject, QPoint, QSize, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QPushButton, QScrollArea,
                             QSlider, QVBoxLayout, QWidget)

from ..glass import GlassMenu
from .. import actions, icons
from ..config import log_error, prefs
from ..i18n import t
from ..theme import R_SMALL, color
from ..widgets import IconButton
from ..widgets.rows import GAP, SettingRow, section_head
from .base import Page

KIND_ICON = {"monitor": "monitor_icon", "camera": "camera", "headset": "headset", "speaker": "speaker",
             "microphone": "mic", "mouse": "mouse", "keyboard": "keyboard", "gamepad": "gamepad", "storage": "usb_drive",
             "phone": "phone", "hub": "hub", "printer": "printer", "printer3d": "printer", "tv": "tv",
             "optical": "volume_disk", "dock": "hub", "tablet": "touchpad", "vr": "visibility", "router": "network",
             "macropad": "keyboard", "lamp": "sun", "cardreader": "sd_card", "other": "usb"}
GROUPS = (("input", ("mouse", "keyboard", "gamepad", "macropad", "tablet")),
          ("audio", ("headset", "speaker", "microphone")),
          ("video", ("monitor", "tv", "camera", "vr")),
          ("printers", ("printer", "printer3d")),
          ("others", ()))                       # kalan her tür
INTERNAL_ICON = {"camera": "camera", "microphone": "mic", "keyboard": "keyboard", "touchpad": "touchpad"}
PORT_ICON = {"hdmi": "monitor_icon", "dp": "monitor_icon", "minidp": "monitor_icon", "lan": "ethernet",
             "audio": "headset", "mic": "mic", "sd": "sd_card", "usb_a": "usb", "usb_c": "usb", "thunderbolt": "bolt"}
SETTINGS = {"mouse": "ms-settings:mousetouchpad", "keyboard": "ms-settings:typing", "headset": "ms-settings:sound",
            "speaker": "ms-settings:sound", "microphone": "ms-settings:sound", "camera": "ms-settings:camera",
            "monitor": "ms-settings:display", "printer": "ms-settings:printers", "phone": "ms-settings:mobile-devices",
            "gamepad": "ms-settings:devices", "storage": "ms-settings:storagesense"}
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


def device_label(d):
    """Karttaki ad: Type-C girişe takılı çoklayıcı "USB-C çoklayıcı" (yonga adı "Generic SuperSpeed USB Hub"
    gibi bir şey söylemez)."""
    if d.get("kind") == "hub" and (d.get("_port") or {}).get("kind") in ("usb_c", "thunderbolt"):
        return t("desk_hub_typec")
    return d.get("name")


def duration(minutes):
    if minutes is None:
        return None
    h, m = divmod(int(minutes), 60)
    return t("desk_hm", h=h, m=m) if h else t("desk_m", m=m)


def printer_state(b):
    """bediz yazıcısının durum satırı: "yazdırıyor · %40 · 1 sa 1 dk"."""
    parts = [t("desk_p3_" + b["state"]) if b.get("state") in P3_STATES else b.get("caption") or ""]
    if b.get("progress") is not None:
        parts.append(f"%{b['progress']}")
    if b.get("remaining"):
        parts.append(duration(b["remaining"]))
    return " · ".join(x for x in parts if x)


def device_status(d):
    """Saf: cihaz satırının (alt metin, durum noktası) ikilisi."""
    kind = t("desk_kind_" + d.get("kind", "other"))
    if d.get("bediz"):
        st = d["bediz"].get("state")
        return (" · ".join(x for x in (kind, printer_state(d["bediz"])) if x),
                None if st == "offline" else "warn" if st in ("failed", "paused") else "ok")
    if d.get("manual"):
        return " · ".join(x for x in (kind, d.get("printer_model"), t("desk_manual")) if x), None
    parts = [kind, t("desk_conn_" + d.get("connection", "other"))]
    if d.get("battery") is not None:
        parts.append(f"{t('desk_battery')} %{d['battery']}")
    if not d.get("connected", True):
        return " · ".join(parts + [t("desk_not_connected")]), None
    if d.get("problem"):
        return " · ".join(parts + [t("desk_driver_problem")]), "warn"
    return " · ".join(parts), "ok"


def row_specs(data):
    """Saf: toplanan veri → [(bölüm, tür, kimlik, veri, simge, ad, alt metin, durum)], ekrandaki sırayla."""
    out = []
    inner = data.get("internal", {})
    ext = data.get("external", [])
    bt = [d for d in ext if d.get("connection") == "bluetooth"]
    if inner.get("bluetooth") or bt:
        n = sum(1 for d in bt if d.get("connected"))
        out.append(("top", "bluetooth", None, None, "bluetooth", t("desk_bluetooth"),
                    t("desk_status", n=n) if n else t("desk_none_connected"), "ok" if n else None))
    if data.get("wifi"):
        w = next((x for x in data["wifi"] if x.get("state") == "connected"), None)
        sub = " · ".join(x for x in (t("desk_conn_ok"), w.get("band"), f"%{w['signal_pct']}"
                                     if w.get("signal_pct") is not None else None) if x) if w \
            else t("desk_wifi_none")
        out.append(("top", "wifi", None, None, "wifi", "Wi-Fi", sub, "ok" if w else None))
    named = {k for _g, ks in GROUPS for k in ks}
    for g, kinds in GROUPS:
        devs = [d for d in ext if (d.get("kind") in kinds if kinds else d.get("kind") not in named)]
        for d in sorted(devs, key=lambda d: not d.get("connected", True)):       # bağlı olmayanlar sonda
            sub, state = device_status(d)
            out.append((g, "device", d["id"], d, KIND_ICON.get(d.get("kind"), "usb"), device_label(d), sub, state))
    m = next((x for x in data.get("displays", []) if x.get("internal")), None)
    gp = data.get("gpus", [])
    if m or gp:
        size = f"{m['width']}×{m['height']}" if m and m.get("width") else None
        hz = f"{m['refresh']:.0f} Hz" if m and m.get("refresh") else None
        bad = any(x.get("problem") for x in gp)
        out.append(("pc", "screen", None, None, "laptop" if data.get("is_laptop") else "gpu", t("desk_screen"),
                    " · ".join(x for x in (size, hz, *(x.get("name") for x in gp)) if x), "warn" if bad else None))
    for part, ic in INTERNAL_ICON.items():
        items = inner.get(part) or (inner.get("speaker") if part == "microphone" else None) or []
        if items:
            out.append(("pc", "internal", part, part, ic,
                        t("desk_int_audio" if part == "microphone" else "desk_int_" + part),
                        items[0].get("name") or "", None))
    for i, p in enumerate(data.get("ports", [])):
        p["_i"] = i
        kind = p.get("kind") or "other"
        kname = t("desk_portkind_" + kind)
        label = p.get("label") or p.get("designator") or kname
        on = [device_label(d) or "—" for d in ext if d.get("_port") is p and d.get("connected", True)]
        sub = [None if kname == label else kname, p.get("max_version"),
               ", ".join(on) or (t("desk_empty") if p.get("usb") else None)]
        out.append(("ports", "port", i, p, PORT_ICON.get(kind, "plug"), label,
                    " · ".join(x for x in sub if x), "ok" if on else None))
    return out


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


# ---- gizlenen cihazlar: desk_hidden {id: ad}
def _pref_dict(key):
    v = prefs.get(key, {}) or {}
    return dict(v) if isinstance(v, dict) else {}


def hide_device(ident, name, hidden=True):
    h = _pref_dict("desk_hidden")
    if hidden:
        h[ident] = name or ident
    else:
        h.pop(ident, None)
    prefs.set("desk_hidden", h)


def compose(raw):
    """Toplanan veri + elle eklenenler − gizlenenler → sayfanın verisi."""
    hidden = _pref_dict("desk_hidden")
    data = dict(raw)
    data["external"] = [dict(d) for d in list(raw.get("external", [])) + manual_items() if d.get("id") not in hidden]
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
                               f"border-radius: {R_SMALL}px; padding: 1px 7px; }} QPushButton:hover {{ border: 1px solid "
                               f"#ffffff; }}")
        self.setFixedHeight(18)
        self.setFixedWidth(self.sizeHint().width())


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
        bar.setSpacing(8)
        self.status = QLabel("")
        self.status.setObjectName("Secondary")
        bar.addWidget(self.status)
        bar.addStretch(1)
        self.btn_hidden = _pill("", self._hidden_menu)
        self.btn_hidden.hide()
        bar.addWidget(self.btn_hidden)
        ref = IconButton("refresh", t("refresh"), 32, 18)
        ref.clicked.connect(lambda _c=False: self.load())
        bar.addWidget(ref)
        self.root.addLayout(bar)

        self.rows = {}                # (tür, kimlik) → SettingRow
        self._order = None            # ekrandaki [(bölüm, anahtar)]; aynıysa satırlar yerinde güncellenir
        self._heads = []              # [(başlık, [satır anahtarları])]
        self.list_w = QWidget()
        self.list = QVBoxLayout(self.list_w)
        self.list.setContentsMargins(0, 0, 8, 12)
        self.list.setSpacing(GAP)
        self.add_row = SettingRow("devices", t("desk_add"), t("desk_add_sub"))
        self.add_row.right.addWidget(_pill(t("add"), self._add_menu))
        self.no_match = QLabel(t("no_match"))
        self.no_match.setObjectName("EmptyHint")
        self.no_match.hide()
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.list_w)
        self.root.addWidget(self.scroll, 1)
        self.dlay = QVBoxLayout()     # açık satırın gövdesi
        self.timer = QTimer(self)
        self.timer.setInterval(15000)
        self.timer.timeout.connect(self.load)
        self.wifi_timer = QTimer(self)
        self.wifi_timer.setInterval(2000)
        self.wifi_timer.timeout.connect(self._wifi_tick)

    # ---- satırlar
    def _sync_rows(self):
        """Veriyi satırlara uygular. Sıra değişmediyse yalnızca metinler güncellenir; açık satır hiç yeniden kurulmaz."""
        specs = row_specs(self.data)
        order = [(g, (kind, ident)) for g, kind, ident, *_ in specs]
        keys = {k for _g, k in order}
        if self.current and self.current not in keys:
            self._close()
        for _g, kind, ident, payload, ic, title, sub, state in specs:
            row = self.rows.get((kind, ident))
            if row is None:
                row = self.rows[(kind, ident)] = SettingRow(expandable=True)
                row.toggled.connect(lambda r=row: self._toggle(r))
            row.kind, row.payload = kind, payload
            row.dev = payload if kind == "device" else None
            row.hay = " ".join(str(x) for x in (title, sub, ic, (payload or {}).get("name") if kind == "device"
                                                else None, (payload or {}).get("brand") if kind == "device" else None)
                               if x).casefold()
            row.update_row(ic, title, sub, state)
        if order != self._order:
            self._order = order
            while self.list.count():
                self.list.takeAt(0)
            for h, _k in self._heads:
                h.hide()
                h.deleteLater()
            self._heads = []
            for k in [k for k in self.rows if k not in keys]:
                row = self.rows.pop(k)
                row.hide()
                row.deleteLater()
            group = "top"
            for g, k in order:
                if g != group:
                    if group == "top":
                        self.list.addWidget(self.add_row)
                    group = g
                    head = section_head(t("desk_sec_" + g))
                    self.list.addWidget(head)
                    self._heads.append((head, []))
                self.list.addWidget(self.rows[k])
                if self._heads:
                    self._heads[-1][1].append(k)
            if group == "top":
                self.list.addWidget(self.add_row)
            self.list.addWidget(self.no_match)
            self.list.addStretch(1)
        self._apply_filter()

    def _toggle(self, row):
        key = next((k for k, r in self.rows.items() if r is row), None)
        if key == self.current:
            self._close()
        elif key:
            self.show_detail(row.kind, row.payload)

    def _close(self):
        self._clear()
        row = self.rows.get(self.current)
        self.current = None
        if row is not None:
            row.set_open(False)

    def _reveal(self, row):
        """Açılan satır görünür alana gelsin; gövde pencereden uzunsa satırın başı üstte kalır."""
        if row is not self.rows.get(self.current):
            return
        bar = self.scroll.verticalScrollBar()
        y = row.mapTo(self.list_w, QPoint(0, 0)).y()
        view = self.scroll.viewport().height()
        if y < bar.value() or row.height() >= view:
            bar.setValue(y)
        elif y + row.height() > bar.value() + view:
            bar.setValue(y + row.height() - view + 8)

    # ---- elle eklenen öğeler
    def _add_menu(self):
        m = GlassMenu(self)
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

    def _hide(self, dev):
        hide_device(dev["id"], dev.get("name"))
        self._refresh_manual()

    def _hidden_menu(self):
        """Gizlenen cihazlar: tek tek ya da hepsini geri göster."""
        m = GlassMenu(self)
        hidden = _pref_dict("desk_hidden")
        for ident, name in hidden.items():
            m.addAction(t("desk_unhide", n=name), lambda i=ident: (hide_device(i, None, False),
                                                                   self._refresh_manual()))
        if len(hidden) > 1:
            m.addSeparator()
            m.addAction(t("desk_unhide_all"), self._reset_desk)
        m.exec(self.btn_hidden.mapToGlobal(self.btn_hidden.rect().bottomLeft()))

    def _reset_desk(self):
        prefs.set("desk_hidden", {})
        self._refresh_manual()

    def _remove_item(self, dev):
        remove_manual_item(dev["id"])
        self._refresh_manual()

    def _refresh_manual(self):
        if self.raw is not None:
            self._on_data(self.raw, manual_only=True)

    # ---- görünürlük
    def on_shown(self):
        self._visible = True
        self.load()
        self.timer.start()

    def on_hidden(self):
        self._visible = False
        self.timer.stop()
        self.wifi_timer.stop()
        if self.live or (self.current and self.current[0] == "wifi"):
            self._close()                     # kamera / ses / Wi-Fi okuması dursun; dönünce satır yeniden açılır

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
        n = len([d for d in data.get("external", []) if d.get("connected", True) and not d.get("manual")])
        self.status.setText(t("desk_status", n=n))
        hidden = _pref_dict("desk_hidden")
        self.btn_hidden.setText(t("desk_hidden", n=len(hidden)))
        self.btn_hidden.setVisible(bool(hidden))
        self._sync_rows()

    # ---- açık satırın gövdesi
    def _stop_live(self):
        for w in self.live:
            try:
                w.stop()
            except Exception as e:
                log_error(f"desk stop: {e!r}")
        self.live = []

    def _clear(self):
        self._stop_live()
        self.wifi_timer.stop()
        _drop_layout(self.dlay)

    def _brand(self, brand, product=None):
        if brand:
            self.dlay.addWidget(BrandBadge(brand, product), 0, Qt.AlignmentFlag.AlignLeft)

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
        """Düğmeler üçer üçer satırlara (dar pencerede yana taşmasın)."""
        g = QGridLayout()
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(6)
        for i, (text, fn, tip) in enumerate(items):
            g.addWidget(_pill(text, fn, tip), i // 3, i % 3, Qt.AlignmentFlag.AlignLeft)
        g.setColumnStretch(3, 1)
        self.dlay.addLayout(g)

    def show_detail(self, kind, payload):
        """Satırı açar (öncekini kapatarak) ve gövdesini kurar."""
        ident = payload.get("id") if kind == "device" else payload.get("_i") if kind == "port" else payload
        row = self.rows.get((kind, ident))
        if row is None:
            return
        self._close()
        self.current = (kind, ident)
        self.dlay = row.body
        try:
            {"device": self._d_device, "port": self._d_port, "internal": self._d_internal, "wifi": self._d_wifi,
             "bluetooth": self._d_bluetooth, "screen": self._d_screen}[kind](payload)
        except Exception as e:
            log_error(f"desk detail {kind}: {e!r}")
            self._note(str(e))
        if kind == "device" and not payload.get("manual"):
            self._buttons([(t("desk_hide"), lambda: self._hide(payload), None)])
        row.set_open(True)
        QTimer.singleShot(0, lambda: self._reveal(row))

    # ---- dış cihaz
    def _d_device(self, d):
        from ..collect import brands
        if d.get("bediz"):
            return self._d_printer3d(d)
        if d.get("manual"):
            return self._d_manual(d)
        self._brand(d.get("brand"), d.get("name"))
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
        self._brand("bambu", b.get("model"))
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
        self._brand(d.get("brand"), d.get("name"))
        self._note(t("desk_manual_note"))
        self._buttons([(t("desk_remove"), lambda: self._remove_item(d), None)])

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
        if self.data is not None:
            self._apply_filter()

    def _apply_filter(self):
        q = self.filter_text.strip().casefold()
        for row in self.rows.values():
            row.setVisible(not q or q in row.hay)
        for head, keys in self._heads:
            head.setVisible(any(not self.rows[k].isHidden() for k in keys))
        self.add_row.setVisible(not q)
        self.no_match.setVisible(bool(q) and all(r.isHidden() for r in self.rows.values()))


def collect():
    """Cihazlar sayfasının tüm verisi (arka plan iş parçacığında). Her parça ayrı denenir; biri başarısızsa boş kalır."""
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
