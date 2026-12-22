"""İnternet sekmesi: durum ve sorun tespiti, bağlantı bilgileri (ipconfig karşılığı), modem / router, çevredeki Wi-Fi
ağları, ağdaki cihazlar, kopma geçmişi.

Sınama salt okunurdur. Düzeltmeler (DNS önbelleği, yeniden bağlan, IP yenile…), hız ölçümü, dış IP sorgusu ve ağ taraması
yalnızca düğmeye basıp onaylayınca çalışır."""
import subprocess
import threading

from PyQt6.QtCore import QObject, QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import (QCheckBox, QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget)

from ..glass import GlassMenu
from .. import actions, icons, netwatch
from ..collect import netview as V
from ..config import log_error, prefs
from ..i18n import t
from ..theme import color, qcolor, theme
from ..widgets import IconButton
from ..widgets.table import Col
from .doctor import _pill
from .health import ftime
from .programs import ProgramsPage, SubTab
from .system import Card, CardColumns

ICON = {"pc": "computer", "link": "wifi", "ip": "network", "router": "hub", "modem": "storage", "isp": "plug",
        "internet": "globe", "dns": "view_list", "web": "desktop"}


class _Bridge(QObject):
    done = pyqtSignal(object)
    failed = pyqtSignal(str)
    progress = pyqtSignal(str)
    speed = pyqtSignal(object)
    pubip = pyqtSignal(object)
    fixed = pyqtSignal(bool)


class Worker(QWidget):
    """Arka planda toplayan sekme tabanı (COM açık iş parçacığı)."""
    key = ""

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.loaded = self.loading = False
        self._b = _Bridge()
        self._b.done.connect(self._done)
        self._b.failed.connect(self._failed)
        self._b.progress.connect(lambda s: self.set_status(s))

    def background(self, fn, signal):
        b = self._b

        def run():
            from ..collect import wmi
            try:
                with wmi.com_thread():
                    r = fn()
            except Exception as e:
                log_error(f"network/{self.key}: {e!r}")
                b.failed.emit(str(e))
                return
            try:
                signal.emit(r)
            except RuntimeError:
                pass                    # pencere kapandı
        threading.Thread(target=run, name="mergen-net-" + self.key, daemon=True).start()

    def ensure_loaded(self):
        if not self.loaded and not self.loading:
            self.load()

    def load(self):
        if self.loading:
            return
        self.loading = True
        self.set_status(t("loading"))
        self.background(self.collect, self._b.done)

    def _done(self, r):
        self.loading, self.loaded = False, True
        self.show_result(r)

    def _failed(self, msg):
        self.loading = False
        self.set_status(t("load_failed", msg=msg))

    def set_status(self, text):
        self.status.setText(text)

    def set_filter(self, text):
        pass


# ================================================================================================ durum
class Chain(QWidget):
    """Bilgisayardan web sitesine zincir: her halkanın simgesi, adı ve sonucu; kopan halka çarpıyla işaretlenir."""

    def __init__(self):
        super().__init__()
        self.links = []
        self.setMinimumHeight(112)
        theme.bind(self, lambda w: w.update())

    def set_links(self, links):
        # IP adresi ekranda açıkta durmasın (Bağlantı bilgileri'nde istenirse görünür)
        links = [dict(c, text="" if c["key"] in ("ip", "isp") and c["state"] == "ok" else c["text"]) for c in links]
        self.links = links
        self.setAccessibleName(", ".join(f"{t('net_chain_' + c['key'])}: {c['state']} {c['text']}" for c in links))
        self.update()

    def sizeHint(self):
        return QSize(900, 112)

    def paintEvent(self, _e):
        if not self.links:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        n = len(self.links)
        step = self.width() / n
        r = 21
        y = 30
        text, dim, line = qcolor("text"), qcolor("text3"), qcolor("divider")
        mark = {"ok": QColor("#4caf50"), "warn": QColor("#e0a030"), "bad": QColor("#e05050"), "skip": dim}
        for i, c in enumerate(self.links):
            x = step * (i + 0.5)
            if i:
                broken = c["state"] in ("bad", "skip")
                pen = QPen(line if c["state"] == "skip" else mark[c["state"]], 2)
                if broken:
                    pen.setStyle(Qt.PenStyle.DashLine)
                p.setPen(pen)
                p.drawLine(QPointF(x - step + r + 4, y), QPointF(x - r - 4, y))
        f, b = QFont(self.font()), QFont(self.font())
        f.setPixelSize(11)
        b.setPixelSize(12)
        b.setBold(True)
        for i, c in enumerate(self.links):
            x = step * (i + 0.5)
            col = mark[c["state"]]
            p.setPen(QPen(col, 2))
            p.setBrush(qcolor("card"))
            p.drawEllipse(QPointF(x, y), r, r)
            pm = icons.pixmap(ICON[c["key"]], color("text3" if c["state"] == "skip" else "text"), 20)
            p.drawPixmap(QPointF(x - 10, y - 10), pm)
            if c["state"] != "skip":                       # renge ek olarak biçim: ✓ / ! / ✕
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(col)
                p.drawEllipse(QPointF(x + 15, y + 15), 8, 8)
                p.setPen(QColor("#ffffff"))
                p.setFont(b)
                p.drawText(QRectF(x + 7, y + 7, 16, 16), Qt.AlignmentFlag.AlignCenter,
                           {"ok": "✓", "warn": "!", "bad": "✕"}[c["state"]])
            p.setFont(b)
            p.setPen(dim if c["state"] == "skip" else text)
            p.drawText(QRectF(x - step / 2, y + 30, step, 18), Qt.AlignmentFlag.AlignCenter,
                       p.fontMetrics().elidedText(t("net_chain_" + c["key"]), Qt.TextElideMode.ElideRight, int(step) - 4))
            p.setFont(f)
            p.setPen(qcolor("text2"))
            p.drawText(QRectF(x - step / 2, y + 49, step, 18), Qt.AlignmentFlag.AlignCenter,
                       p.fontMetrics().elidedText(c["text"], Qt.TextElideMode.ElideRight, int(step) - 6))
        p.end()


class StatusTab(Worker):
    key = "netstatus"

    def __init__(self, page):
        super().__init__(page)
        self.result = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        bar = QHBoxLayout()
        bar.setSpacing(6)
        self.status = QLabel("")
        self.status.setObjectName("Secondary")
        bar.addWidget(self.status, 1)
        self.b_fix = _pill(t("net_fix"), self.fix_menu)
        self.b_speed = _pill(t("net_speed"), self.speed)
        self.b_ip = _pill(t("net_pubip"), self.public_ip)
        self.b_run = _pill(t("net_run"), self.load)
        for b in (self.b_fix, self.b_speed, self.b_ip, self.b_run):
            bar.addWidget(b)
        v.addLayout(bar)
        inner = QWidget()
        self.lay = QVBoxLayout(inner)
        self.lay.setContentsMargins(0, 0, 6, 12)
        self.lay.setSpacing(10)
        top = self._card()
        tl = top.layout()
        self.title = self._label("", "CardTitle")
        self.detail = self._label("", None)
        self.fix = self._label("", "Secondary")
        self.chain = Chain()
        self.extra = self._label("", "Secondary")
        self.extra.hide()
        for w in (self.title, self.detail, self.fix):
            tl.addWidget(w)
        tl.addSpacing(8)
        tl.addWidget(self.chain)
        tl.addWidget(self.extra)
        self.lay.addWidget(top)
        self.box = QVBoxLayout()
        self.box.setSpacing(8)
        self.lay.addLayout(self.box)
        self.lay.addStretch(1)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setWidget(inner)
        v.addWidget(sc, 1)
        self._b.pubip.connect(self._pub_done)
        self._b.fixed.connect(self._fixed)

    @staticmethod
    def _card():
        c = QFrame()
        c.setObjectName("Card")
        c.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        lay = QVBoxLayout(c)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(4)
        return c

    @staticmethod
    def _label(text, name):
        w = QLabel(text)
        w.setTextFormat(Qt.TextFormat.PlainText)
        w.setWordWrap(True)
        if name:
            w.setObjectName(name)
        w.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        return w

    def collect(self):
        from ..collect import netdiag
        return netdiag.diagnose(self._b.progress.emit)

    def load(self):
        self.b_run.setEnabled(False)
        super().load()
        if self.result is None:
            self.title.setText(t("net_testing"))

    def _failed(self, msg):
        self.b_run.setEnabled(True)
        self._busy(False)
        super()._failed(msg)

    def show_result(self, r):
        import time
        self.result = r
        self.b_run.setEnabled(True)
        self.set_status(time.strftime("%H:%M:%S", time.localtime(r["data"]["time"])))
        self.title.setText(r["title"])
        self.detail.setText(r["detail"])
        self.fix.setText(t("net_do", text=r["fix"]) if r["fix"] else "")
        self.fix.setVisible(bool(r["fix"]))
        self.chain.set_links(r["chain"])
        while self.box.count():
            w = self.box.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        top = r["title"]
        for f in r["findings"]:
            if f["title"] in top and not f["action"]:
                continue                        # ana karar zaten üstte yazıyor
            # üstte yazan karar: burada yalnızca düğmesi kalsın, açıklama tekrarlanmasın
            self.box.addWidget(self._finding(dict(f, why="", fix="") if f["title"] in top else f))
        if not self.box.count():
            self.box.addWidget(self._label(t("net_nothing"), "Secondary"))

    def _finding(self, f):
        c = self._card()
        h = QHBoxLayout()
        h.setSpacing(8)
        tl = self._label(f["title"], "GroupTitle")
        h.addWidget(tl, 1)
        badge = QLabel(t({"crit": "dr_sev_crit", "warn": "dr_sev_warn", "info": "dr_sev_info"}[f["sev"]]))
        badge.setObjectName("Badge")
        h.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)
        fn = self._action(f["action"])
        if fn:
            h.addWidget(_pill(fn[0], fn[1]))
        c.layout().addLayout(h)
        if f["why"]:
            c.layout().addWidget(self._label(f["why"], None))
        if f["fix"]:
            c.layout().addWidget(self._label(f["fix"], "Secondary"))
        return c

    def _action(self, a):
        uri = {"settings": "ms-settings:network-status", "settings_wifi": "ms-settings:network-wifi",
               "settings_proxy": "ms-settings:network-proxy", "settings_time": "ms-settings:dateandtime"}
        if a in uri:
            return t("net_open"), lambda: actions.open_url(uri[a])
        if a == "portal":
            from ..collect.netdiag import TEST_URL
            return t("net_open"), lambda: actions.open_url(TEST_URL)
        go = {"devices": ("devices", None), "services": ("programs", "services"), "dns": ("tweaks", "dns"),
              "modem": ("network", "netrouter")}
        if a in go:
            return t("net_open"), lambda: self.go(*go[a])
        if a == "renew":
            return t("net_fix_renew"), self.renew
        if a == "reconnect":
            return t("net_fix_reconnect"), self.reconnect
        return None

    def go(self, page, tab):
        win = self.window()
        if page == "network":
            self.page.show_tab(tab)
        elif hasattr(win, "show_page"):
            win.show_page(page)
            p = win.pages.get(page)
            if tab and p is not None and hasattr(p, "show_tab"):
                p.show_tab(tab)

    # ---- düzeltmeler
    def _primary(self):
        d = (self.result or {}).get("data") or {}
        return d.get("primary") or next((x for x in d.get("adapters", []) if not x["virtual"] and x["connected"]), None) \
            or next((x for x in d.get("adapters", []) if not x["virtual"]), None)

    def fix_menu(self):
        m = GlassMenu(self)
        a = self._primary()
        w = (self.result or {}).get("data", {}).get("wifi")
        for key, fn, on in (
                            ("net_fix_dns", self.flush_dns, True), ("net_fix_reconnect", self.reconnect, bool(w)),
                            ("net_fix_renew", self.renew, bool(a)), ("net_fix_restart", self.restart, bool(a)),
                            ("net_fix_settings", lambda: actions.open_url("ms-settings:network-status"), True),
                            ("net_fix_more", lambda: self.go("tweaks", "fixes"), True)):
            x = m.addAction(t(key))
            x.setEnabled(on)
            x.triggered.connect(lambda _c=False, f=fn: f())
        m.exec(self.b_fix.mapToGlobal(self.b_fix.rect().bottomLeft()))

    def _ask(self, key, details=None, **kw):
        return actions.confirm(self, t(key), t(key + "_q", **kw), t("net_apply"), destructive=False, details=details)

    def flush_dns(self):
        if self._ask("net_fix_dns", "ipconfig /flushdns"):
            self._run(lambda: subprocess.run(["ipconfig", "/flushdns"], capture_output=True, timeout=20,
                                             creationflags=subprocess.CREATE_NO_WINDOW).returncode == 0)

    def reconnect(self):
        w = (self.result or {}).get("data", {}).get("wifi")
        a = self._primary()
        if not w or not a or not w.get("ssid"):
            return
        if not self._ask("net_fix_reconnect", "netsh wlan disconnect\nnetsh wlan connect", name=w["ssid"]):
            return

        def run():
            import time
            kw = dict(capture_output=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
            iface = f"interface={a['name']}"
            profile = w.get("profile") or w["ssid"]
            subprocess.run(["netsh", "wlan", "disconnect", iface], **kw)
            time.sleep(2)
            ok = subprocess.run(["netsh", "wlan", "connect", f"name={profile}", iface], **kw).returncode == 0
            time.sleep(6)
            return ok
        self._run(run)

    def renew(self):
        a = self._primary()
        if not a or not self._ask("net_fix_renew", f"ipconfig /release \"{a['name']}\"\nipconfig /renew \"{a['name']}\""):
            return
        n = actions.ps_quote(a["name"])
        self._elevated(f"ipconfig /release {n}; Start-Sleep 1; ipconfig /renew {n}; exit $LASTEXITCODE")

    def restart(self):
        a = self._primary()
        if not a or not self._ask("net_fix_restart", f"Restart-NetAdapter \"{a['name']}\"", name=a["name"]):
            return
        self._elevated(f"Restart-NetAdapter -Name {actions.ps_quote(a['name'])} -Confirm:$false -ErrorAction Stop; Start-Sleep 5")

    def _elevated(self, cmd):
        def run():
            ok, code = actions.powershell_elevated(cmd)
            return bool(ok) and not code
        self._run(run)

    def _run(self, fn):
        self._busy(True)
        self.background(fn, self._b.fixed)

    def _busy(self, on):
        for b in (self.b_fix, self.b_speed, self.b_ip):
            b.setEnabled(not on)

    def _fixed(self, ok):
        self._busy(False)
        if not ok:
            self.set_status(t("net_failed"))
            return
        self.load()
        self.set_status(t("net_done"))

    # ---- hız / dış IP
    def speed(self):
        self.page.show_tab("nettest")
        self.page.tab("nettest").start("speed")

    def public_ip(self):
        if not actions.confirm(self, t("net_pubip"), t("net_pub_confirm"), t("net_pub_ask"), destructive=False):
            return
        self._busy(True)

        def run():
            from ..collect import netdiag
            return netdiag.public_ip()
        self.background(run, self._b.pubip)

    def _pub_done(self, r):
        self._busy(False)
        self._extra("ip", t("net_pub_res", ip=r["ip"], country=r["country"]) if r else t("net_pub_fail"))

    def _extra(self, key, text):
        self._extras = getattr(self, "_extras", {})
        self._extras[key] = text
        self.extra.setText("\n".join(self._extras.values()))
        self.extra.show()


# ================================================================================================ kartlı sekmeler
class NetCard(Card):
    def __init__(self, sid, page):
        super().__init__(sid, page)
        self.links = QHBoxLayout()
        self.layout().addLayout(self.links)

    def set_title(self, text):
        self.title.setText(text)

    def set_web(self, url):
        while self.links.count():
            w = self.links.takeAt(0).widget()
            if w:
                w.deleteLater()
        if url:
            self.links.addWidget(_pill(t("net_open_web"), lambda: actions.open_url(url)))
            self.links.addStretch(1)


class CardsTab(Worker):
    """Kişisel değerleri gizleyen kartlar (Sistem sekmesinin kartı). Alt sınıf cards(r) → [(sid, başlık, veri, web)]."""
    note = None

    def __init__(self, page):
        super().__init__(page)
        self.filter_text = ""
        self.show_personal = bool(prefs.get("net_show_personal", False))
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        bar = QHBoxLayout()
        self.status = QLabel("")
        self.status.setObjectName("Secondary")
        self.status.setWordWrap(True)
        bar.addWidget(self.status, 1)
        self.eye = IconButton("visibility", "", 36, 20)
        self.eye.clicked.connect(self.toggle)
        bar.addWidget(self.eye)
        bar.addWidget(_pill(t("refresh"), self.load))
        v.addLayout(bar)
        self.cols = CardColumns()
        inner = QWidget()
        iv = QVBoxLayout(inner)
        iv.setContentsMargins(0, 0, 6, 12)
        iv.addWidget(self.cols)
        iv.addStretch(1)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setWidget(inner)
        v.addWidget(sc, 1)
        self.all = []
        self._eye()

    def _eye(self):
        self.eye.set_icon_name("visibility_off" if self.show_personal else "visibility")
        self.eye.setToolTip(t("net_hide" if self.show_personal else "net_show"))

    def toggle(self):
        self.show_personal = not self.show_personal
        prefs.set("net_show_personal", self.show_personal)
        self._eye()
        for c in self.all:
            c.refresh_hidden()

    def flash(self, text):
        self.set_status(text)

    def show_result(self, r):
        self.set_status(t(self.note) if self.note else "")
        old, self.all = self.all, []
        for i, (sid, title, data, web) in enumerate(self.cards(r)):
            c = next((x for x in old if x.sid == sid), None)
            if c is None:
                c = NetCard(sid, self)
            else:
                old.remove(c)
            data = dict(data, id=sid, rows=data.get("rows", []), groups=data.get("groups", []))
            c.set_data(data)
            c.set_title(title)
            c.set_web(web)
            self.all.append(c)
        for c in old:
            c.hide()
            c.deleteLater()
        self.cols.set_cards(self.all)

    def set_filter(self, text):
        self.filter_text = text
        for c in self.all:
            c.apply_filter(text)
        self.cols.relayout()


class InfoTab(CardsTab):
    key = "netinfo"

    def collect(self):
        from ..collect import netinfo, netprobe, wlan
        ads = netinfo.adapters()
        a = netinfo.primary(ads)
        cur, _rows = netinfo.wifi_now()
        return {"adapters": ads, "wifi": cur, "gen": wlan.adapter_gen(),
                "hops": netprobe.trace() if a else [], "gateway": a and a["gateway"]}

    def cards(self, r):
        a = next((x for x in r["adapters"] if x["primary"]), None)
        out = []
        out.append(("net_conn", t("sec_net_conn"), {"rows": V.adapter_rows(a)} if a else
                    {"rows": [V.row("Durum", "Status", t("net_no_conn"))]}, None))
        if r["wifi"]:
            out.append(("net_wifi", t("sec_net_wifi"), {"rows": V.wifi_rows(r["wifi"], r["gen"])}, None))
        if r["hops"]:
            out.append(("net_path", t("sec_net_path"), {"rows": V.path_rows(r)}, None))
        others = [x for x in r["adapters"] if x is not a]
        if others:
            out.append(("net_other", t("sec_net_other"), {"groups": [
                {"title": x["name"], "badge": t("val_connected") if x["connected"] else None,
                 "icon": "wifi" if x["wifi"] else "ethernet",
                 "rows": [q for q in V.adapter_rows(x)[1:] if q["v"] is not None]} for x in others]}, None))
        return out


class RouterTab(CardsTab):
    key = "netrouter"
    note = "net_login_note"

    def collect(self):
        from ..collect import netinfo, wlan
        return netinfo.routers(bss=wlan.nearby(rescan=True))

    def cards(self, rs):
        self.page.routers = rs
        out = []
        for i, r in enumerate(rs):
            role = t("sec_net_router") if r["gateway"] else t("sec_net_modem")
            out.append((f"net_router{i}", f"{role}: {V.router_title(r)}", {"rows": V.router_rows(r)}, r["web"]))
        if not out:
            out.append(("net_conn", t("sec_net_router"), {"rows": [V.row("Durum", "Status", t("net_no_conn"))]}, None))
        return out


# ================================================================================================ tablolar
class NearTab(SubTab):
    key = "netnear"
    name = "net_near"
    default_sort = ["signal", 1]

    def columns(self):
        return [
            Col("ssid", "col_ssid", lambda r: r["ssid"] or t("net_hidden_ssid"), width=220, stretch=True),
            Col("mine", "col_state", lambda r: t("net_mine") if r.get("mine") else "", width=100,
                badge=lambda r: r.get("mine")),
            Col("gen", "col_gen", lambda r: f"Wi-Fi {r['gen']}" if r["gen"] else "", sort=lambda r: r["gen"] or 0, width=75),
            Col("signal", "col_signal", lambda r: V.signal(r["rssi"]), sort=lambda r: r["rssi"], width=130),
            Col("band", "col_band", lambda r: V.num(r["band"] or ""), width=75),
            Col("channel", "col_channel", lambda r: str(r["channel"] or ""), sort=lambda r: r["channel"] or 0, right=True, width=65),
            Col("width", "col_width", lambda r: f"{r['width']} MHz", sort=lambda r: r["width"], right=True, width=80),
            Col("rate", "col_maxrate", lambda r: f"{r['max_rate']} Mb/s" if r["max_rate"] else "",
                sort=lambda r: r["max_rate"] or 0, right=True, width=105),
            Col("streams", "col_streams", lambda r: f"{r['streams']}×{r['streams']}" if r["streams"] else "", width=65),
            Col("sec", "col_sec", lambda r: r["security"] or "—", width=100),
            Col("util", "col_util", lambda r: f"%{r['util']}" if r["util"] is not None else "",
                sort=lambda r: r["util"] or 0, right=True, width=75),
            Col("sta", "col_stations", lambda r: str(r["stations"]) if r["stations"] is not None else "", right=True, width=90,
                visible=False),
            Col("vendor", "col_vendor", lambda r: " ".join(x for x in (r["maker"], r["model"]) if x), width=170),
            Col("country", "col_country", lambda r: r["country"] or "", width=60, visible=False),
            Col("bssid", "col_bssid", lambda r: r["bssid"], width=140, visible=False),
        ]

    def collect(self):
        from ..collect import wifi, wlan
        self._bridge.progress.emit(t("net_wscan"))
        rows = wlan.nearby(rescan=True)
        mine = {x.get("bssid") for x in wifi.info()}
        for r in rows:
            r["mine"] = r["bssid"] in mine
        return rows

    def update_status(self):
        self.status.setText(t("net_near_status", n=len(self.table.rows())))

    def activate(self, r):
        from .doctor import TextDialog
        TextDialog(self, r["ssid"] or t("net_hidden_ssid"), "\n".join(
            f"{x['l']}: {x['v']}" for x in V.ap_rows(r) if x["v"] is not None)).exec()

    def menu(self, m, r):
        self.copy_menu(m, [("col_ssid", r["ssid"]), ("col_bssid", r["bssid"]), ("col_vendor", r["model"])])


class DevicesTab(SubTab):
    key = "netdev"
    name = "net_dev"
    default_sort = ["ip", 0]
    scan = False

    def build_bar(self, bar):
        bar.addWidget(_pill(t("net_scan"), self.start_scan))

    def columns(self):
        return [
            Col("name", "col_name", lambda r: r["name"] or "—", width=220, stretch=True),
            Col("kind", "col_kind", lambda r: t("net_kind_" + r["kind"]), width=120, badge=lambda r: r["kind"] != "device"),
            Col("ip", "col_ip", lambda r: r["ip"], sort=lambda r: tuple(map(int, r["ip"].split("."))), width=130),
            Col("mac", "col_mac", lambda r: r["mac"] or "", width=145),
            Col("ms", "col_ping", lambda r: f"{V.num(r['ms'])} ms" if r["ms"] is not None else "",
                sort=lambda r: r["ms"] or 9999, right=True, width=110),
            Col("detail", "col_detail", lambda r: r["detail"] or (t("net_random") if r["random"] else ""), width=260),
        ]

    def start_scan(self):
        if actions.confirm(self, t("net_scan"), t("net_scan_q"), t("net_scan_start"), destructive=False):
            self.scan = True
            self.load()

    def collect(self):
        from ..collect import netinfo
        scan, self.scan = self.scan, False
        if scan:
            self._bridge.progress.emit(t("net_scanning"))
        return netinfo.devices(scan=scan)

    def update_status(self):
        self.status.setText(t("net_dev_status", n=len(self.table.rows())))

    def menu(self, m, r):
        self.add(m, "net_open_web", lambda: actions.open_url(f"http://{r['ip']}/"), r["kind"] != "me")
        self.copy_menu(m, [("col_ip", r["ip"]), ("col_mac", r["mac"]), ("col_name", r["name"])])


def chosen(r):
    """Kullanıcının / Windows'un ağ değiştirmesi ya da uyku: kopma sayılmaz."""
    return r["kind"] == "wifi_off" and r["cause"] in ("user", "switched", "sleep")


class HistoryTab(SubTab):
    key = "nethist"
    name = "net_hist"
    default_sort = ["time", 1]

    def build_bar(self, bar):
        self.cb = QCheckBox(t("net_watch"))
        self.cb.setToolTip(t("net_watch_tip"))
        self.cb.setChecked(netwatch.enabled())
        self.cb.toggled.connect(netwatch.set_enabled)
        bar.addWidget(self.cb)

    def columns(self):
        return [
            Col("time", "col_time", lambda r: ftime(r["time"]), sort=lambda r: r["time"], width=130),
            Col("what", "col_what", lambda r: t("nh_" + ("wifi_switch" if chosen(r) else r["kind"])), width=160,
                badge=lambda r: r["kind"] in ("out", "dhcp", "ipclash")),
            Col("net", "col_net", lambda r: r["net"], width=200),
            Col("gap", "col_gap", lambda r: V.duration(r["gap"]) or "", sort=lambda r: r["gap"] or 0, right=True, width=100),
            Col("cause", "col_cause", lambda r: (t("nc_" + r["cause"]) if r["cause"] and r["cause"] != "other" else "")
                or r["reason"], width=380, stretch=True, tip=lambda r: r["reason"]),
        ]

    def muted(self, r):
        return r["kind"] in ("wifi_on", "dns") or chosen(r)

    def collect(self):
        from ..collect import netinfo
        rows = netinfo.history()
        for i, o in enumerate(netwatch.outages()):
            s, e = netinfo._t(o["start"]), netinfo._t(o["end"])
            rows.append({"id": f"out{i}", "time": o["start"], "kind": "out", "net": "", "reason": "", "code": 0,
                         "cause": "at_" + (o.get("where") or "isp"),
                         "gap": int((e - s).total_seconds()) if s and e else None})
        return rows

    def update_status(self):
        rows = self.table.rows()
        self.status.setText(t("net_hist_status", off=sum(r["kind"] == "wifi_off" and not chosen(r) for r in rows),
                              outs=sum(r["kind"] == "out" for r in rows)))


# ================================================================================================ testler
class _TestBridge(QObject):
    result = pyqtSignal(str, object)
    progress = pyqtSignal(str, str)


class TestsTab(QWidget):
    """Hız, kararlılık, DNS hızı, site erişimi, rota + MTU, IPv6 — her biri kendi kartında, yalnızca düğmeyle çalışır."""
    key = "nettest"
    ICONS = {"speed": "bolt", "stability": "show_chart", "dns": "view_list", "sites": "globe", "route": "network",
             "ipv6": "plug"}

    def __init__(self, page):
        super().__init__()
        from ..collect import nettests
        self.page = page
        self.loaded = False
        self.running = None
        self.queue = []
        self.cards = {}
        self._b = _TestBridge()
        self._b.result.connect(self._result)
        self._b.progress.connect(self._progress)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        bar = QHBoxLayout()
        self.status = QLabel(t("nt_intro"))
        self.status.setObjectName("Secondary")
        self.status.setWordWrap(True)
        bar.addWidget(self.status, 1)
        self.b_all = _pill(t("nt_run_all"), self.run_all)
        bar.addWidget(self.b_all)
        v.addLayout(bar)
        inner = QWidget()
        self.lay = QVBoxLayout(inner)
        self.lay.setContentsMargins(0, 0, 6, 12)
        self.lay.setSpacing(10)
        for k in nettests.KINDS:
            self.cards[k] = self._make_card(k)
            self.lay.addWidget(self.cards[k]["frame"])
        self.lay.addStretch(1)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setWidget(inner)
        v.addWidget(sc, 1)

    def _make_card(self, k):
        from ..widgets import IconLabel
        c = StatusTab._card()
        lay = c.layout()
        h = QHBoxLayout()
        h.setSpacing(8)
        h.addWidget(IconLabel(self.ICONS[k], 20, "text2"))
        h.addWidget(StatusTab._label(t("nt_" + k), "CardTitle"), 1)
        when = StatusTab._label("", "Secondary")
        h.addWidget(when)
        run = _pill(t("nt_run"), lambda k=k: self.start(k))
        h.addWidget(run)
        lay.addLayout(h)
        lay.addWidget(StatusTab._label(t("nt_" + k + "_desc"), "Secondary"))
        body = QVBoxLayout()
        body.setSpacing(6)
        body.setContentsMargins(0, 6, 0, 0)
        lay.addLayout(body)
        return {"frame": c, "when": when, "run": run, "body": body}

    # ---- yaşam döngüsü
    def ensure_loaded(self):
        if self.loaded:
            return
        self.loaded = True
        from ..collect import nettests
        for k, x in nettests.last().items():
            if k in self.cards and isinstance(x, dict) and "result" in x:
                self._render(k, x["result"], x.get("time"))

    def set_filter(self, text):
        q = (text or "").casefold()
        for k, c in self.cards.items():
            c["frame"].setVisible(not q or q in t("nt_" + k).casefold() or q in t("nt_" + k + "_desc").casefold())

    # ---- çalıştırma
    def start(self, k, confirmed=False):
        if self.running:
            if k not in self.queue and k != self.running:
                self.queue.append(k)
            return False
        if k == "speed" and not confirmed and not actions.confirm(self, t("net_speed"), t("net_speed_confirm"),
                                                                  t("net_speed_start"), destructive=False):
            self._next()
            return False
        self.running = k
        self._busy(True)
        c = self.cards[k]
        self._clear(c["body"])
        c["when"].setText(t("nt_running"))
        b = self._b

        def work():
            from ..collect import nettests, wmi
            try:
                with wmi.com_thread():
                    r = nettests.run(k, lambda *a: b.progress.emit(k, self._ptext(k, a)))
            except Exception as e:  # noqa: BLE001
                log_error(f"nettest {k}: {e!r}")
                r = {"error": str(e)}
            try:
                b.result.emit(k, r)
            except RuntimeError:
                pass
        threading.Thread(target=work, daemon=True, name="mergen-nettest-" + k).start()
        return True

    @staticmethod
    def _ptext(k, a):
        if k == "speed" and len(a) == 2:           # hız: ("down" | "up", Mb/s)
            return t("net_speed_" + a[0], v=f"{a[1]:.0f}")
        return str(a[0]) if a else ""

    def run_all(self):
        from ..collect import nettests
        if self.running:
            return
        if not actions.confirm(self, t("nt_run_all"), t("nt_run_all_q"), t("nt_run_all"), destructive=False):
            return
        self.queue = [k for k in nettests.KINDS if k != "speed"] + ["speed"]
        first = self.queue.pop(0)
        self._all = True
        self.start(first)

    def _next(self):
        if self.queue:
            k = self.queue.pop(0)
            self.start(k, confirmed=getattr(self, "_all", False))
        else:
            self._all = False

    def _busy(self, on):
        for c in self.cards.values():
            c["run"].setEnabled(not on)
        self.b_all.setEnabled(not on)

    def _progress(self, k, text):
        if k in self.cards and text:
            self.cards[k]["when"].setText(text)

    def _result(self, k, r):
        import time as _time
        self.running = None
        self._busy(False)
        if "error" in r:
            self.cards[k]["when"].setText(t("load_failed", msg=r["error"]))
        else:
            self._render(k, r, _time.time())
        self._next()

    # ---- görünüm
    @staticmethod
    def _clear(lay):
        while lay.count():
            it = lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.deleteLater()
            elif it.layout() is not None:
                TestsTab._clear(it.layout())

    def _render(self, k, r, when):
        from PyQt6.QtWidgets import QGridLayout
        from ..collect import nettests
        c = self.cards[k]
        c["when"].setText(ftime_ago(when))
        body = c["body"]
        self._clear(body)
        v = nettests.view(k, r)
        if v["metrics"]:
            row = QHBoxLayout()
            row.setSpacing(8)
            for name, val in v["metrics"]:
                tile = QFrame()
                tile.setObjectName("SumTile")
                tile.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
                tl = QVBoxLayout(tile)
                tl.setContentsMargins(14, 8, 14, 8)
                tl.setSpacing(0)
                cap = QLabel(name)
                cap.setObjectName("Secondary")
                val_l = QLabel(val)
                val_l.setObjectName("SumValue")
                tl.addWidget(cap)
                tl.addWidget(val_l)
                row.addWidget(tile)
            row.addStretch(1)
            w = QWidget()
            w.setLayout(row)
            row.setContentsMargins(0, 0, 0, 0)
            body.addWidget(w)
        if v["rows"]:
            g = QWidget()
            grid = QGridLayout(g)
            grid.setContentsMargins(0, 2, 0, 2)
            grid.setHorizontalSpacing(14)
            grid.setVerticalSpacing(3)
            for i, (name, val, note, ok) in enumerate(v["rows"]):
                mark = QLabel("✓" if ok else "✕")
                mark.setObjectName("Secondary" if ok else "RowValue")
                grid.addWidget(mark, i, 0)
                grid.addWidget(QLabel(name), i, 1)
                vl = QLabel(val)
                vl.setObjectName("RowValue")
                grid.addWidget(vl, i, 2)
                nl = QLabel(note)
                nl.setObjectName("Secondary")
                grid.addWidget(nl, i, 3)
            grid.setColumnStretch(4, 1)
            body.addWidget(g)
        notes = list(v["notes"])
        if k == "speed":
            hist = nettests.speed_history()[:-1][-5:]
            if hist:
                notes.append(t("nt_speed_hist") + "  " + " · ".join(
                    f"{nettests._mbps(x['down'])} / {nettests._mbps(x['up'])}" for x in reversed(hist)))
        if notes:
            body.addWidget(StatusTab._label("\n".join(notes), None))
        if v.get("suggest_dns"):
            name = v["suggest_dns"]
            body.addWidget(_pill(t("nt_use_dns", name=name.replace("_", " ")), lambda: self.page.go_dns(name)),
                           0, Qt.AlignmentFlag.AlignLeft)


def ftime_ago(ts):
    if not ts:
        return ""
    import time as _time
    d = max(0, int(_time.time() - ts))
    if d < 60:
        return t("nt_just_now")
    if d < 3600:
        return t("nt_min_ago", n=d // 60)
    return ftime(_time.strftime("%Y-%m-%dT%H:%M:%S", _time.localtime(ts)))


# ================================================================================================ sayfa
# ================================================================================================ güvenlik
class NetSecTab(Worker):
    """Ağ / IP güvenliği: açık kapılar (UPnP), bu bilgisayar, Wi-Fi, DNS, modem; isteğe bağlı kara liste (onaylı)."""
    key = "netsec"
    ICONS = {"exposed": "globe", "pc": "computer", "wifi": "wifi", "dns": "view_list", "router": "network",
             "blacklist": "shield"}
    ACTION_URI = {"firewall": "windowsdefender://network", "net_profile": "ms-settings:network-wifi",
                  "set_rdp": "ms-settings:remotedesktop", "settings_proxy": "ms-settings:network-proxy"}
    ACTION_GO = {"features": ("tweaks", "fixes"), "dns": ("tweaks", "dns"), "scan": ("security", "security"),
                 "programs": ("programs", "programs")}

    def __init__(self, page):
        super().__init__(page)
        self.data = None
        self.topics = []
        self.filter = ""
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        intro = StatusTab._label(t("ns_intro"), "Secondary")
        v.addWidget(intro)
        bar = QHBoxLayout()
        bar.setSpacing(6)
        self.status = QLabel("")
        self.status.setObjectName("Secondary")
        bar.addWidget(self.status, 1)
        self.b_bl = _pill(t("ns_blacklist"), self.check_blacklist)
        self.b_run = _pill(t("ns_rescan"), self.load)
        bar.addWidget(self.b_bl)
        bar.addWidget(self.b_run)
        v.addLayout(bar)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 0, 6, 12)
        self.box = QVBoxLayout()
        self.box.setSpacing(8)
        lay.addLayout(self.box)
        lay.addStretch(1)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setWidget(inner)
        v.addWidget(sc, 1)
        self._b.pubip.connect(self._bl_done)

    def collect(self):
        from ..collect import netsec
        d = netsec.gather(self._b.progress.emit)
        if self.data and self.data.get("blacklist"):
            d["blacklist"] = self.data["blacklist"]        # yeniden taramada onaylı sonuç kalsın
        return d

    def load(self):
        self.b_run.setEnabled(False)
        super().load()

    def _failed(self, msg):
        self.b_run.setEnabled(True)
        super()._failed(msg)

    def show_result(self, d):
        import time
        from ..collect import netsec
        self.b_run.setEnabled(True)
        self.data = d
        self.topics = netsec.verdict(d)
        n = netsec.counts(self.topics)
        self.set_status(time.strftime("%H:%M:%S", time.localtime(d["time"])) + " · " +
                        (t("fx_sum", **n) if n["crit"] or n["warn"] else t("ns_all_ok")))
        self.page.set_badge(self.key, n["crit"] + n["warn"])
        self.rebuild()

    def set_filter(self, text):
        self.filter = (text or "").casefold()
        if self.data is not None:
            self.rebuild()

    def rebuild(self):
        while self.box.count():
            w = self.box.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        order = {"crit": 0, "warn": 1, "info": 2, "ok": 3}
        for x in sorted(self.topics, key=lambda x: order[x["sev"]]):
            hay = (x["title"] + " ".join(f["title"] + f["why"] for f in x["findings"])).casefold()
            if self.filter in hay:
                self.box.addWidget(self._topic(x))
        listen = (self.data or {}).get("listen") or []
        if listen and (not self.filter or "port" in self.filter or "kapı" in self.filter):
            self.box.addWidget(self._listen_card(listen))

    def _topic(self, x):
        c = StatusTab._card()
        lay = c.layout()
        h = QHBoxLayout()
        h.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(icons.pixmap(self.ICONS.get(x["key"], "info"), color("text2"), 18))
        h.addWidget(ic)
        h.addWidget(StatusTab._label(x["title"], "RowTitle"), 1)
        b = QLabel(t("dr_sev_" + x["sev"]))
        b.setObjectName("Badge" if x["sev"] in ("crit", "warn") else "Secondary")
        h.addWidget(b)
        lay.addLayout(h)
        for f in x["findings"]:
            lay.addSpacing(6)
            r = QHBoxLayout()
            r.setSpacing(8)
            mark = {"crit": "✕ ", "warn": "! ", "info": "", "ok": "✓ "}[f["sev"]]
            r.addWidget(StatusTab._label(mark + f["title"], None), 1)
            if f["action"] and f["sev"] != "ok":
                r.addWidget(_pill(t("ns_open_router") if f["action"] == "router_web" else t("fx_go"),
                                  lambda a=f["action"]: self.act(a)))
            lay.addLayout(r)
            for txt in (f["why"], f["fix"]):
                if txt:
                    lay.addWidget(StatusTab._label(txt, "Secondary"))
        return c

    def _listen_card(self, rows):
        from PyQt6.QtWidgets import QGridLayout
        from ..collect.netsec import RISKY
        c = StatusTab._card()
        lay = c.layout()
        h = QHBoxLayout()
        ic = QLabel()
        ic.setPixmap(icons.pixmap("plug", color("text2"), 18))
        h.addWidget(ic)
        h.addWidget(StatusTab._label(t("ns_listen", n=len(rows)), "RowTitle"), 1)
        lay.addLayout(h)
        lay.addWidget(StatusTab._label(t("ns_listen_note"), "Secondary"))
        g = QGridLayout()
        g.setHorizontalSpacing(18)
        g.setVerticalSpacing(2)
        for i, x in enumerate(rows):
            for j, val in enumerate((str(x["port"]), x["name"] or "?", RISKY.get(x["port"], ""))):
                g.addWidget(StatusTab._label(val, "Secondary" if j == 2 else None), i, j)
        g.setColumnStretch(3, 1)
        lay.addLayout(g)
        return c

    def act(self, a):
        if a == "router_web":
            d = self.data or {}
            gw, web = d.get("gateway"), d.get("web") or {}
            if gw:
                actions.open_url(f"https://{gw}/" if web.get("https") and not web.get("http") else f"http://{gw}/")
        elif a in self.ACTION_URI:
            actions.open_url(self.ACTION_URI[a])
        elif a in self.ACTION_GO:
            page, tab = self.ACTION_GO[a]
            win = self.window()
            if hasattr(win, "open_page"):
                win.open_page(page, tab)

    # ---- kara liste (onaylı: dış IP cloudflare.com'dan öğrenilir, tersine çevrilip listelerin DNS'ine sorulur)
    def check_blacklist(self):
        if not actions.confirm(self, t("ns_blacklist"), t("ns_blacklist_q"), t("ns_blacklist_go"), destructive=False):
            return
        self.b_bl.setEnabled(False)
        self.set_status(t("ns_blacklist_running"))

        def fn():
            from ..collect import netsec
            return netsec.blacklist()
        self.background(fn, self._b.pubip)

    def _bl_done(self, bl):
        self.b_bl.setEnabled(True)
        if self.data is None:
            return
        self.data["blacklist"] = bl
        self.show_result(self.data)


class NetworkPage(ProgramsPage):
    key = "network"
    icon = "wifi"
    TABS = [StatusTab, TestsTab, InfoTab, RouterTab, NearTab, DevicesTab, HistoryTab]
    PREF_TAB = "network_tab"
    routers = None

    def scan_folder(self, path):
        pass

    def go_dns(self, name):
        """Testler › DNS önerisi: Windows ayarları › DNS sekmesini açar (seçim ve onay orada)."""
        win = self.window()
        if hasattr(win, "open_page"):
            win.open_page("tweaks", "dns")
            p = win.pages.get("tweaks")
            tab = p.tab("dns") if p is not None and hasattr(p, "tab") else None
            if tab is not None and hasattr(tab, "preselect"):
                tab.preselect(name)
