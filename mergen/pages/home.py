"""Genel bakış (ana sayfa): son check-up puanı ve en önemli bulgular, sistem özeti, hızlı işlemler, Basit / Uzman.

Kendisi hiçbir şey ölçmez: check-up önbelleğini (cache/checkup.json) ve Sistem önbelleğini (cache/system.json) okur,
çalışma süresi / boş alan o an ölçülür. Check-up'ı yeniden yapmak Teşhis sekmesine gider."""
import os
import time

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton, QScrollArea,
                             QVBoxLayout, QWidget)

from .. import nav
from ..config import CACHE_DIR, log_error, read_json
from ..i18n import t
from ..theme import theme
from ..widgets import Chip, IconLabel
from .base import Page

SEV = {"crit": "dr_sev_crit", "warn": "dr_sev_warn", "info": "dr_sev_info"}
# (anahtar, simge, sayfa, sekme)
QUICK = [("checkup", "shield", "doctor", "checkup"), ("solve", "build", "fix", "fxsolve"),
         ("internet", "wifi", "network", "netstatus"), ("cleanup", "delete", "cleanup", None),
         ("updates", "download", "programs", "updates"), ("startup", "bolt", "programs", "startup"),
         ("hogs", "show_chart", "doctor", "hogs"), ("report", "copy", "system", None)]


def _card(title, icon):
    f = QFrame()
    f.setObjectName("Card")
    f.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    v = QVBoxLayout(f)
    v.setContentsMargins(18, 12, 14, 16)
    v.setSpacing(8)
    head = QHBoxLayout()
    head.setSpacing(4)
    head.addWidget(IconLabel(icon, 20, "text"))
    head.addSpacing(4)
    lab = QLabel(title)
    lab.setObjectName("CardTitle")
    head.addWidget(lab)
    head.addStretch(1)
    v.addLayout(head)
    return f, v, head


def _pill(text, fn, primary=False):
    b = QPushButton(text)
    b.setObjectName("Primary" if primary else "Pill")
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.clicked.connect(lambda _c=False: fn())
    return b


def run_safe_fix_dialog(parent, on_done=None):
    """Önizlemeli + yedekli Güvenli Onarım iletişim kutusu (Genel Sağlık ve Doktor sekmeleri paylaşır)."""
    from ..collect import sysfix
    plan = sysfix.plan_safe()
    if not plan:
        QMessageBox.information(parent, t("home_fix_safe"), t("fix_safe_none"))
        return
    lines = [f"• {p['title']}\n  {p['detail']}" for p in plan]
    msg = t("fix_safe_confirm") + "\n\n" + "\n".join(lines)
    if QMessageBox.question(parent, t("home_fix_safe"), msg) != QMessageBox.StandardButton.Yes:
        return
    res = sysfix.apply_safe(ids=[p["id"] for p in plan])
    summary = []
    for r in res.get("results", []):
        if r["id"] == "cleanup_safe":
            mb = r.get("freed", 0) / (1024 * 1024)
            summary.append(t("fix_safe_freed", mb=f"{mb:.0f}"))
        elif r.get("ok"):
            summary.append(f"{r['id']}: {len(r.get('removed', []))}")
        else:
            summary.append(f"{r['id']}: {r.get('error')}")
    QMessageBox.information(parent, t("home_fix_safe"), "\n".join(summary) or t("done"))
    if on_done:
        on_done()


class HomePage(Page):
    key = "home"
    icon = "home"

    def build(self):
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.mode_hint = QLabel()
        self.mode_hint.setObjectName("Secondary")
        bar.addWidget(self.mode_hint, 1)
        self.mode_chips = {}
        for m in ("simple", "it", "expert"):
            c = Chip(t("ui_mode_" + m))
            c.clicked.connect(lambda _c=False, k=m: self._set_mode(k))
            bar.addWidget(c)
            self.mode_chips[m] = c
        self.root.addLayout(bar)
        self.root.addSpacing(8)

        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 0, 6, 12)
        lay.setSpacing(14)

        # genel sağlık (check-up)
        f, v, head = _card(t("home_checkup"), "shield")
        head.addWidget(_pill(t("home_fix_safe"), self._run_fix_safe))
        head.addWidget(_pill(t("home_all_findings"), lambda: self._open("doctor", "checkup")))
        head.addWidget(_pill(t("home_run_checkup"), self._run_checkup, primary=True))
        row = QHBoxLayout()
        row.setSpacing(16)
        self.score = QLabel("—")
        self.score.setObjectName("HomeScore")
        row.addWidget(self.score, 0, Qt.AlignmentFlag.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(6)
        self.score_sub = QLabel()
        self.score_sub.setObjectName("Secondary")
        self.score_sub.setWordWrap(True)
        col.addWidget(self.score_sub)
        self.score_trend = QLabel()
        self.score_trend.setObjectName("Secondary")
        self.score_trend.setVisible(False)
        col.addWidget(self.score_trend)
        self.findings = QVBoxLayout()
        self.findings.setSpacing(4)
        col.addLayout(self.findings)
        row.addLayout(col, 1)
        v.addLayout(row)
        lay.addWidget(f)

        # sistem özeti (Sistem sekmesinin kartı)
        from .system import SummaryCard
        self.summary = SummaryCard(self)
        self.summary_empty = _pill(t("home_read_system"), lambda: self._open("system"))
        lay.addWidget(self.summary)
        lay.addWidget(self.summary_empty, 0, Qt.AlignmentFlag.AlignLeft)

        # hızlı işlemler
        f, v, _h = _card(t("home_quick"), "bolt")
        g = QGridLayout()
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(10)
        self.quick = {}
        for i, (k, icon, page, tab) in enumerate(QUICK):
            b = QPushButton(t("home_q_" + k))
            b.setObjectName("QuickBtn")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setIconSize(QSize(20, 20))
            theme.icon(b, icon, "text", 20)
            b.clicked.connect(lambda _c=False, a=(k, page, tab): self._quick(*a))
            g.addWidget(b, i // 4, i % 4)
            self.quick[k] = b
        for c in range(4):
            g.setColumnStretch(c, 1)
        v.addLayout(g)
        lay.addWidget(f)
        lay.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(inner)
        self.root.addWidget(scroll, 1)
        self._sync_mode()
        self.reload()

    # ---- veri
    def on_shown(self):
        self.reload()
        self._sync_mode()

    def reload(self):
        self._load_checkup()
        self._load_summary()

    def _load_checkup(self):
        d = read_json(os.path.join(CACHE_DIR, "checkup.json")) or {}
        while self.findings.count():
            w = self.findings.takeAt(0).widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        fs = [f for f in d.get("findings", []) if f.get("sev") in ("crit", "warn")]
        if not d:
            self.score.setText("—")
            self.score_sub.setText(t("home_no_checkup"))
            return
        n = {s: sum(1 for f in d["findings"] if f.get("sev") == s) for s in ("crit", "warn")}
        self.score.setText(str(d.get("score", "—")))
        when = time.strftime("%d.%m.%Y %H:%M", time.localtime(d.get("time") or 0))
        self.score_sub.setText(t("home_checkup_sub", c=n["crit"], w=n["warn"], when=when))
        hist = read_json(os.path.join(CACHE_DIR, "checkup_history.json")) or []
        scores = [str(x.get("score")) for x in hist[-7:] if isinstance(x, dict) and x.get("score") is not None]
        if len(scores) >= 2:
            self.score_trend.setText(t("home_score_trend", seq=" → ".join(scores)))
            self.score_trend.setVisible(True)
        else:
            self.score_trend.setVisible(False)
        for f in fs[:5]:
            self.findings.addWidget(self._finding_row(f))
        if not fs:
            ok = QLabel(t("home_all_ok"))
            ok.setObjectName("RowValue")
            self.findings.addWidget(ok)

    def _finding_row(self, f):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(10)
        b = QLabel(t(SEV.get(f["sev"], "dr_sev_info")))
        b.setObjectName("Badge")
        h.addWidget(b, 0, Qt.AlignmentFlag.AlignVCenter)
        lab = QLabel(f.get("title", ""))
        lab.setObjectName("RowValue")
        lab.setToolTip(f.get("detail", ""))
        h.addWidget(lab, 1)
        if str(f.get("cli") or "").startswith("fix-safe"):
            fx = QPushButton(t("dr_fix_now"))
            fx.setObjectName("LinkBtn")
            fx.setCursor(Qt.CursorShape.PointingHandCursor)
            fx.clicked.connect(lambda _c=False: self._run_fix_safe())
            h.addWidget(fx)
        if f.get("page"):
            go = QPushButton(t("dr_go"))
            go.setObjectName("LinkBtn")
            go.setCursor(Qt.CursorShape.PointingHandCursor)
            go.clicked.connect(lambda _c=False: self._open(f["page"], f.get("tab")))
            h.addWidget(go)
        return w

    def _load_summary(self):
        from ..collect import brands, sysummary, system
        data = read_json(os.path.join(CACHE_DIR, "system.json"))
        tiles = []
        if data and data.get("sections"):
            try:
                tiles = sysummary.summary(data, t, sysummary.live_values())
                g = next((s for s in data["sections"] if s.get("id") == "general"), {})
                rows = {r.get("k"): r.get("v") for r in g.get("rows", [])}
                mfr = rows.get("lbl_manufacturer")
                self.summary.set_support(brands.detect(name=rows.get("lbl_model"),
                                                       manufacturer=None if system.generic(mfr) else mfr))
            except Exception as e:
                log_error(f"home summary: {e!r}")
        self.summary.set_tiles(tiles)
        self.summary.setVisible(bool(tiles))
        self.summary_empty.setVisible(not tiles)

    # ---- eylemler
    def _open(self, page, tab=None):
        win = self.window()
        if hasattr(win, "open_page"):
            win.open_page(page, tab)

    def _run_fix_safe(self):
        run_safe_fix_dialog(self, on_done=self.reload)

    def _run_checkup(self):
        self._open("doctor", "checkup")
        win = self.window()
        p = getattr(win, "pages", {}).get("doctor")
        tab = p.tabs.get("checkup") if p is not None else None
        if tab is not None and tab.loaded and not tab.loading:
            tab.load()

    def _quick(self, k, page, tab):
        if k == "checkup":
            self._run_checkup()
        elif k == "report":
            self._open("system")
            p = getattr(self.window(), "pages", {}).get("system")
            if p is not None:
                p.show_export_menu()
        else:
            self._open(page, tab)

    # ---- görünüm
    def _set_mode(self, m):
        win = self.window()
        if hasattr(win, "set_ui_mode"):
            win.set_ui_mode(m)
        self._sync_mode()

    def _sync_mode(self):
        m = nav.mode()
        for k, c in self.mode_chips.items():
            c.setChecked(k == m)
        self.mode_hint.setText(t("ui_mode_hint_" + m))
