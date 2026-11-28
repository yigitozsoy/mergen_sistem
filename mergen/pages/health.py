"""Sağlık sekmesi: çökme geçmişi (olay günlüğü), döküm dosyaları ve pil / disk / SMART / kararlılık eğilimleri.

Salt okunur; hiçbir döküm ya da olay silinmez. Veri `collect/health.py`'den arka planda gelir (Programlar
sekmesinin alt sekme altyapısı: `programs.SubTab`)."""
import os
import subprocess

from PyQt6.QtWidgets import QDialog, QLabel, QMessageBox, QPushButton, QVBoxLayout

from .. import actions
from ..config import prefs
from ..i18n import is_tr, t
from ..widgets.table import Col
from .programs import ProgramsPage, SubTab, fsize

SYSROOT = os.environ.get("SystemRoot", r"C:\Windows")


def ftime(iso):
    if not iso:
        return ""
    d, _, tm = iso.partition("T")
    y, m, dd = d.split("-")
    return (f"{dd}.{m}.{y}" if is_tr() else d) + " " + tm[:5]


def kind_label(k):
    return t("hk_" + k)


def vu(v, unit):
    """değer + birim ("86,4 %", "2,1/10")."""
    s = num(v)
    if not unit or s == "—":
        return s
    return s + unit if unit.startswith("/") else f"{s} {unit}"


def num(v, digits=1):
    if v is None:
        return "—"
    if isinstance(v, str):
        return t("val_" + {"healthy": "healthy", "warning": "warning", "unhealthy": "unhealthy"}.get(v, "unknown"))
    s = f"{v:.{digits}f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v)
    return s.replace(".", ",") if is_tr() else s


# ================================================================================================ olaylar
class EventsTab(SubTab):
    key = "events"
    name = "health_events"
    default_sort = ["time", 1]

    def build_bar(self, bar):
        self.cb_apps = self.check("health_show_apps", "health_show_apps", True)
        self.cb_serious = self.check("health_only_serious", "health_only_serious", False)
        bar.addWidget(self.cb_serious)
        bar.addWidget(self.cb_apps)
        self.stab = None

    def columns(self):
        return [
            Col("time", "col_time", lambda r: ftime(r["time"]), sort=lambda r: r["time"], width=125),
            Col("kind", "col_kind", lambda r: kind_label(r["kind"]), badge=lambda r: r["kind"] in
                ("bsod", "shutdown", "whea_fatal"), width=205),
            Col("title", "col_detail", self._title, width=420, stretch=True),
            Col("source", "col_source", lambda r: f'{r["source"]} · {r["event_id"]}', width=230),
        ]

    @staticmethod
    def _title(r):
        tl = r["title"]
        if r["kind"] == "shutdown" and tl in ("power_button", "kernel_power", "unexpected"):
            return t("hs_" + tl)
        if r["kind"] in ("app_crash",) and r.get("code"):
            return f'{tl} · 0x{r["code"]:08X}'
        return tl

    def muted(self, r):
        return r["kind"] in ("whea", "app_hang")

    def collect(self):
        from ..collect import health
        rows = health.events(apps=True)
        self.stab = health.stability()
        return rows

    def extra_filter(self, r):
        from ..collect.health import SERIOUS
        if r["log"] == "Application" and not self.cb_apps.isChecked():
            return False
        return not self.cb_serious.isChecked() or r["kind"] in SERIOUS

    def _on_done(self, rows):
        super()._on_done(rows)
        from ..collect.health import summary
        s = summary(rows, 30)
        n = s.get("bsod", 0) + s.get("shutdown", 0) + s.get("whea_fatal", 0)
        self.page.set_badge("events", n)

    def update_status(self):
        from ..collect.health import summary
        s = summary(self.table.rows(), 30)
        parts = [f"{kind_label(k)} {s[k]}" for k in ("bsod", "shutdown", "whea_fatal", "whea", "gpu", "disk",
                                                       "service", "app_crash") if s.get(k)]
        text = t("health_30d", items=", ".join(parts)) if parts else t("health_30d_none")
        if self.stab:
            text += " · " + t("health_stability", v=num(self.stab["now"]), lo=num(self.stab["min30"]))
        self.status.setText(text)

    def activate(self, r):
        box = QMessageBox(QMessageBox.Icon.Information, kind_label(r["kind"]),
                          f'{ftime(r["time"])}\n{self._title(r)}\n\n{r["source"]} · {r["event_id"]}', parent=self)
        if r.get("message"):
            box.setDetailedText(r["message"])
        hint = t("hh_" + r["kind"])
        if hint != "hh_" + r["kind"]:
            box.setInformativeText(hint)
        box.exec()

    def menu(self, m, r):
        self.add(m, "health_details", lambda: self.activate(r))
        self.add(m, "health_eventvwr", lambda: subprocess.Popen(
            [os.path.join(SYSROOT, "System32", "eventvwr.exe"), "/c:" + r["log"]]))
        if r.get("app_path"):
            self.add(m, "open_folder", lambda: actions.open_folder(r["app_path"]))
        m.addSeparator()
        q = self._title(r) if r["kind"] != "bsod" else (self._title(r) or "bugcheck")
        self.add(m, "search_online", lambda: actions.search_online(q))
        self.copy_menu(m, [("col_detail", self._title(r)), ("health_message", r.get("message"))])


# ================================================================================================ dökümler
class DumpsTab(SubTab):
    key = "dumps"
    name = "health_dumps"
    default_sort = ["time", 1]

    def columns(self):
        from ..collect.health import bugcheck_text
        return [
            Col("time", "col_time", lambda r: ftime(r["time"]), sort=lambda r: r["time"], width=125),
            Col("kind", "col_kind", lambda r: t("hd_" + r["kind"]), width=150),
            Col("name", "col_name", lambda r: r["name"], width=260, stretch=True),
            Col("code", "col_bugcheck", lambda r: bugcheck_text(r.get("code")), width=280),
            Col("size", "col_size", lambda r: fsize(r["size"]), sort=lambda r: r["size"], right=True, width=90),
            Col("path", "col_path", lambda r: r["path"], visible=False, width=320),
        ]

    def collect(self):
        from ..collect import health
        rows, self.denied = health.dumps()
        return rows

    def update_status(self):
        n = len(self.table.rows())
        text = t("n_items", n=n) if n else t("health_no_dumps")
        if getattr(self, "denied", None):
            text += " · " + t("health_dumps_denied", n=len(self.denied))
        self.status.setText(text)

    def activate(self, r):
        actions.open_folder(r["path"])

    def menu(self, m, r):
        from ..collect.health import bugcheck_text
        self.add(m, "open_folder", lambda: actions.open_folder(r["path"]))
        if r.get("code"):
            self.add(m, "search_online", lambda: actions.search_online(bugcheck_text(r["code"])))
        self.copy_menu(m, [("col_path", r["path"]), ("col_bugcheck", bugcheck_text(r.get("code")))])


# ================================================================================================ eğilimler
class HistoryDialog(QDialog):
    """Bir ölçümün günlük geçmişi: sayısal ise grafik, değilse liste."""

    def __init__(self, parent, r):
        super().__init__(parent)
        from .performance import Graph
        self.setWindowTitle(r["name"])
        self.resize(560, 320)
        v = QVBoxLayout(self)
        pts = r["series"]
        nums = [p[1] for p in pts if isinstance(p[1], (int, float))]
        if len(nums) >= 2:
            g = Graph(label=f'{t("hm_" + r["metric"])} · {pts[0][0]} → {pts[-1][0]}')
            hi = max(nums)
            ymax = 100.0 if r["unit"] == "%" else hi * 1.1 or 1.0
            g.set_data([(nums, True, False)], len(nums), ymax, vu(hi, r["unit"]))
            v.addWidget(g, 1)
        lines = [f"{d}  {vu(val, r['unit'])}" for d, val in pts[-60:]]
        lab = QLabel("\n".join(reversed(lines)))
        lab.setObjectName("Secondary")
        lab.setWordWrap(True)
        v.addWidget(lab, 0 if len(nums) >= 2 else 1)
        b = QPushButton(t("close"))
        b.setObjectName("Pill")
        b.clicked.connect(self.accept)
        v.addWidget(b)


class TrendTab(SubTab):
    key = "trend"
    name = "health_trend"

    def build_bar(self, bar):
        b = QPushButton(t("health_measure"))
        b.setObjectName("Pill")
        b.setToolTip(t("health_measure_tip"))
        b.clicked.connect(self.measure)
        bar.addWidget(b)

    def columns(self):
        return [
            Col("name", "col_name", lambda r: (t("hk_battery") + " · " + r["name"]) if r["kind"] == "battery" else
                r["name"], width=280, stretch=True),
            Col("kind", "col_kind", lambda r: t("hm_" + r["metric"]), width=170),
            Col("first", "health_first", lambda r: vu(r["first"], r["unit"]) +
                f'  ({r["first_day"]})', width=190),
            Col("last", "health_last", lambda r: vu(r["last"], r["unit"]), width=110),
            Col("d30", "health_d30", lambda r: "" if r["d30"] is None else
                (("+" if r["d30"] > 0 else "") + vu(r["d30"], r["unit"])),
                sort=lambda r: r["d30"] if r["d30"] is not None else 0, right=True, width=100),
            Col("alert", "health_alert", lambda r: t("ha_" + r["alert"]) if r["alert"] else "", badge=True,
                width=230),
        ]

    def collect(self):
        from ..collect import health
        if not health.recorded_today():
            health.record()
        rows = health.trends()
        st = health.stability()
        if st:
            days = st["days"]
            base = days[-30][1] if len(days) >= 30 else days[0][1]
            rows.append({"id": "stability", "kind": "stability", "metric": "stability", "unit": "/10",
                         "name": "Windows", "first_day": days[0][0], "first": round(days[0][1], 1),
                         "last_day": days[-1][0], "last": st["now"], "d30": round(st["now"] - base, 1),
                         "alert": "stability_low" if st["now"] < 5 else "", "series": [(d, round(v, 2))
                                                                                   for d, v in days]})
        return rows

    def _on_done(self, rows):
        super()._on_done(rows)
        self.page.set_badge("trend", sum(1 for r in rows if r["alert"]))

    def update_status(self):
        rows = self.table.rows()
        n = sum(1 for r in rows if r["alert"])
        self.status.setText(t("health_trend_status", n=len(rows)) + (" · " + t("health_alerts", n=n) if n else ""))

    def measure(self):
        from ..collect import health
        health.record()
        self.load()

    def activate(self, r):
        HistoryDialog(self, r).exec()

    def menu(self, m, r):
        self.add(m, "health_history", lambda: self.activate(r))
        if r["kind"] == "battery":
            self.add(m, "battery_report", self.battery_report)

    def battery_report(self):
        """Windows'un kendi pil raporu (powercfg /batteryreport) mergen veri klasörüne, sonra açılır."""
        from ..config import DATA_DIR
        out = os.path.join(DATA_DIR, "battery-report.html")
        try:
            subprocess.run(["powercfg", "/batteryreport", "/output", out], capture_output=True, timeout=30,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired):
            return
        if os.path.exists(out):
            os.startfile(out)


# ================================================================================================ sayfa
class HealthPage(ProgramsPage):
    key = "health"
    icon = "health"
    TABS = [EventsTab, DumpsTab, TrendTab]
    PREF_TAB = "health_tab"

    def scan_folder(self, path):
        pass


def record_daily():
    """Açılıştan bir süre sonra arka planda: bugün ölçülmediyse pil / disk sağlığını geçmişe yaz."""
    from ..collect import health, wmi
    if prefs.get("health_record", True) and not health.recorded_today():
        with wmi.com_thread():
            health.record()
