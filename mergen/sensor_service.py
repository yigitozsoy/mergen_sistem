"""Sensör servisi (arayüzsüz): yardımcıdan gelen ölçümlerin en düşük / en yüksek / ortalamasını tutar, isteğe bağlı
sıcaklık uyarısı (Windows bildirimi) ve CSV günlüğü yazar.

Yardımcıya abonelik yalnızca gerektiğinde: Sensörler sekmesi görünürken, Performans sekmesi sensör grafiklerini
gösterirken (`want("perf", True)`; ekran kartları yalnızca `perf_sensors_gpu` açıksa — Optimus'ta harici GPU'yu uyanık
tutmasın), ya da uyarı / CSV kaydı açıkken (ikisi de varsayılan kapalı). Hiçbir veri ağa gönderilmez.

`history`: son 1 saatin ölçümleri [(t, {sensör id: değer})], `meta`: id → (donanım adı, donanım türü, ad, tür) —
Performans sekmesi sıcaklık / fan / güç grafiklerini buradan çizer (sekme kapalıyken de abonelik sürdükçe birikir)."""
import collections
import csv
import re
import datetime
import os
import threading
import time

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from .config import DATA_DIR, log_error, prefs
from .helper_client import client

GROUPS = ["cpu", "gpu", "memory", "motherboard", "storage", "battery", "controller", "network", "psu"]
DEFAULT_GROUPS = ["cpu", "gpu", "memory", "motherboard", "storage", "battery", "controller"]
UNITS = {"Temperature": "°C", "Fan": "RPM", "Voltage": "V", "Power": "W", "Clock": "MHz", "Load": "%",
         "Control": "%", "Level": "%", "Data": "GB", "SmallData": "MB", "Throughput": "B/s", "Energy": "mWh",
         "Current": "A", "Frequency": "Hz", "Noise": "dBA", "Humidity": "%", "Factor": "", "TimeSpan": "s",
         "Conductivity": "µS/cm", "Timing": "ns"}
LOG_DIR = os.path.join(DATA_DIR, "logs")


HISTORY = 3600


def groups():
    g = prefs.get("sensors_groups")
    return [x for x in g if x in GROUPS] if isinstance(g, list) else list(DEFAULT_GROUPS)


def _kind(hw_type):
    t = hw_type or ""
    if t == "Cpu":
        return "cpu"
    if t.startswith("Gpu"):
        return "gpu"
    if t == "EmbeddedController":
        return "ec"
    return t.lower()


_TEMP_PREF = {"cpu": (r"^cpu package$", r"^core \(tctl/tdie\)$", r"^core max$", r"^core average$"),
              "gpu": (r"^gpu core$", r"^gpu hot ?spot$")}
_POWER_PREF = {"cpu": (r"^cpu package$", r"^package$"), "gpu": (r"^gpu package$", r"^gpu power$", r"^gpu core$")}


def _first(sensors, typ, patterns):
    for rx in patterns:
        for s in sensors:
            if s.get("type") == typ and s.get("value") is not None and re.search(rx, s.get("name") or "", re.I):
                return s
    return None


def pick(msg):
    """Bir ölçümden Performans sekmesinin göstereceği sensörler:
    {"temp": [(id, etiket)], "fan": [(id, etiket)], "power": [(id, etiket)], "core_temp": [id, …]}.
    Sıcaklık: işlemci paketi / GPU çekirdeği; yardımcı işlemci sıcaklığı veremiyorsa (yönetici / PawnIO yok)
    üretici EC'sinin CPU / GPU değeri. Güç: yalnızca 0'dan büyükse (PawnIO yokken LHM 0 döndürür)."""
    out = {"temp": [], "fan": [], "power": [], "core_temp": []}
    have = set()
    hws = (msg or {}).get("hardware", [])
    for h in hws:
        k, ss = _kind(h.get("type")), h.get("sensors", [])
        if k in _TEMP_PREF:
            s = _first(ss, "Temperature", _TEMP_PREF[k])
            if s is not None and s["value"] > 0:
                out["temp"].append((s["id"], "CPU" if k == "cpu" else (h.get("name") or "GPU")))
                have.add(k)
            p = _first(ss, "Power", _POWER_PREF[k])
            if p is not None and p["value"] > 0:
                out["power"].append((p["id"], "CPU" if k == "cpu" else (h.get("name") or "GPU")))
        if k == "cpu":
            cores = [s for s in ss if s.get("type") == "Temperature" and s.get("value")
                     and re.match(r"^(cpu )?(p-)?core #\d+$", s.get("name") or "", re.I)]
            cores.sort(key=lambda s: int(re.search(r"(\d+)$", s["name"]).group(1)))
            out["core_temp"] = [s["id"] for s in cores]
        for s in ss:
            if s.get("type") == "Fan" and s.get("value") is not None:
                lab = s.get("name") or "Fan"
                if k == "ec":
                    lab = lab.replace(" fan", "")
                out["fan"].append((s["id"], lab))
    for h in hws:
        if _kind(h.get("type")) != "ec":
            continue
        for s in h.get("sensors", []):
            if s.get("type") != "Temperature" or s.get("value") is None:
                continue
            k = "gpu" if "gpu" in (s.get("name") or "").lower() else "cpu"
            if k not in have:
                out["temp"].append((s["id"], s.get("name") or k.upper()))
    return out


class SensorService(QObject):
    updated = pyqtSignal(dict)          # son ölçüm (yardımcı biçimi)
    alert = pyqtSignal(str, float)      # sensör adı, değer
    _vendor_done = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.c = client()
        self.c.sensors.connect(self._on_helper)
        # üretici modülü (ör. Clevo EC): yönetici / PawnIO olmadan da CPU-GPU sıcaklığı ve fan devri
        self._vendor = False            # False = henüz bakılmadı, None = yok
        self._vendor_hw = None
        self._vendor_busy = False
        self._helper_t = 0.0
        self._vtimer = QTimer(self)
        self._vtimer.setInterval(1000)
        self._vtimer.timeout.connect(self._poll_vendor)
        self._vendor_done.connect(self._on_vendor)
        self.visible = False
        self._consumers = set()
        self.history = collections.deque(maxlen=HISTORY)
        self.meta = {}
        self.last = None
        self.stats = {}                 # id -> [min, max, toplam, n]
        self.since = time.time()
        self._hot_since = {}            # id -> ilk aşım zamanı
        self._alerted = {}              # id -> son bildirim zamanı
        self._csv = None                # (dosya, yazıcı, imza)
        self._tray = None
        self.alert.connect(self._notify)
        self.apply()

    # ---- abonelik
    def full(self):
        return self.visible or bool(prefs.get("sensors_alert", False)) or bool(prefs.get("sensors_csv", False))

    def needed(self):
        return self.full() or bool(self._consumers)

    def want(self, who, on):
        """Başka bir sekme (ör. Performans) sensör akışı istiyor."""
        if on:
            self._consumers.add(who)
        else:
            self._consumers.discard(who)
        self.apply()

    def apply(self):
        g = groups()
        if not self.full() and not prefs.get("perf_sensors_gpu", False):
            g = [x for x in g if x != "gpu"]
        self.c.want(self.needed(), g, 1000)
        if self.needed() and self._vendor is not None:
            self._vtimer.start()
        else:
            self._vtimer.stop()
        if not prefs.get("sensors_csv", False):
            self._close_csv()

    def set_visible(self, on):
        self.visible = on
        self.apply()

    def reset(self):
        self.stats = {}
        self.since = time.time()
        self.updated.emit(self.last or {"hardware": []})

    def stop(self):
        self._vtimer.stop()
        self._close_csv()
        if self._tray is not None:
            self._tray.hide()
        self.c.stop()

    # ---- üretici sensörleri (arka plan iş parçacığında okunur)
    def _poll_vendor(self):
        if self._vendor_busy:
            return
        self._vendor_busy = True
        threading.Thread(target=self._read_vendor, daemon=True).start()

    def _read_vendor(self):
        try:
            if self._vendor is False:
                from . import vendors
                self._vendor = vendors.detect_any()
            self._vendor_hw = self._vendor.sensors() if self._vendor else None
        except Exception as e:
            log_error(f"vendor sensors: {e!r}")
            self._vendor_hw = None
        finally:
            self._vendor_busy = False
            self._vendor_done.emit()

    def _on_vendor(self):
        if self._vendor is None:
            self._vtimer.stop()
        if self._vendor_hw is not None and time.time() - self._helper_t > 2.5:
            self._on_sensors({"t": time.time(), "hardware": []})       # yardımcı yokken de göster

    def _on_helper(self, msg):
        self._helper_t = time.time()
        self._on_sensors(msg)

    # ---- veri
    def _on_sensors(self, msg):
        if self._vendor_hw is not None:
            msg = dict(msg)
            msg["hardware"] = [self._vendor_hw] + list(msg.get("hardware", []))
        self.last = msg
        now = msg.get("t") or time.time()
        vals = {}
        for h in msg.get("hardware", []):
            for s in h.get("sensors", []):
                v = s.get("value")
                if s["id"] not in self.meta:
                    self.meta[s["id"]] = (h.get("name"), h.get("type"), s.get("name"), s.get("type"))
                if v is None:
                    continue
                vals[s["id"]] = v
                st = self.stats.get(s["id"])
                if st is None:
                    self.stats[s["id"]] = [v, v, v, 1]
                else:
                    st[0] = min(st[0], v)
                    st[1] = max(st[1], v)
                    st[2] += v
                    st[3] += 1
        self.history.append((now, vals))
        try:
            from .collect.health import note_sensors
            note_sensors(msg)              # SMART kalan ömür / çalışma saati: saatte bir sağlık geçmişine
        except Exception as e:
            log_error(f"health smart: {e!r}")
        if prefs.get("sensors_alert", False):
            self._check_alerts(msg, now)
        if prefs.get("sensors_csv", False):
            self._write_csv(msg, now)
        self.updated.emit(msg)

    def stat(self, sid):
        st = self.stats.get(sid)
        if not st:
            return None, None, None
        return st[0], st[1], st[2] / st[3]

    # ---- uyarı: CPU / GPU sıcaklığı eşiği belirli süre aşarsa bildirim (aynı sensör için en çok 5 dk'da bir)
    def _check_alerts(self, msg, now):
        limit = float(prefs.get("sensors_alert_temp", 95))
        hold = float(prefs.get("sensors_alert_secs", 30))
        for h in msg.get("hardware", []):
            if not (h["type"] in ("Cpu", "EmbeddedController") or h["type"].startswith("Gpu")):
                continue
            for s in h.get("sensors", []):
                if s["type"] != "Temperature" or s.get("value") is None:
                    continue
                if s["value"] >= limit:
                    first = self._hot_since.setdefault(s["id"], now)
                    if now - first >= hold and now - self._alerted.get(s["id"], 0) > 300:
                        self._alerted[s["id"]] = now
                        self.alert.emit(f"{h['name']} — {s['name']}", s["value"])
                else:
                    self._hot_since.pop(s["id"], None)

    def _notify(self, name, value):
        """Windows bildirimi (tepsi simgesi yalnızca bildirim için görünür olur)."""
        from PyQt6.QtGui import QIcon
        from PyQt6.QtWidgets import QSystemTrayIcon
        from .config import asset
        from .i18n import t
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        from .tray import notify_icon
        shared = notify_icon()          # tepsi sıcaklığı açıksa onun simgesi; ikinci simge açılmaz
        if shared is not None:
            shared.showMessage("mergen", t("alert_text", name=name, value=f"{value:.0f} °C"),
                               QSystemTrayIcon.MessageIcon.Warning, 10000)
            return
        if self._tray is None:
            self._tray = QSystemTrayIcon(QIcon(asset("logo.ico")))
            self._tray.setToolTip("mergen")
        self._tray.show()
        v = f"{value:.0f} °C"
        self._tray.showMessage("mergen", t("alert_text", name=name, value=v),
                               QSystemTrayIcon.MessageIcon.Warning, 10000)

    # ---- CSV
    def _write_csv(self, msg, now):
        cols = [(s["id"], f"{h['name']} / {s['name']} [{UNITS.get(s['type'], '')}]".replace(" []", ""))
                for h in msg.get("hardware", []) for s in h.get("sensors", [])]
        sig = tuple(c[0] for c in cols)
        try:
            if self._csv is None or self._csv[2] != sig:
                self._close_csv()
                os.makedirs(LOG_DIR, exist_ok=True)
                name = datetime.datetime.now().strftime("sensors-%Y%m%d-%H%M%S.csv")
                f = open(os.path.join(LOG_DIR, name), "w", encoding="utf-8-sig", newline="")
                w = csv.writer(f, delimiter=";")
                w.writerow(["time"] + [c[1] for c in cols])
                self._csv = (f, w, sig)
            f, w, _ = self._csv
            vals = {s["id"]: s.get("value") for h in msg.get("hardware", []) for s in h.get("sensors", [])}
            w.writerow([datetime.datetime.fromtimestamp(now).isoformat(" ", "seconds")] +
                       ["" if vals.get(c[0]) is None else vals[c[0]] for c in cols])
            f.flush()
        except OSError as e:
            log_error(f"sensors csv: {e!r}")
            prefs.set("sensors_csv", False)
            self._close_csv()

    def _close_csv(self):
        if self._csv is not None:
            try:
                self._csv[0].close()
            except OSError:
                pass
            self._csv = None


_service = None


def service():
    global _service
    if _service is None:
        _service = SensorService()
    return _service
