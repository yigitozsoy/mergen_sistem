"""Çözüm sekmesi: ne çalışmıyor, ne değişti, yedek, hesaplar ve erişim, bağlantılar, kilitli dosya, hata kodu, donanım denemesi.

Bakmak hiçbir şeyi değiştirmez. Değiştiren / yük bindiren işler (yazdırma kuyruğunu temizleme, program kapatma, disk ve işlemci
denemesi) önce onay ister. Veri collect/troubleshoot, protect, changes, conns, locks, errcodes, hwtest'ten arka planda gelir."""
import os
import threading
import time

import psutil
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import (QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QScrollArea, QVBoxLayout,
                             QWidget)

from .. import actions, icons
from ..i18n import is_tr, t
from ..theme import color, qcolor
from ..widgets.table import Col
from .doctor import _pill
from .health import ftime
from .network import StatusTab, Worker
from .programs import ProgramsPage, SubTab, file_icon

SYS32 = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
TOPIC_ICON = {"printer": "printer", "sound": "speaker", "mic": "mic", "camera": "camera", "bluetooth": "bluetooth", "usb": "plug",
              "update": "download", "sleep": "moon", "boot": "bolt", "files": "storage", "recovery": "shield", "remote": "hub",
              "accounts": "person", "forced": "tune", "privacy": "camera"}
URI = {"set_printers": "ms-settings:printers", "set_sound": "ms-settings:sound", "set_mic": "ms-settings:privacy-microphone",
       "set_camera": "ms-settings:privacy-webcam", "set_bt": "ms-settings:bluetooth", "set_update": "ms-settings:windowsupdate",
       "set_backup": "ms-settings:backup", "set_users": "ms-settings:otherusers", "set_signin": "ms-settings:signinoptions",
       "set_rdp": "ms-settings:remotedesktop", "bl_key": "https://aka.ms/myrecoverykey", "bl_set": "ms-settings:deviceencryption"}
GO = {"services": ("programs", "services"), "startup": ("programs", "startup"), "programs": ("programs", "programs"),
      "devices": ("devices", None), "cleanup": ("cleanup", None), "tweak_updates": ("tweaks", "updates"),
      "features": ("tweaks", "fixes"), "upgrade": ("doctor", "upgrade"), "scan": ("doctor", "security")}
TOOL = {"devmgmt": ("mmc.exe", "devmgmt.msc"), "fsmgmt": ("mmc.exe", "fsmgmt.msc"), "sysprotect": ("SystemPropertiesProtection.exe", None),
        "sysadvanced": ("SystemPropertiesAdvanced.exe", None)}
# yazdırma kuyruğu: yalnızca PRINTERS klasöründeki .spl / .shd dosyaları
CLEAR_QUEUE = ("Stop-Service Spooler -Force; Get-ChildItem -LiteralPath (Join-Path $env:SystemRoot 'System32\\spool\\PRINTERS') -File | "
               "Where-Object { $_.Extension -in '.spl','.shd' } | Remove-Item -Force; Start-Service Spooler")


def go(widget, page, tab=None):
    win = widget.window()
    if hasattr(win, "show_page"):
        win.show_page(page)
        p = win.pages.get(page)
        if tab and p is not None and hasattr(p, "show_tab"):
            p.show_tab(tab)


def run_action(widget, a):
    if a in URI:
        actions.open_url(URI[a])
    elif a in GO:
        go(widget, *GO[a])
    elif a in TOOL:
        exe, arg = TOOL[a]
        actions.report(widget, *actions.shell_execute(os.path.join(SYS32, exe), arg))
    elif a == "clear_queue":
        if actions.confirm(widget, t("fx_clear_queue"), t("fx_clear_queue_q"), t("fx_clear_queue"), details=CLEAR_QUEUE):
            widget.background(lambda: actions.powershell_elevated(CLEAR_QUEUE), widget._b.speed)


# ================================================================================================ bulgu kartları
class FindingsTab(Worker):
    """Konu konu kartlar: önce sorunlular; sorunsuz konular tek satır."""

    def __init__(self, page):
        super().__init__(page)
        self.topics = []
        self.filter = ""
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        bar = QHBoxLayout()
        self.status = QLabel("")
        self.status.setObjectName("Secondary")
        bar.addWidget(self.status, 1)
        self.b_run = _pill(t("fx_recheck"), self.load)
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
        self._b.speed.connect(self._fixed)      # nesne taşıyan sinyal: (başarı, kod) çifti

    def load(self):
        self.b_run.setEnabled(False)
        super().load()

    def _failed(self, msg):
        self.b_run.setEnabled(True)
        super()._failed(msg)

    def _fixed(self, r):
        if actions.report(self, *r):
            self.set_status(t("fx_done"))
        self.load()

    def show_result(self, topics):
        self.b_run.setEnabled(True)
        self.topics = topics
        n = {s: sum(f["sev"] == s for x in topics for f in x["findings"]) for s in ("crit", "warn")}
        self.set_status(t("fx_sum", **n) if n["crit"] or n["warn"] else t("fx_sum_ok"))
        self.page.set_badge(self.key, n["crit"] + n["warn"])
        self.rebuild()

    def set_filter(self, text):
        self.filter = (text or "").casefold()
        if self.loaded:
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

    def _topic(self, x):
        c = StatusTab._card()
        lay = c.layout()
        if x["sev"] == "ok" and len(x["findings"]) == 1 and not x["findings"][0]["why"]:
            lay.setContentsMargins(18, 9, 18, 9)
        h = QHBoxLayout()
        h.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(icons.pixmap(TOPIC_ICON.get(x["key"], "info"), color("text2"), 18))
        h.addWidget(ic)
        tl = StatusTab._label(x["title"], "GroupTitle")
        tl.setWordWrap(False)
        h.addWidget(tl)
        one = x["findings"][0] if x["sev"] == "ok" and len(x["findings"]) == 1 and not x["findings"][0]["why"] else None
        h.addWidget(StatusTab._label(one["title"] if one else "", "Secondary"), 1)
        b = QLabel(t("dr_sev_" + x["sev"]))
        b.setObjectName("Badge" if x["sev"] in ("crit", "warn") else "Secondary")
        h.addWidget(b)
        lay.addLayout(h)
        if one:
            return c
        for f in x["findings"]:
            lay.addSpacing(6)
            r = QHBoxLayout()
            r.setSpacing(8)
            mark = {"crit": "✕ ", "warn": "! ", "info": "", "ok": "✓ "}[f["sev"]]
            r.addWidget(StatusTab._label(mark + f["title"], None), 1)
            if f["action"]:
                key = "fx_clear_queue" if f["action"] == "clear_queue" else "fx_go"
                r.addWidget(_pill(t(key), lambda a=f["action"]: run_action(self, a)))
            lay.addLayout(r)
            for txt in (f["why"], f["fix"]):
                if txt:
                    lay.addWidget(StatusTab._label(txt, "Secondary"))
        return c


class SolveTab(FindingsTab):
    key = "fxsolve"

    def collect(self):
        from ..collect import troubleshoot
        return troubleshoot.topics(progress=self._b.progress.emit)


class BackupTab(FindingsTab):
    key = "fxbackup"

    def collect(self):
        from ..collect import protect
        return protect.backup(self._b.progress.emit)


class AccessTab(FindingsTab):
    key = "fxaccess"

    def collect(self):
        from ..collect import protect
        return protect.access(self._b.progress.emit)


# ================================================================================================ ne değişti
class ChangesTab(SubTab):
    key = "fxchanges"
    name = "fx_changes"
    default_sort = ["time", 1]
    days = 30

    def build_bar(self, bar):
        self.chips = {}
        from ..widgets import Chip
        for n in (7, 30, 90):
            c = Chip(t("fx_days", n=n))
            c.setChecked(n == self.days)
            c.clicked.connect(lambda _c=False, n=n: self.set_days(n))
            bar.addWidget(c)
            self.chips[n] = c
        self._snap = False
        bar.addWidget(_pill(t("fx_snap"), self.snap, t("fx_snap_tip")))

    def set_days(self, n):
        self.days = n
        for k, c in self.chips.items():
            c.setChecked(k == n)
        self.load()

    def snap(self):
        self._snap = True
        self.load()

    def columns(self):
        return [
            Col("time", "col_time", lambda r: ftime(r["time"])[:10] if r["time"].endswith("T00:00:00") else ftime(r["time"]),
                sort=lambda r: r["time"], width=130),
            Col("what", "col_what", lambda r: t("fx_what_" + r["what"]), width=100, badge=lambda r: r["what"] == "failed"),
            Col("area", "col_kind", lambda r: t("fx_area_" + r["area"]), width=150),
            Col("name", "col_name", lambda r: r["name"], width=360, stretch=True, tip=lambda r: r["name"]),
            Col("detail", "col_detail", lambda r: r["detail"], width=260, tip=lambda r: r["detail"]),
        ]

    def collect(self):
        from ..collect import changes
        if self._snap:
            self._snap = False
            changes.record()
        return changes.collect(self.days)

    def menu(self, m, r):
        self.add(m, "search_online", lambda: actions.search_online(r["name"]))
        self.copy_menu(m, [("col_name", r["name"]), ("col_detail", r["detail"])])


# ================================================================================================ bağlantılar
class ConnsTab(SubTab):
    key = "fxconns"
    name = "fx_conns"

    def build_bar(self, bar):
        self.cb_net = self.check("fx_only_net", "fx_only_net", False)
        self.cb_listen = self.check("fx_show_listen", "fx_show_listen", True)
        bar.addWidget(self.cb_net)
        bar.addWidget(self.cb_listen)

    def columns(self):
        return [
            Col("name", "col_name", lambda r: r["name"], width=200, icon=lambda r: file_icon(r["exe"])),
            Col("pid", "col_pid", lambda r: str(r["pid"]), sort=lambda r: r["pid"], right=True, width=70),
            Col("kind", "col_what", lambda r: t("fx_" + r["kind"]), width=90),
            Col("scope", "col_scope_net", lambda r: t("fx_scope_" + r["scope"]), width=110),
            Col("remote", "col_remote", lambda r: r["host"] or r["remote"], width=260, stretch=True, tip=lambda r: r["remote"]),
            Col("port", "col_port", lambda r: f"{r['port']}" + (f" · {r['service']}" if r["service"] else ""), sort=lambda r: r["port"], width=130),
            Col("proto", "col_proto", lambda r: r["proto"], width=80),
            Col("signer", "col_signer", lambda r: r["signer"] if r["sig"] == "signed" else t("sig_" + r["sig"]) if r["sig"] in ("unsigned", "invalid") else "",
                width=180, badge=lambda r: r["sig"] in ("unsigned", "invalid")),
            Col("exe", "col_location", lambda r: r["exe"], width=300, visible=False),
        ]

    def muted(self, r):
        return r["scope"] == "local"

    def extra_filter(self, r):
        return (not self.cb_net.isChecked() or (r["kind"] == "out" and r["scope"] == "net")) and \
            (self.cb_listen.isChecked() or r["kind"] == "out")

    def collect(self):
        from ..collect import conns
        return conns.collect()

    def update_status(self):
        rows = self.table.rows()
        self.status.setText(t("fx_conn_status", out=sum(r["kind"] == "out" for r in rows), lis=sum(r["kind"] == "listen" for r in rows)))

    def menu(self, m, r):
        self.add(m, "open_folder", lambda: actions.open_folder(r["exe"]), r["exe"])
        self.add(m, "fx_show_proc", lambda: go(self, "processes"))
        self.add(m, "fx_search_port", lambda: actions.search_online(f"{r['proto']} port {r['port']}"))
        self.copy_menu(m, [("col_name", r["name"]), ("col_remote", r["host"] or r["remote"]), ("col_location", r["exe"])])


# ================================================================================================ dosyayı kim kilitliyor
class LockTab(SubTab):
    key = "fxlock"
    name = "fx_lock"

    def build_bar(self, bar):
        self.path = None
        self.result = None
        self.setAcceptDrops(True)
        bar.addWidget(_pill(t("fx_pick_file"), self.pick_file))
        bar.addWidget(_pill(t("fx_pick_folder"), self.pick_folder))

    def columns(self):
        return [
            Col("name", "col_name", lambda r: r["name"], width=240, icon=lambda r: file_icon(r["exe"])),
            Col("pid", "col_pid", lambda r: str(r["pid"]), sort=lambda r: r["pid"], right=True, width=80),
            Col("how", "col_how", lambda r: t("fx_how_" + r["how"]), width=220),
            Col("exe", "col_location", lambda r: r["exe"], width=360, stretch=True),
        ]

    def ensure_loaded(self):
        if self.path is None:
            self.status.setText(t("fx_lock_hint"))

    def load(self):
        if self.path:
            super().load()

    def collect(self):
        from ..collect import locks
        self.result = locks.find(self.path)
        return self.result["rows"]

    def update_status(self):
        r = self.result
        if r:
            n = len(r["rows"])
            self.status.setText(os.path.basename(r["path"]) + ": " + (t("fx_lock_n", n=n) if n else t("fx_lock_none"))
                                + (" " + t("fx_lock_cut", n=r["files"]) if r["truncated"] else ""))

    def set_path(self, p):
        self.path = p
        self.load()

    def pick_file(self):
        p, _f = QFileDialog.getOpenFileName(self, t("fx_pick_file"))
        if p:
            self.set_path(p)

    def pick_folder(self):
        p = QFileDialog.getExistingDirectory(self, t("fx_pick_folder"))
        if p:
            self.set_path(p)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        p = next((u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()), None)
        if p:
            self.set_path(p)

    def menu(self, m, r):
        self.add(m, "fx_end", lambda: self.end(r), r["created"])
        self.add(m, "open_folder", lambda: actions.open_folder(r["exe"]), r["exe"])
        self.copy_menu(m, [("col_name", r["name"]), ("col_location", r["exe"])])

    def end(self, r):
        if not actions.confirm(self, t("fx_end"), t("fx_end_q", name=r["name"], pid=r["pid"]), t("fx_end")):
            return
        try:
            p = psutil.Process(r["pid"])
            if abs(p.create_time() - r["created"]) > 1:         # PID başka sürece geçmiş
                raise psutil.NoSuchProcess(r["pid"])
            p.terminate()
            psutil.wait_procs([p], timeout=2)
        except psutil.AccessDenied:
            QMessageBox.warning(self, "mergen", t("access_denied"))
        except psutil.NoSuchProcess:
            QMessageBox.information(self, "mergen", t("proc_gone"))
        self.load()


# ================================================================================================ hata kodu
class CodeTab(QWidget):
    key = "fxcode"

    def __init__(self, page):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("0x80070005")
        self.edit.setClearButtonEnabled(True)
        self.edit.setMaximumWidth(420)
        self.edit.textChanged.connect(self.update_result)
        v.addWidget(StatusTab._label(t("fx_code_hint"), "Secondary"))
        v.addWidget(self.edit)
        self.box = QVBoxLayout()
        self.box.setSpacing(8)
        v.addLayout(self.box)
        v.addStretch(1)

    def ensure_loaded(self):
        self.edit.setFocus()

    def set_filter(self, _text):
        pass

    def update_result(self, text):
        from ..collect import errcodes
        while self.box.count():
            w = self.box.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        if not text.strip():
            return
        rows = errcodes.explain(text)
        for r in rows or [None]:
            c = StatusTab._card()
            lay = c.layout()
            if r is None:
                lay.addWidget(StatusTab._label(t("fx_code_none"), None))
            else:
                lay.addWidget(StatusTab._label(r["code"], "Secondary"))
                lay.addWidget(StatusTab._label(r["text"], "GroupTitle"))
                if r["fix"]:
                    lay.addWidget(StatusTab._label(r["fix"], None))
                if r["raw"] and r["raw"] not in r["text"]:
                    lay.addWidget(StatusTab._label(t("fx_code_raw", text=r["raw"]), "Secondary"))
            h = QHBoxLayout()
            h.addStretch(1)
            h.addWidget(_pill(t("fx_code_search"), lambda q=text.strip(): actions.search_online(f"Windows {q}")))
            lay.addLayout(h)
            self.box.addWidget(c)


# ================================================================================================ donanım denemesi
class ScreenTest(QWidget):
    """Tam ekran düz renkler."""
    COLORS = ("#ffffff", "#000000", "#ff0000", "#00ff00", "#0000ff", "#808080")

    def __init__(self):
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setCursor(Qt.CursorShape.BlankCursor)
        self.i = 0

    def next(self):
        self.i += 1
        if self.i >= len(self.COLORS):
            self.close()
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(self.COLORS[min(self.i, len(self.COLORS) - 1)]))
        p.end()

    def mousePressEvent(self, _e):
        self.next()

    def keyPressEvent(self, e):
        self.close() if e.key() == Qt.Key.Key_Escape else self.next()


# klavye: tarama kodu → yazı (fiziksel konum; harfler bilgisayarın düzeninden)
KB = [[(1, "Esc"), None, (59, "F1"), (60, "F2"), (61, "F3"), (62, "F4"), (63, "F5"), (64, "F6"), (65, "F7"), (66, "F8"), (67, "F9"),
       (68, "F10"), (87, "F11"), (88, "F12"), (339, "Del")],
      [(41, "")] + [(i, "") for i in range(2, 14)] + [(14, "←", 2)],
      [(15, "Tab", 1.5)] + [(i, "") for i in range(16, 28)] + [(43, "", 1.5)],
      [(58, "Caps", 1.75)] + [(i, "") for i in range(30, 41)] + [(28, "Enter", 2.25)],
      [(42, "Shift", 1.25), (86, "")] + [(i, "") for i in range(44, 54)] + [(54, "Shift", 2.75)],
      [(29, "Ctrl", 1.25), (347, "Win", 1.25), (56, "Alt", 1.25), (57, "", 5.5), (312, "AltGr", 1.25), (285, "Ctrl", 1.25),
       (331, "←"), (328, "↑"), (336, "↓"), (333, "→")]]
MOUSE = [("left", "L"), ("middle", "M"), ("right", "R"), ("back", "4"), ("fwd", "5"), ("up", "▲"), ("down", "▼")]


def key_text(scan):
    """Tuşun etkin klavye düzenindeki yazısı."""
    import ctypes
    u = ctypes.windll.user32
    vk = u.MapVirtualKeyW(scan, 1)
    ch = u.MapVirtualKeyW(vk, 2) & 0x7FFFFFFF if vk else 0
    return chr(ch) if 32 < ch < 0xFFFF else ""


class KeyboardTest(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("fx_t_kb"))
        self.setMinimumSize(760, 400)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.down, self.seen, self.mouse, self.last, self.double = set(), set(), set(), {}, set()
        self.names = {k[0]: k[1] or key_text(k[0]) for row in KB for k in row if k}
        self.names[57] = ""

    def feed(self, scan, down, repeat=False, now=None):
        """Bir tuş olayı (testte de kullanılır)."""
        if repeat or not scan:
            return
        now = time.monotonic() if now is None else now
        if down:
            self.down.add(scan)
            self.seen.add(scan)
            if now - self.last.get(scan, -9) < 0.04:          # bırakıp 40 ms içinde yeniden: insan eli değil
                self.double.add(scan)
        else:
            self.down.discard(scan)
            self.last[scan] = now
        self.update()

    def event(self, e):
        if e.type() in (e.Type.KeyPress, e.Type.KeyRelease, e.Type.ShortcutOverride):   # Tab / Esc de denensin
            if e.type() != e.Type.ShortcutOverride:
                self.feed(e.nativeScanCode(), e.type() == e.Type.KeyPress, e.isAutoRepeat())
            e.accept()
            return True
        return super().event(e)

    def mousePressEvent(self, e):
        b = {Qt.MouseButton.LeftButton: "left", Qt.MouseButton.RightButton: "right", Qt.MouseButton.MiddleButton: "middle",
             Qt.MouseButton.BackButton: "back", Qt.MouseButton.ForwardButton: "fwd"}.get(e.button())
        if b:
            self.mouse.add(b)
            self.update()

    def wheelEvent(self, e):
        self.mouse.add("up" if e.angleDelta().y() > 0 else "down")
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), qcolor("bg"))
        m = 20
        p.setPen(qcolor("text2"))
        p.drawText(m, 30, t("fx_t_kb_hint"))
        u = (self.width() - 2 * m) / 15
        kh = min(u, (self.height() - 150) / 6.2)
        y = 48

        def cell(x, y, w, text, on, seen):
            p.setPen(qcolor("divider"))
            p.setBrush(qcolor("accent") if on else qcolor("text3") if seen else qcolor("card"))
            p.drawRoundedRect(int(x) + 2, int(y) + 2, int(w) - 4, int(kh) - 4, 5, 5)
            p.setPen(qcolor("bg") if on or seen else qcolor("text"))
            p.drawText(int(x), int(y), int(w), int(kh), Qt.AlignmentFlag.AlignCenter, text)
        for row in KB:
            x = m
            units = sum((k[2] if len(k) > 2 else 1) if k else 1 for k in row)
            uu = (self.width() - 2 * m) / units
            for k in row:
                w = (k[2] if k and len(k) > 2 else 1) * uu
                if k:
                    cell(x, y, w, self.names.get(k[0], ""), k[0] in self.down, k[0] in self.seen)
                x += w
            y += kh
        y += 10
        for i, (k, s) in enumerate(MOUSE):
            cell(m + i * 44, y, 44, s, False, k in self.mouse)
        p.setPen(qcolor("text"))
        txt = t("fx_t_kb_n", n=len(self.seen))
        if self.double:
            txt += " · " + t("fx_t_double", keys=", ".join(self.names.get(s) or str(s) for s in sorted(self.double)))
        p.drawText(m + 7 * 44 + 14, int(y + kh / 2 + 5), txt)
        p.end()


def cpu_temp():
    """İşlemci sıcaklığı: üretici EC'si, yoksa açık sensör servisinin son değeri; yoksa None."""
    from .. import sensor_service, vendors
    v = vendors.detect_any()
    if v is not None:
        s = next((s for s in v.sensors().get("sensors", []) if s["type"] == "Temperature" and s["name"] == "CPU"), None)
        if s:
            return s["value"]
    msg = sensor_service.service().last
    ids = {i for i, lab in sensor_service.pick(msg)["temp"] if lab == "CPU"}
    return next((s["value"] for h in (msg or {}).get("hardware", []) for s in h.get("sensors", []) if s["id"] in ids), None)


class TestTab(Worker):
    key = "fxtest"

    def __init__(self, page):
        super().__init__(page)
        self.cancel = threading.Event()
        self.busy = None
        self.out = {}
        self.btn = {}
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(0, 0, 6, 12)
        v.setSpacing(8)
        for key, icon, fn in (("screen", "desktop", self.screen), ("kb", "keyboard", self.keyboard), ("disk", "storage", self.disk),
                              ("cpu", "bolt", self.cpu), ("ram", "apps", self.ram), ("av", "headset", lambda: go(self, "desk")),
                              ("net", "wifi", lambda: go(self, "network", "netstatus"))):
            c = StatusTab._card()
            h = QHBoxLayout()
            h.setSpacing(10)
            ic = QLabel()
            ic.setPixmap(icons.pixmap(icon, color("text2"), 20))
            h.addWidget(ic)
            col = QVBoxLayout()
            col.setSpacing(2)
            col.addWidget(StatusTab._label(t("fx_t_" + key), "GroupTitle"))
            col.addWidget(StatusTab._label(t(f"fx_t_{key}_d"), "Secondary"))
            o = StatusTab._label("", None)
            o.hide()
            col.addWidget(o)
            h.addLayout(col, 1)
            b = _pill(t("fx_go") if key in ("av", "net", "ram") else t("fx_start"), fn)
            h.addWidget(b)
            c.layout().addLayout(h)
            v.addWidget(c)
            self.out[key], self.btn[key] = o, b
        v.addStretch(1)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setWidget(inner)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(sc)
        self._b.speed.connect(self._finished)
        self.destroyed.connect(self.cancel.set)

    def ensure_loaded(self):
        pass

    def set_status(self, text):
        if self.busy:
            self.out[self.busy].setText(text)
            self.out[self.busy].show()

    def screen(self):
        s = ScreenTest()
        s.setScreen(self.window().screen())
        s.setGeometry(self.window().screen().geometry())
        self._screen = s
        s.showFullScreen()

    def keyboard(self):
        KeyboardTest(self).exec()

    def ram(self):
        actions.report(self, *actions.shell_execute(os.path.join(SYS32, "MdSched.exe")))

    def _start(self, key, fn):
        if self.busy:
            if self.busy == key:
                self.cancel.set()
            return
        if not actions.confirm(self, t("fx_t_" + key), t(f"fx_t_{key}_q"), t("fx_start"), destructive=False):
            return
        self.cancel.clear()
        self.busy = key
        self.btn[key].setText(t("fx_stop"))
        self.background(fn, self._b.speed)

    def disk(self):
        from ..collect import hwtest
        self._start("disk", lambda: hwtest.disk_speed(cancelled=self.cancel.is_set, progress=self._b.progress.emit))

    def cpu(self):
        from ..collect import hwtest
        self._start("cpu", lambda: hwtest.cpu_stress(30, self.cancel.is_set, self._b.progress.emit, cpu_temp))

    def on_hidden(self):
        self.cancel.set()

    def _reset(self):
        key, self.busy = self.busy, None
        if key:
            self.btn[key].setText(t("fx_start"))
        return key

    def _failed(self, msg):
        key = self._reset()
        if key:
            self.out[key].setText(t("load_failed", msg=msg))
            self.out[key].show()

    def _finished(self, r):
        from ..collect import hwtest
        key = self._reset()
        if not key:
            return

        def num(x, d=0):
            s = f"{x:.{d}f}"
            return s.replace(".", ",") if is_tr() else s
        if r is None:
            txt = ""
        elif key == "disk":
            txt = t("fx_t_disk_r", drive=r["drive"], read=num(r["read"]), write=num(r["write"]), iops=num(r["iops4k"]),
                    lat=num(r["lat4k_ms"], 2)) + "\n" + hwtest.disk_verdict(r)
        else:
            txt = t("fx_t_cpu_r", sec=num(r["seconds"]), drop=num(r["drop"]),
                    temp=f" · {r['max_temp']:.0f} °C" if r["max_temp"] is not None else "") + "\n" + hwtest.cpu_verdict(r)
        self.out[key].setText(txt)
        self.out[key].setVisible(bool(txt))


class FixPage(ProgramsPage):
    key = "fix"
    icon = "build"
    TABS = [SolveTab, ChangesTab, BackupTab, AccessTab, ConnsTab, LockTab, CodeTab, TestTab]
    PREF_TAB = "fix_tab"

    def on_hidden(self):
        x = self.tabs.get("fxtest")
        if x is not None:
            x.on_hidden()

    def scan_folder(self, path):
        pass
