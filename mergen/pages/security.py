"""Güvenlik sayfası (Sorun çözme grubunda): Karne, Koruma (Defender / şüpheli süreçler), Ağ güvenliği, Hesaplar ve erişim.

Karne Windows'un koruma ayarlarını okur (collect/harden.py). "Düzelt" önce tam değişiklik listesini gösterir; eski değerler
kaydedilir ve "Geri al" ile döner. Bellek bütünlüğü / LSA koruması / bulut koruması gibi Windows'un kendi denetimini yapması
gerekenlerde "Aç" Windows Güvenliği'nin ilgili sayfasını açar. Diğer üç sekme önceki sayfalarından buraya taşındı."""
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMessageBox, QScrollArea, QVBoxLayout, QWidget

from .. import actions, icons
from ..i18n import t
from ..theme import color
from .doctor import SecurityTab, _pill
from .fix import AccessTab
from .network import NetSecTab, StatusTab, Worker
from .programs import ProgramsPage

GROUP_ICON = {"core": "memory", "defender": "shield", "windows": "computer", "network": "network"}


class HardenTab(Worker):
    """Güvenlik karnesi: ayar ayar açık mı, neden önemli, düzelt / aç / geri al."""
    key = "harden"

    def __init__(self, page):
        super().__init__(page)
        self.res = None
        self.filter = ""
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        v.addWidget(StatusTab._label(t("hd_intro"), "Secondary"))
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.score = QLabel("")
        self.score.setObjectName("CardTitle")
        bar.addWidget(self.score)
        self.status = QLabel("")
        self.status.setObjectName("Secondary")
        bar.addWidget(self.status, 1)
        self.b_run = _pill(t("hd_rescan"), self.load)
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
        self._b.speed.connect(self._fixed)

    def collect(self):
        from ..collect import harden
        return harden.run_all(self._b.progress.emit)

    def ensure_loaded(self):
        if self.res is None:
            from ..collect import harden
            c = harden.cached()
            if c:
                self.show_result(c, stale=True)
        super().ensure_loaded()

    def load(self):
        self.b_run.setEnabled(False)
        super().load()

    def _failed(self, msg):
        self.b_run.setEnabled(True)
        super()._failed(msg)

    def show_result(self, res, stale=False):
        from ..collect import harden
        self.b_run.setEnabled(not self.loading)
        self.res = res
        items = res["items"]
        bad = [i for i in items if i["sev"] in ("crit", "warn")]
        self.score.setText(t("hd_score", score=res["score"], grade=harden.grade(res["score"])))
        off = sum(i["sev"] != "ok" for i in items)
        self.set_status((t("loading") + " · " if stale else res.get("time", "")[11:16] + " · ") +
                        (t("hd_summary", n=off) if off else t("hd_all_ok")))
        self.page.set_badge(self.key, len(bad))
        self.rebuild()

    def set_filter(self, text):
        self.filter = (text or "").casefold()
        if self.res is not None:
            self.rebuild()

    def rebuild(self):
        from ..collect import harden
        while self.box.count():
            w = self.box.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        order = {"crit": 0, "warn": 1, "info": 2, "ok": 3}
        for g in harden.GROUPS:
            items = [i for i in self.res["items"] if i["group"] == g
                     and self.filter in (i["title"] + i["why"] + i["state"]).casefold()]
            if items:
                self.box.addWidget(self._group(g, sorted(items, key=lambda i: order[i["sev"]])))

    def _group(self, g, items):
        from ..collect import harden
        c = StatusTab._card()
        lay = c.layout()
        h = QHBoxLayout()
        h.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(icons.pixmap(GROUP_ICON.get(g, "shield"), color("text2"), 18))
        h.addWidget(ic)
        h.addWidget(StatusTab._label(harden.group_title(g), "GroupTitle"), 1)
        h.addWidget(StatusTab._label(t("hd_count", good=sum(i["sev"] == "ok" for i in items), total=len(items)), "Secondary"))
        lay.addLayout(h)
        for i in items:
            lay.addSpacing(6)
            r = QHBoxLayout()
            r.setSpacing(8)
            mark = {"crit": "✕ ", "warn": "! ", "info": "· ", "ok": "✓ "}[i["sev"]]
            r.addWidget(StatusTab._label(mark + i["title"], None), 1)
            st = QLabel(i["state"])
            st.setObjectName("Badge" if i["sev"] in ("crit", "warn") else "Secondary")
            r.addWidget(st)
            a = i.get("action") or {}
            if a.get("kind") == "fix":
                r.addWidget(_pill(t("hd_fix"), lambda x=i: self.fix(x)))
            elif a.get("kind") == "uri":
                r.addWidget(_pill(t("hd_open"), lambda u=a["uri"]: actions.open_url(u)))
            if i["id"] in harden.FIXES and harden.can_undo(i["id"]):
                r.addWidget(_pill(t("hd_undo"), lambda x=i: self.undo(x)))
            lay.addLayout(r)
            if i["sev"] != "ok":
                for txt in (i["why"], i["fix"]):
                    if txt:
                        lay.addWidget(StatusTab._label(txt, "Secondary"))
        return c

    # ---- düzelt / geri al
    @staticmethod
    def _details(steps):
        lines = [s.text if s.kind == "script" else s.describe() for s in steps]
        return "\n".join(lines) or "—", any(s.admin for s in steps)

    def fix(self, i):
        from ..collect import harden
        d = (self.res or {}).get("data") or {}
        try:
            steps = harden.plan_fix(i["id"], d)
        except Exception as e:
            QMessageBox.warning(self, "mergen", str(e))
            return
        if not steps:
            self.load()
            return
        details, admin = self._details(steps)
        text = t("hd_fix_q", title=i["title"]) + ("\n\n" + t("hd_admin") if admin else "") + \
            ("\n" + t("hd_reboot") if harden.FIXES[i["id"]].get("reboot") else "")
        if not actions.confirm(self, t("hd_fix"), text, t("hd_fix"), destructive=False, details=details):
            return
        self.set_status(t("hd_working"))
        self.background(lambda: harden.apply_fix(i["id"], d), self._b.speed)

    def undo(self, i):
        from ..collect import harden
        steps = harden.plan_undo(i["id"])
        details, admin = self._details(steps)
        text = t("hd_undo_q", title=i["title"]) + ("\n\n" + t("hd_admin") if admin else "")
        if not actions.confirm(self, t("hd_undo"), text, t("hd_undo"), destructive=False, details=details):
            return
        self.set_status(t("hd_working"))
        self.background(lambda: harden.undo_fix(i["id"]), self._b.speed)

    def _fixed(self, res):
        if not res.get("ok"):
            errs = [r.get("error") for r in res.get("results", []) if not r.get("ok")]
            code = res.get("code") if res.get("code") not in (None, 0) else (errs[0] if errs else "?")
            actions.report(self, False, code)
        elif res.get("reboot"):
            QMessageBox.information(self, "mergen", t("hd_reboot"))
        QTimer.singleShot(500, self.load)   # Defender / kayıt değişikliği okunabilir olsun


class SecurityPage(ProgramsPage):
    key = "security"
    icon = "shield"
    TABS = [HardenTab, SecurityTab, NetSecTab, AccessTab]
    PREF_TAB = "security_tab"
