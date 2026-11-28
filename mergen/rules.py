"""Kural motoru (varsayılan kapalı): koşul → eylemler, koşul bitince eski hâline dön.

Koşullar: fişe takılı / pilde, bir uygulama çalışıyor (exe adı), işlemci sıcaklığı X °C'yi N sn aşıyor (Y °C'nin
altına inince biter). Eylemler: Windows güç planı, güç modu (overlay), üretici güç modu (Clevo), fanı en yükseğe al
(fan güvenlik ağıyla, `vendors/fanguard`), bildirim. Bir kural "profil" gibi elle de uygulanabilir.

Güvenlik: ana anahtar (`rules_on`) varsayılan kapalı; her kural kaydedilirken mergen'in kendiliğinden ne yapacağı
tam listeyle onaylatılır. Geri dönüş yalnızca değer hâlâ kuralın koyduğu değerse yapılır (kullanıcının sonradan
yaptığı değişiklik ezilmez). Yazmalar sırayla tek bir iş parçacığında. Tercihler: `rules` (liste), `rules_on`."""
import queue
import threading
import time
import uuid

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from .config import log_error, prefs

COND_TYPES = ("ac", "battery", "app", "temp")
ACTION_TYPES = ("plan", "overlay", "vendor_power", "fan_max", "notify")
TICK_MS = 3000


def new_rule():
    return {"id": uuid.uuid4().hex[:8], "name": "", "enabled": True, "revert": True,
            "when": {"type": "ac"}, "do": []}


def rules():
    return [r for r in (prefs.get("rules") or []) if isinstance(r, dict) and r.get("id")]


def save_rules(rs):
    prefs.set("rules", rs)


def app_names(value):
    return {x.strip().lower() for x in str(value or "").replace(";", ",").split(",") if x.strip()}


def condition(rule, ctx, state):
    """Saf işlev: kural koşulu şimdi doğru mu. state: kural başına {"hot_since", "active"} (sıcaklık gecikmesi)."""
    w = rule.get("when") or {}
    typ = w.get("type")
    if typ == "ac":
        return ctx.get("ac") is True
    if typ == "battery":
        return ctx.get("ac") is False
    if typ == "app":
        names = app_names(w.get("value"))
        return bool(names & ctx.get("procs", set()))
    if typ == "temp":
        temp = ctx.get("cpu_t")
        if temp is None:
            return bool(state.get("active"))            # veri yoksa durumu değiştirme
        hi = float(w.get("value") or 90)
        lo = float(w.get("below") or (hi - 10))
        if state.get("active"):
            return temp >= lo                           # gecikmeli bırak (histerezis)
        if temp >= hi:
            state.setdefault("hot_since", ctx.get("now", time.time()))
            return ctx.get("now", time.time()) - state["hot_since"] >= float(w.get("secs") or 30)
        state.pop("hot_since", None)
        return False
    return False


def describe(rule, vendor=None):
    """Kuralın düz metin özeti (onay penceresi ve liste için)."""
    from .i18n import t
    w = rule.get("when") or {}
    typ = w.get("type")
    if typ == "app":
        cond = t("rule_when_app", v=w.get("value") or "?")
    elif typ == "temp":
        cond = t("rule_when_temp", v=w.get("value"), s=w.get("secs") or 30, lo=w.get("below") or
                 (float(w.get("value") or 90) - 10))
    else:
        cond = t("rule_when_" + str(typ))
    acts = [action_text(a, vendor) for a in rule.get("do") or []]
    return cond, acts


def action_text(a, vendor=None):
    from .collect import power
    from .i18n import t
    typ = a.get("type")
    if typ == "plan":
        names = dict(power.plans()) if hasattr(power, "plans") else {}
        return t("rule_do_plan", v=names.get(a.get("value"), a.get("value")))
    if typ == "overlay":
        key = dict(power.OVERLAYS).get(a.get("value"), a.get("value"))
        return t("rule_do_overlay", v=t("ov_" + str(key)))
    if typ == "vendor_power":
        try:
            from .vendors.clevo import POWER_MODES
            name = t("pm_" + POWER_MODES.get(int(a.get("value")), "?"))
        except Exception:
            name = str(a.get("value"))
        return t("rule_do_vendor_power", v=name)
    return t("rule_do_" + str(typ))


class RuleEngine(QObject):
    changed = pyqtSignal()                 # etkin kurallar değişti
    _ctx_ready = pyqtSignal(object)

    def __init__(self):
        super().__init__()
        self.timer = QTimer(self)
        self.timer.setInterval(TICK_MS)
        self.timer.timeout.connect(self._tick)
        self._ctx_ready.connect(self._evaluate)
        self.state = {}                    # id -> {"active", "hot_since", "saved": [(eylem, önceki, konulan)]}
        self._busy = False
        self._q = queue.Queue()
        self._worker = threading.Thread(target=self._run, name="mergen-rules", daemon=True)
        self._worker.start()
        self._sens = None
        self._vendor = False
        self.apply()

    # ---- açma / kapama
    def on(self):
        return bool(prefs.get("rules_on", False))

    def apply(self):
        want_temp = self.on() and any(r.get("enabled") and (r.get("when") or {}).get("type") == "temp"
                                      for r in rules())
        from . import sensor_service
        if want_temp and self._sens is None:
            self._sens = sensor_service.service()
            self._sens.want("rules", True)
        elif not want_temp and self._sens is not None:
            self._sens.want("rules", False)
            self._sens = None
        if self.on():
            self.timer.start()
            self._tick()
        else:
            self.timer.stop()
            self.deactivate_all()

    def set_on(self, on):
        prefs.set("rules_on", bool(on))
        self.apply()

    def vendor(self):
        if self._vendor is False:
            from .vendors import detect_any
            try:
                self._vendor = detect_any()
            except Exception:
                self._vendor = None
        return self._vendor

    # ---- değerlendirme
    def _tick(self):
        if self._busy:
            return
        self._busy = True

        def gather():
            ctx = {"now": time.time()}
            try:
                from .collect import ntproc, power
                ctx["ac"] = power.power_status().get("ac")
                ctx["procs"] = {str(p.get("name") or "").lower() for p in ntproc.snapshot()}
            except Exception as e:
                log_error(f"rules ctx: {e!r}")
                ctx.setdefault("procs", set())
            ctx["cpu_t"] = self._cpu_temp()
            self._ctx_ready.emit(ctx)
        threading.Thread(target=gather, daemon=True).start()

    def _cpu_temp(self):
        if self._sens is None or not self._sens.last:
            return None
        from .tray import readings
        return readings(None, self._sens.last).get("cpu_t")

    def _evaluate(self, ctx):
        self._busy = False
        if not self.on():
            return
        live = {r["id"]: r for r in rules() if r.get("enabled")}
        for rid in list(self.state):
            if rid not in live and self.state[rid].get("active"):
                self._deactivate(rid)
        changed = False
        for r in rules():
            if not r.get("enabled"):
                continue
            st = self.state.setdefault(r["id"], {})
            now = condition(r, ctx, st)
            if now and not st.get("active"):
                st["active"] = True
                self._q.put(("activate", r))
                changed = True
            elif not now and st.get("active"):
                self._deactivate(r["id"], r)
                changed = True
        if changed:
            self.changed.emit()

    def active_ids(self):
        return [rid for rid, st in self.state.items() if st.get("active")]

    def _deactivate(self, rid, rule=None):
        st = self.state.get(rid) or {}
        st["active"] = False
        st.pop("hot_since", None)
        rule = rule or next((r for r in rules() if r["id"] == rid), {"id": rid, "revert": True})
        self._q.put(("deactivate", rule))

    def deactivate_all(self):
        for rid in self.active_ids():
            self._deactivate(rid)
        self.changed.emit()

    def run_now(self, rule):
        """Profil gibi elle uygula (geri dönüş kaydı tutulmaz)."""
        self._q.put(("manual", rule))

    # ---- yazma (tek iş parçacığı, sırayla)
    def _run(self):
        while True:
            op, rule = self._q.get()
            try:
                if op in ("activate", "manual"):
                    saved = []
                    for a in rule.get("do") or []:
                        prev = self._do(a)
                        saved.append((a, prev))
                    if op == "activate":
                        self.state.setdefault(rule["id"], {})["saved"] = saved
                elif op == "deactivate" and rule.get("revert", True):
                    for a, prev in reversed(self.state.get(rule["id"], {}).pop("saved", [])):
                        self._undo(a, prev)
            except Exception as e:
                log_error(f"rules {op} {rule.get('id')}: {e!r}")

    def _do(self, a):
        from .collect import power
        typ, val = a.get("type"), a.get("value")
        if typ == "plan" and val:
            prev = power.active_plan()
            power.set_plan(val)
            return prev
        if typ == "overlay" and val:
            prev = power.overlay()
            power.set_overlay(val)
            return prev
        if typ == "vendor_power" and self.vendor() is not None:
            prev = (self.vendor().read() or {}).get("power_mode")
            self.vendor().set_power_mode(int(val))
            return prev
        if typ == "fan_max" and self.vendor() is not None:
            from .vendors.fanguard import guard
            g = guard()
            prev = (g.mode, g.offset)
            QTimer.singleShot(0, lambda: g.apply(1))     # fan koruması arayüz iş parçacığında çalışır
            return prev
        if typ == "notify":
            QTimer.singleShot(0, lambda: notify(a.get("text") or ""))
        return None

    def _undo(self, a, prev):
        from .collect import power
        typ, val = a.get("type"), a.get("value")
        if prev is None:
            return
        if typ == "plan" and power.active_plan() == val:
            power.set_plan(prev)
        elif typ == "overlay" and power.overlay() == val:
            power.set_overlay(prev)
        elif typ == "vendor_power" and self.vendor() is not None:
            if (self.vendor().read() or {}).get("power_mode") == int(val):
                self.vendor().set_power_mode(int(prev))
        elif typ == "fan_max" and self.vendor() is not None:
            from .vendors.fanguard import guard
            g = guard()
            if g.mode == 1:
                QTimer.singleShot(0, lambda: g.apply(*prev) if prev != (0, 0) else g.restore())


def notify(text):
    from PyQt6.QtGui import QIcon
    from PyQt6.QtWidgets import QSystemTrayIcon
    from .config import asset
    from .tray import notify_icon
    icon = notify_icon()
    if icon is None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        global _note_icon
        if _note_icon is None:
            _note_icon = QSystemTrayIcon(QIcon(asset("logo.ico")))
        icon = _note_icon
        icon.show()
    icon.showMessage("mergen", text or "mergen", QSystemTrayIcon.MessageIcon.Information, 8000)


_note_icon = None
_engine = None


def engine(create=True):
    global _engine
    if _engine is None and create:
        _engine = RuleEngine()
    return _engine


def start_if_enabled():
    if prefs.get("rules_on", False) and rules():
        engine()
