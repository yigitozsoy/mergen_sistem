"""Süreç ayrıntıları penceresi: genel bilgi + imza, ağ bağlantıları, yüklü modüller (DLL'ler, imzalarıyla), açık
dosyalar. Hepsi salt okunur ve arka planda toplanır (psutil: GetExtendedTcpTable / modül listesi; yönetici istemez,
korumalı süreçlerde "erişim engellendi" yazar). Uzak adresler için ad çözümlemesi yapılmaz (ağ yok)."""
import datetime
import os
import threading

import psutil
from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtWidgets import (QDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton, QStackedWidget,
                             QVBoxLayout, QWidget)

from ..glass import GlassMenu
from .. import actions
from ..collect.fmt import human_bytes
from ..i18n import is_tr, t
from ..widgets import Chip
from ..widgets.table import Col, DataTable


class Tabs(QWidget):
    """Uygulamanın çip çubuğu + yığın (QTabWidget stil sayfasında yok)."""

    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.bar = QHBoxLayout()
        self.bar.setSpacing(8)
        self.bar.addStretch(1)
        v.addLayout(self.bar)
        self.stack = QStackedWidget()
        v.addWidget(self.stack, 1)
        self.chips = []

    def addTab(self, w, label):
        c = Chip(label)
        i = len(self.chips)
        c.clicked.connect(lambda _c=False: self.setCurrentIndex(i))
        self.bar.insertWidget(i, c)
        self.chips.append(c)
        self.stack.addWidget(w)
        if i == 0:
            self.setCurrentIndex(0)

    def setCurrentIndex(self, i):
        for j, c in enumerate(self.chips):
            c.setChecked(j == i)
        self.stack.setCurrentIndex(i)


def sig_text(res):
    if not res:
        return ""
    s = t("sig_" + res["status"])
    if res.get("signer"):
        s += f" · {res['signer']}"
    if res.get("catalog"):
        s += f" ({t('sig_catalog')})"
    return s


def addr(a):
    if not a:
        return ""
    ip, port = a.ip, a.port
    return f"[{ip}]:{port}" if ":" in ip else f"{ip}:{port}"


def connections(pid):
    """[{id, proto, local, remote, state}] — TCP / UDP, IPv4 / IPv6."""
    out = []
    import socket
    for i, c in enumerate(psutil.Process(pid).net_connections(kind="inet")):
        proto = ("TCP" if c.type == socket.SOCK_STREAM else "UDP") + ("6" if c.family == socket.AF_INET6 else "")
        out.append({"id": i, "proto": proto, "local": addr(c.laddr), "remote": addr(c.raddr),
                    "state": "" if c.status == psutil.CONN_NONE else c.status,
                    "port": c.laddr.port if c.laddr else 0})
    return out


def modules(pid):
    """Eşlenmiş görüntü dosyaları (DLL / EXE / sürücü) — [{id, name, path, rss}]."""
    out = []
    for m in psutil.Process(pid).memory_maps(grouped=True):
        p = m.path
        if not p.lower().endswith((".dll", ".exe", ".sys", ".ocx", ".cpl", ".drv", ".pyd", ".node")):
            continue
        out.append({"id": p, "name": os.path.basename(p), "path": p, "rss": m.rss, "sig": None})
    out.sort(key=lambda r: r["name"].lower())
    return out


def open_files(pid):
    return [{"id": f.path, "name": os.path.basename(f.path), "path": f.path}
            for f in psutil.Process(pid).open_files()]


class _Bridge(QObject):
    done = pyqtSignal(str, object)
    sig = pyqtSignal(str, object)


class ProcDetailDialog(QDialog):
    def __init__(self, parent, r):
        super().__init__(parent)
        self.r = r
        self.pid = r["pid"]
        self.setWindowTitle(f'{r["name"]} · PID {self.pid}')
        self.resize(900, 560)
        self.bridge = _Bridge()
        self.bridge.done.connect(self._done)
        self.bridge.sig.connect(self._sig)
        self._closed = False
        v = QVBoxLayout(self)
        self.tabs = Tabs()
        v.addWidget(self.tabs, 1)
        self._build_general()
        self.tables = {}
        self.status = {}
        for key, cols in (("conns", [
                Col("proto", "col_proto", lambda r: r["proto"], width=70),
                Col("local", "col_local", lambda r: r["local"], width=220),
                Col("remote", "col_remote", lambda r: r["remote"], width=260, stretch=True),
                Col("state", "col_state", lambda r: r["state"], width=130)]),
                ("mods", [
                    Col("name", "col_name", lambda r: r["name"], width=220),
                    Col("sig", "col_signature", lambda r: sig_text(r.get("sig")) if r.get("sig") else "…",
                        width=300, badge=lambda r: bool(r.get("sig")) and r["sig"]["status"] != "signed"),
                    Col("path", "col_path", lambda r: r["path"], width=320, stretch=True),
                    Col("rss", "col_memory", lambda r: human_bytes(r["rss"], is_tr()), sort=lambda r: r["rss"],
                        right=True, width=90)]),
                ("files", [
                    Col("name", "col_name", lambda r: r["name"], width=240),
                    Col("path", "col_path", lambda r: r["path"], width=500, stretch=True)])):
            w = QWidget()
            lv = QVBoxLayout(w)
            bar = QHBoxLayout()
            st = QLabel(t("loading"))
            st.setObjectName("Secondary")
            bar.addWidget(st, 1)
            b = QPushButton(t("refresh"))
            b.setObjectName("Pill")
            b.clicked.connect(lambda _c=False, k=key: self.load(k))
            bar.addWidget(b)
            lv.addLayout(bar)
            tb = DataTable("pd_" + key, cols, muted=None)
            tb.customContextMenuRequested.connect(lambda pos, k=key: self._menu(k, pos))
            lv.addWidget(tb, 1)
            self.tables[key], self.status[key] = tb, st
            self.tabs.addTab(w, t("pd_" + key))
        b = QPushButton(t("close"))
        b.setObjectName("Pill")
        b.clicked.connect(self.accept)
        h = QHBoxLayout()
        h.addStretch(1)
        h.addWidget(b)
        v.addLayout(h)
        for k in ("general", "conns", "mods", "files"):
            self.load(k)

    def _build_general(self):
        w = QWidget()
        g = QGridLayout(w)
        g.setColumnStretch(1, 1)
        self.gen = {}
        for i, key in enumerate(("col_name", "col_pid", "pd_parent", "col_exe", "col_signature", "col_cmd",
                                 "col_user", "col_started")):
            a = QLabel(t(key))
            a.setObjectName("Secondary")
            b = QLabel("…")
            b.setWordWrap(True)
            b.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            g.addWidget(a, i, 0, Qt.AlignmentFlag.AlignTop)
            g.addWidget(b, i, 1)
            self.gen[key] = b
        g.setRowStretch(8, 1)
        self.tabs.addTab(w, t("pd_general"))

    # ---- veri
    def load(self, key):
        if key in self.status:
            self.status[key].setText(t("loading"))

        def run():
            try:
                if key == "general":
                    data = self._general()
                elif key == "conns":
                    data = connections(self.pid)
                elif key == "mods":
                    data = modules(self.pid)
                else:
                    data = open_files(self.pid)
            except psutil.AccessDenied:
                data = "denied"
            except psutil.NoSuchProcess:
                data = "gone"
            except Exception as e:
                data = str(e)
            if not self._closed:
                self.bridge.done.emit(key, data)
            if key == "mods" and isinstance(data, list):
                self._sign_modules(data)
        threading.Thread(target=run, daemon=True, name="mergen-procdetail").start()

    def _general(self):
        from ..collect import signature
        p = psutil.Process(self.pid)
        with p.oneshot():
            d = {"col_name": p.name(), "col_pid": str(self.pid)}
            try:
                pp = p.parent()
                d["pd_parent"] = f"{pp.name()} ({pp.pid})" if pp else ""
            except psutil.Error:
                d["pd_parent"] = ""
            for key, fn in (("col_exe", p.exe), ("col_cmd", lambda: " ".join(p.cmdline())),
                            ("col_user", p.username)):
                try:
                    d[key] = fn()
                except psutil.Error:
                    d[key] = self.r.get({"col_exe": "exe", "col_cmd": "cmd", "col_user": "user"}[key]) or "—"
            try:
                d["col_started"] = datetime.datetime.fromtimestamp(p.create_time()).strftime(
                    "%d.%m.%Y %H:%M:%S" if is_tr() else "%Y-%m-%d %H:%M:%S")
            except psutil.Error:
                d["col_started"] = "—"
        exe = d.get("col_exe")
        d["col_signature"] = sig_text(signature.check(exe)) if exe and exe != "—" else "—"
        return d

    def _sign_modules(self, rows):
        from ..collect import signature
        for r in rows:
            if self._closed:
                return
            res = signature.check(r["path"])
            try:
                self.bridge.sig.emit(r["id"], res)
            except (RuntimeError, AttributeError):         # pencere kapandı / silindi
                return

    def _done(self, key, data):
        if key == "general":
            if isinstance(data, dict):
                for k, lab in self.gen.items():
                    lab.setText(data.get(k) or "—")
            else:
                self.gen["col_name"].setText(t("access_denied") if data == "denied" else t("proc_gone")
                                             if data == "gone" else data)
            return
        tb, st = self.tables[key], self.status[key]
        if isinstance(data, list):
            tb.set_rows(data)
            st.setText(t("n_items", n=len(data)) if data else t("pd_none_" + key))
        else:
            tb.set_rows([])
            st.setText(t("access_denied") if data == "denied" else t("proc_gone") if data == "gone" else data)

    def _sig(self, row_id, res):
        tb = self.tables["mods"]
        tb.model_.update_row(row_id, sig=res)
        rows = tb.rows()
        done = sum(1 for r in rows if r.get("sig"))
        bad = sum(1 for r in rows if r.get("sig") and r["sig"]["status"] != "signed")
        self.status["mods"].setText(t("n_items", n=len(rows)) + " · " +
                                    (t("pd_unsigned", n=bad) if done == len(rows) else t("pd_signing")))

    def _menu(self, key, pos):
        r = self.tables[key].row_at(pos)
        if r is None:
            return
        m = GlassMenu(self)
        if key == "conns":
            m.addAction(t("copy")).triggered.connect(lambda: actions.copy(f'{r["proto"]} {r["local"]} '
                                                                          f'{r["remote"]} {r["state"]}'.strip()))
        else:
            m.addAction(t("open_location")).triggered.connect(lambda: actions.open_folder(r["path"]))
            m.addAction(t("search_online")).triggered.connect(lambda: actions.search_online(r["name"]))
            m.addAction(t("copy")).triggered.connect(lambda: actions.copy(r["path"]))
        m.exec(self.tables[key].viewport().mapToGlobal(pos))

    def done(self, rc):
        self._closed = True
        super().done(rc)
