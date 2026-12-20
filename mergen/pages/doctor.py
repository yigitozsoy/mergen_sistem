"""Teşhis sekmesi (IT aracı): check-up (bulgular + öneriler), güvenlik (şüpheli süreçler, gizli madenci, Defender),
kaynak tüketenler, yükseltme danışmanı (hangi disk / bellek alınır) ve winget ile hızlı kurulum paketleri.

Tarama salt okunurdur. Sistemi değiştiren her işlem (süreç sonlandırma, Defender taraması, program kurulumu) ne
yapacağını söyleyip onay ister. Veri `collect/doctor.py`, `security.py`, `upgrade.py`, `bundles.py`'den arka planda."""
import json
import os
import subprocess
import threading
import time

import psutil
from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QTreeWidget,
                             QTreeWidgetItem, QVBoxLayout, QWidget)

from .. import actions
from ..config import DATA_DIR, log_error, prefs
from ..i18n import is_tr, t
from ..widgets.table import Col
from .programs import ProgramsPage, SubTab, fsize

CACHE = os.path.join(DATA_DIR, "cache", "checkup.json")
HISTORY_CACHE = os.path.join(DATA_DIR, "cache", "checkup_history.json")
SEV_KEY = {"crit": "dr_sev_crit", "warn": "dr_sev_warn", "info": "dr_sev_info", "ok": "dr_sev_ok"}


def pct(v):
    if v is None:
        return ""
    s = f"{v:.0f}" if v >= 10 or v == 0 else f"{v:.1f}"
    s = s.replace(".", ",") if is_tr() else s
    return f"%{s}" if is_tr() else f"{s}%"


def rate(v):
    return (fsize(v) + "/s") if v and v >= 1024 else ""


def _pill(text, slot, tip=None):
    b = QPushButton(text)
    b.setObjectName("Pill")
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.clicked.connect(lambda _c=False: slot())
    if tip:
        b.setToolTip(tip)
    return b


class TextDialog(QDialog):
    """Bir bulgunun / önerinin tam metni + isteğe bağlı "Git" düğmesi."""

    def __init__(self, parent, title, body, go=None, go_text=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(520)
        v = QVBoxLayout(self)
        h = QLabel(title)
        h.setObjectName("CardTitle")
        h.setWordWrap(True)
        v.addWidget(h)
        b = QLabel(body)
        b.setWordWrap(True)
        b.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        v.addWidget(b)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(_pill(t("copy"), lambda: actions.copy(f"{title}\n{body}")))
        if go:
            g = QPushButton(go_text or t("dr_go"))
            g.setObjectName("Primary")
            g.clicked.connect(lambda: (self.accept(), go()))
            row.addWidget(g)
        c = _pill(t("close"), self.reject)
        row.addWidget(c)
        v.addLayout(row)


# ================================================================================================ check-up
class CheckupTab(SubTab):
    key = "checkup"
    name = "doctor_checkup"

    def build_bar(self, bar):
        self.score = QLabel("")
        self.score.setObjectName("CardTitle")
        bar.insertWidget(0, self.score)
        self.cb_ok = self.check("dr_show_ok", "doctor_show_ok", True)
        bar.addWidget(self.cb_ok)
        bar.addWidget(_pill(t("home_fix_safe"), self._run_fix_safe))
        self.result = None

    def columns(self):
        return [
            Col("sev", "col_level", lambda r: t(SEV_KEY[r["sev"]]), sort=lambda r: ("crit", "warn", "info", "ok")
                .index(r["sev"]), width=90, badge=lambda r: r["sev"] != "ok"),
            Col("area", "col_area", lambda r: r["area_name"], width=120),
            Col("title", "col_finding", lambda r: r["title"], width=360, tip=lambda r: r["title"]),
            Col("detail", "col_detail", lambda r: r["detail"], width=420, stretch=True, tip=lambda r: r["detail"]),
        ]

    def muted(self, r):
        return r["sev"] == "ok"

    def extra_filter(self, r):
        return r["sev"] != "ok" or prefs.get("doctor_show_ok", True)

    def ensure_loaded(self):
        if self.loaded or self.loading:
            return
        cached = self._read_cache()
        if cached:
            self._on_done(cached, fresh=False)
        self.load()

    def _read_cache(self):
        try:
            with open(CACHE, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def collect(self):
        from ..collect import doctor
        d = doctor.checkup(full=True, progress=self._bridge.progress.emit)
        d.pop("sample", None)
        try:
            os.makedirs(os.path.dirname(CACHE), exist_ok=True)
            with open(CACHE, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, default=str)
            hist = []
            try:
                with open(HISTORY_CACHE, encoding="utf-8") as hf:
                    hist = json.load(hf) or []
            except (OSError, ValueError):
                hist = []
            entry = {"t": int(d.get("time") or time.time()), "score": d.get("score")}
            if not hist or entry["t"] - int(hist[-1].get("t") or 0) >= 3600 or hist[-1].get("score") != entry["score"]:
                hist.append(entry)
                hist = hist[-14:]
                with open(HISTORY_CACHE, "w", encoding="utf-8") as hf:
                    json.dump(hist, hf, ensure_ascii=False)
        except OSError as e:
            log_error(f"checkup cache: {e!r}")
        return d

    def _on_done(self, d, fresh=True):
        from ..collect import doctor
        self.result = d
        rows = []
        for i, f in enumerate(d.get("findings", [])):
            r = dict(f)
            r["id"] = f"{f['id']}#{i}"
            r["area_name"] = doctor.area_name(f["area"])
            rows.append(r)
        if fresh:
            super()._on_done(rows)
        else:
            self.table.proxy.extra = self.extra_filter
            self.table.set_rows(rows)
            self.update_status()
            self.status.setText(t("dr_cached", when=time.strftime("%H:%M", time.localtime(d.get("time") or 0))))
        n = {s: sum(1 for f in d.get("findings", []) if f["sev"] == s) for s in ("crit", "warn", "info")}
        self.score.setText(t("dr_score", score=d.get("score", 0)))
        self.page.set_badge("checkup", n["crit"] + n["warn"])

    def update_status(self):
        d = self.result or {}
        n = {s: sum(1 for f in d.get("findings", []) if f["sev"] == s) for s in ("crit", "warn", "info")}
        self.status.setText(t("dr_status", crit=n["crit"], warn=n["warn"], info=n["info"]))

    def go(self, r):
        page, tab = r.get("page"), r.get("tab")
        if not page:
            return
        win = self.window()
        if page == self.page.key:
            self.page.show_tab(tab or "checkup")
            return
        if hasattr(win, "show_page"):
            win.show_page(page)
            p = getattr(win, "pages", {}).get(page)
            if tab and p is not None and hasattr(p, "show_tab"):
                p.show_tab(tab)

    def _run_fix_safe(self):
        from .home import run_safe_fix_dialog
        run_safe_fix_dialog(self, on_done=self.load)

    def activate(self, r):
        if str(r.get("cli") or "").startswith("fix-safe"):
            TextDialog(self, r["title"], r["detail"] or r["title"], self._run_fix_safe, t("dr_fix_now")).exec()
            return
        TextDialog(self, r["title"], r["detail"] or r["title"], (lambda: self.go(r)) if r.get("page") else None).exec()

    def menu(self, m, r):
        if str(r.get("cli") or "").startswith("fix-safe"):
            self.add(m, "dr_fix_now", self._run_fix_safe, True)
        self.add(m, "dr_go", lambda: self.go(r), r.get("page"))
        self.copy_menu(m, [("col_finding", f"{r['title']}\n{r['detail']}"), ("dr_cli", r.get("cli") and
                                                                              f"mergen --cli {r['cli']}")])


# ================================================================================================ güvenlik
class SecurityTab(SubTab):
    key = "security"
    name = "doctor_security"

    def build_bar(self, bar):
        self.cb_low = self.check("dr_show_low", "doctor_show_low", False, self.load)
        bar.addWidget(self.cb_low)
        bar.addWidget(_pill(t("dr_quick_scan"), lambda: self.defender("quick"), t("dr_scan_tip")))
        bar.addWidget(_pill(t("dr_full_scan"), lambda: self.defender("full"), t("dr_scan_tip")))
        bar.addWidget(_pill(t("dr_scan_file"), self.scan_file))
        self.sec = None

    def columns(self):
        return [
            Col("level", "col_level", lambda r: t("dr_lvl_" + r["level"]), sort=lambda r: r["score"], width=90,
                badge=lambda r: r["level"] in ("high", "medium")),
            Col("name", "col_name", lambda r: r["name"], width=200),
            Col("pid", "col_pid", lambda r: str(r["pid"]), sort=lambda r: r["pid"], right=True, width=70),
            Col("why", "col_reason", lambda r: "; ".join(r["reasons"]), width=380, stretch=True,
                tip=lambda r: "\n".join(r["reasons"])),
            Col("signer", "col_signer", lambda r: r["signer"] or t("dr_sig_" + (r["sig"] or "none")), width=180),
            Col("cpu", "col_cpu", lambda r: pct(r["cpu"]) if r["cpu"] >= 0.5 else "", sort=lambda r: r["cpu"],
                right=True, width=70),
            Col("gpu", "col_gpu", lambda r: pct(r["gpu"]) if r["gpu"] >= 0.5 else "", sort=lambda r: r["gpu"],
                right=True, width=70),
            Col("exe", "col_exe", lambda r: r["exe"], width=360, tip=lambda r: r["cmdline"]),
            Col("remote", "col_remote", lambda r: ", ".join(r["remote"]), visible=False, width=220),
        ]

    default_sort = ["level", 1]

    def collect(self):
        from ..collect import security
        self._bridge.progress.emit(t("dr_scanning"))
        sec = security.defender()
        rows = security.scan(min_score=1 if prefs.get("doctor_show_low", False) else 2,
                             progress=self._bridge.progress.emit)
        for r in rows:
            r["id"] = r["pid"]
        self.sec = sec
        return rows

    def update_status(self):
        n = len(self.table.rows())
        parts = [t("dr_n_suspicious", n=n) if n else t("dr_none_suspicious")]
        d = (self.sec or {}).get("defender")
        if d:
            parts.append(t("dr_defender_on") if d["realtime"] else t("dr_defender_off"))
            if isinstance(d.get("quick_age"), int) and 0 <= d["quick_age"] < 4000:
                parts.append(t("dr_last_scan", n=d["quick_age"]))
        others = [p["name"] for p in (self.sec or {}).get("products", []) if p["enabled"]
                  and "defender" not in p["name"].lower()]
        if others:
            parts.append(", ".join(others))
        self.status.setText(" · ".join(parts))

    def activate(self, r):
        body = "\n".join(["• " + x for x in r["reasons"]] + ["", r["exe"] or "", r["cmdline"] or "",
                                                              ", ".join(r["remote"])])
        TextDialog(self, f"{r['name']} ({r['pid']})", body.strip()).exec()

    def menu(self, m, r):
        exe = r.get("exe")
        self.add(m, "open_location", lambda: subprocess.Popen(["explorer.exe", "/select,", os.path.normpath(exe)]),
                 exe and os.path.exists(exe))
        self.add(m, "dr_scan_this", lambda: self.defender("file", exe), exe and os.path.exists(exe))
        self.add(m, "search_online", lambda: actions.search_online(r["name"]))
        self.add(m, "pd_details", lambda: self.details(r))
        m.addSeparator()
        self.add(m, "end_task", lambda: kill(self, r["pid"], r["name"]))
        self.copy_menu(m, [("col_exe", exe), ("col_cmd", r.get("cmdline"))])

    def details(self, r):
        from .procdetail import ProcDetailDialog
        ProcDetailDialog(self, {"pid": r["pid"], "name": r["name"], "exe": r["exe"], "cmd": r["cmdline"]}).exec()

    def scan_file(self):
        path, _ = QFileDialog.getOpenFileName(self, t("dr_scan_file"))
        if path:
            self.defender("file", path)

    def defender(self, kind, path=None):
        from ..collect import security
        cmd = security.defender_cmd(kind, path)
        if not cmd:
            QMessageBox.information(self, "mergen", t("dr_no_defender"))
            return
        text = t("dr_scan_confirm_" + kind, path=path or "")
        if not actions.confirm(self, t("dr_defender_scan"), text, t("dr_start"), destructive=False,
                               details=subprocess.list2cmdline(cmd)):
            return
        security.defender_scan(kind, path, console=True)


def kill(parent, pid, name):
    try:
        p = psutil.Process(pid)
    except psutil.Error:
        QMessageBox.information(parent, "mergen", t("proc_gone"))
        return
    if not actions.confirm(parent, t("end_task"), t("end_confirm", name=name, pid=pid), t("end_task")):
        return
    try:
        p.terminate()
    except psutil.NoSuchProcess:
        pass
    except (psutil.Error, OSError) as e:
        QMessageBox.warning(parent, "mergen", t("action_failed", code=type(e).__name__))


# ================================================================================================ kaynak tüketenler
class HogsTab(SubTab):
    key = "hogs"
    name = "doctor_hogs"
    default_sort = ["cpu", 1]

    def build_bar(self, bar):
        self.cb_group = self.check("dr_group", "doctor_group", True, lambda: self._fill())
        self.cb_bg = self.check("dr_only_bg", "doctor_only_bg", False)
        bar.addWidget(self.cb_bg)
        bar.addWidget(self.cb_group)
        self.sample = None

    def columns(self):
        return [
            Col("name", "col_name", lambda r: r["name"] + (f"  ×{r['n']}" if r.get("n", 1) > 1 else ""), width=240,
                stretch=True),
            Col("kind", "col_kind", lambda r: t("dr_app") if r["window"] else t("dr_background"), width=110,
                badge=lambda r: not r["window"] and (r["cpu"] >= 20 or r["gpu"] >= 20)),
            Col("cpu", "col_cpu", lambda r: pct(r["cpu"]), sort=lambda r: r["cpu"], right=True, width=80),
            Col("gpu", "col_gpu", lambda r: pct(r["gpu"]) if r["gpu"] >= 0.5 else "", sort=lambda r: r["gpu"],
                right=True, width=80),
            Col("mem", "col_memory", lambda r: fsize(r["mem"]), sort=lambda r: r["mem"], right=True, width=100),
            Col("io", "col_disk", lambda r: rate(r["io"]), sort=lambda r: r["io"], right=True, width=100),
            Col("pid", "col_pid", lambda r: ", ".join(map(str, r["pids"][:4])) + ("…" if len(r["pids"]) > 4 else ""),
                sort=lambda r: r["pids"][0], width=120, visible=False),
        ]

    def extra_filter(self, r):
        return not prefs.get("doctor_only_bg", False) or not r["window"]

    def collect(self):
        from ..collect import security
        self._bridge.progress.emit(t("dr_measuring"))
        return security.hogs(3.0)

    def _on_done(self, sample):
        self.sample = sample
        self.loading = False
        self.loaded = True
        self.btn_refresh.setEnabled(True)
        self.table.proxy.extra = self.extra_filter
        self._fill()

    def _fill(self):
        from ..collect import doctor, security
        if not self.sample:
            return
        procs = [p for p in self.sample["procs"] if p["name"].casefold() not in doctor.IGNORE_HOGS]
        if prefs.get("doctor_group", True):
            rows = security.group_by_name(procs)
            for r in rows:
                r["id"] = r["name"].casefold()
        else:
            rows = [dict(p, n=1, pids=[p["pid"]], id=p["pid"]) for p in procs]
        self.table.set_rows(rows)
        self.update_status()

    def update_status(self):
        if not self.sample:
            return
        rows = self.table.rows()
        cpu = sum(r["cpu"] for r in rows)
        self.status.setText(t("dr_hogs_status", cpu=pct(min(100, cpu)), secs=f"{self.sample['t']:.0f}"))

    def menu(self, m, r):
        exe = None
        try:
            exe = psutil.Process(r["pids"][0]).exe()
        except psutil.Error:
            pass
        self.add(m, "open_location", lambda: subprocess.Popen(["explorer.exe", "/select,", os.path.normpath(exe)]),
                 bool(exe))
        self.add(m, "search_online", lambda: actions.search_online(r["name"]))
        m.addSeparator()
        if len(r["pids"]) == 1:
            self.add(m, "end_task", lambda: kill(self, r["pids"][0], r["name"]))


# ================================================================================================ yükseltme
class UpgradeTab(SubTab):
    key = "upgrade"
    name = "doctor_upgrade"

    def columns(self):
        return [
            Col("section", "col_part", lambda r: r["section"], width=90, sort=lambda r: r["order"]),
            Col("kind", "col_kind", lambda r: t("dr_current") if r["kind"] == "cur" else t("dr_suggestion"),
                width=84, sort=lambda r: r["order"], badge=lambda r: r["kind"] == "rec"),
            Col("title", "col_finding", lambda r: r["title"], width=330, sort=lambda r: r["order"],
                tip=lambda r: r["title"]),
            Col("spec", "col_buy", lambda r: r["spec"], width=280, sort=lambda r: r["order"], tip=lambda r: r["spec"]),
            Col("detail", "col_detail", lambda r: r["detail"], width=300, stretch=True, sort=lambda r: r["order"],
                tip=lambda r: r["detail"]),
        ]

    default_sort = ["section", 0]

    def muted(self, r):
        return r["kind"] == "cur"

    def collect(self):
        from ..collect import upgrade
        a = upgrade.advise()
        rows = []
        n = 0
        for s in a["sections"]:
            for c in s["current"]:
                rows.append({"id": n, "order": n, "section": s["title"], "kind": "cur", "title": c, "spec": "",
                             "detail": ""})
                n += 1
            for r in s["recs"]:
                rows.append({"id": n, "order": n, "section": s["title"], "kind": "rec", "title": r["title"],
                             "spec": r["spec"], "detail": r["detail"]})
                n += 1
        return rows

    def update_status(self):
        n = sum(1 for r in self.table.rows() if r["kind"] == "rec" and r["spec"])
        self.status.setText(t("dr_upgrade_status", n=n))

    def activate(self, r):
        if r["kind"] == "rec":
            body = (t("col_buy") + ": " + r["spec"] + "\n\n" if r["spec"] else "") + r["detail"]
            TextDialog(self, r["title"], body).exec()

    def menu(self, m, r):
        self.add(m, "dr_search_spec", lambda: actions.search_online(r["spec"]), r.get("spec"))
        self.copy_menu(m, [("col_buy", r.get("spec")), ("col_detail", r.get("detail") or r.get("title"))])


# ================================================================================================ hızlı kurulum
class _Bridge(QObject):
    done = pyqtSignal(object)


class InstallTab(QWidget):
    """winget paketleri: kategori kutusu tümünü seçer; kurulu olanlar işaretli ve seçilemez."""
    key = "install"

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.loaded = self.loading = False
        self.installed = None
        self._b = _Bridge()
        self._b.done.connect(self._on_done)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        bar = QHBoxLayout()
        self.status = QLabel(t("loading"))
        self.status.setObjectName("Secondary")
        bar.addWidget(self.status, 1)
        bar.addWidget(_pill(t("tw_clear"), self.clear))
        bar.addWidget(_pill(t("refresh"), self.load))
        self.btn = QPushButton(t("dr_install_selected"))
        self.btn.setObjectName("Primary")
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.clicked.connect(self.install)
        bar.addWidget(self.btn)
        v.addLayout(bar)
        self.tree = QTreeWidget()
        self.tree.setObjectName("DataView")
        self.tree.setHeaderLabels([t("col_name"), t("col_state"), t("col_desc"), "winget"])
        for i, w in enumerate((260, 110, 360, 260)):
            self.tree.setColumnWidth(i, w)
        self.tree.setUniformRowHeights(True)
        self.tree.itemChanged.connect(lambda *_: self._count())
        v.addWidget(self.tree, 1)
        self._build()

    def _build(self):
        from ..collect import bundles
        self.tree.blockSignals(True)
        self.tree.clear()
        for b in bundles.bundles():
            g = QTreeWidgetItem([b["name"], "", "", ""])
            g.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsAutoTristate)
            g.setCheckState(0, Qt.CheckState.Unchecked)
            f = g.font(0)
            f.setBold(True)
            g.setFont(0, f)
            for a in b["apps"]:
                have = self.installed is not None and a["id"].lower() in self.installed
                it = QTreeWidgetItem([a["name"], t("tw_installed") if have else "", a["desc"], a["id"]])
                it.setData(0, Qt.ItemDataRole.UserRole, a["id"])
                it.setData(1, Qt.ItemDataRole.UserRole, have)
                # Kurulu satır da kutulu (grup kutusunun üç durumu bozulmasın) ama devre dışı; _ids() onu atlar
                flags = Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable
                if not have:
                    flags |= Qt.ItemFlag.ItemIsEnabled
                it.setFlags(flags)
                it.setCheckState(0, Qt.CheckState.Unchecked)
                g.addChild(it)
            self.tree.addTopLevelItem(g)
            g.setExpanded(True)
        self.tree.blockSignals(False)
        self.set_filter(self.page.filter_text)
        self._count()

    def _ids(self):
        out = []
        for i in range(self.tree.topLevelItemCount()):
            g = self.tree.topLevelItem(i)
            for j in range(g.childCount()):
                it = g.child(j)
                if not it.data(1, Qt.ItemDataRole.UserRole) and it.checkState(0) == Qt.CheckState.Checked:
                    out.append(it.data(0, Qt.ItemDataRole.UserRole))
        return list(dict.fromkeys(out))

    def clear(self):
        self.tree.blockSignals(True)
        for i in range(self.tree.topLevelItemCount()):
            self.tree.topLevelItem(i).setCheckState(0, Qt.CheckState.Unchecked)
        self.tree.blockSignals(False)
        self._count()

    def _count(self):
        n = len(self._ids())
        self.btn.setEnabled(n > 0)
        if self.loading:
            return
        if self.installed is None and self.loaded:
            self.status.setText(t("tw_no_winget"))
        else:
            self.status.setText(t("tw_n_selected", n=n) if n else t("dr_install_hint"))

    def ensure_loaded(self):
        if not self.loaded and not self.loading:
            self.load()

    def load(self):
        if self.loading:
            return
        self.loading = True
        self.status.setText(t("tw_winget_loading"))

        def run():
            from ..collect import bundles
            try:
                inst = bundles.installed()
            except Exception as e:
                log_error(f"bundles installed: {e!r}")
                inst = None
            self._b.done.emit(inst)
        threading.Thread(target=run, name="mergen-bundles", daemon=True).start()

    def _on_done(self, inst):
        self.loading = False
        self.loaded = True
        self.installed = inst
        self._build()

    def set_filter(self, text):
        q = (text or "").casefold()
        for i in range(self.tree.topLevelItemCount()):
            g = self.tree.topLevelItem(i)
            any_ = False
            for j in range(g.childCount()):
                it = g.child(j)
                hit = not q or any(q in it.text(c).casefold() for c in range(4))
                it.setHidden(not hit)
                any_ = any_ or hit
            g.setHidden(not any_ and q not in g.text(0).casefold())

    def install(self):
        from ..collect import bundles
        ids = self._ids()
        if not ids:
            return
        names = bundles.all_apps()
        lines = "\n".join(f"winget install --id {i} -e" for i in ids)
        text = t("dr_install_confirm", n=len(ids), names=", ".join(names.get(i, {}).get("name", i) for i in ids))
        if not actions.confirm(self, t("dr_install_selected"), text, t("tw_install"), destructive=False,
                               details=lines):
            return
        bundles.run_install(ids)
        self.clear()


# ================================================================================================ sayfa
class DoctorPage(ProgramsPage):
    key = "doctor"
    icon = "shield"
    TABS = [CheckupTab, HogsTab, UpgradeTab, InstallTab]       # SecurityTab → Güvenlik sayfası
    PREF_TAB = "doctor_tab"

    def scan_folder(self, path):
        pass
