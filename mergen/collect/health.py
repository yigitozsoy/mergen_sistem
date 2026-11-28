"""Çökme ve sağlık geçmişi (salt okunur): olay günlüğünden mavi ekranlar, beklenmeyen kapanmalar, WHEA donanım
hataları, disk / sürücü / servis hataları, uygulama çökmeleri; döküm dosyaları; Windows kararlılık endeksi; pil
kapasitesi, disk sağlığı ve SMART için günlük ölçüm geçmişi (`%LOCALAPPDATA%\\mergen\\health-history.json`).

Olaylar `EvtQuery` ile (~0,1 sn, yönetici istemez). Kararlılık endeksi Win32_ReliabilityStabilityMetrics (~1,5 sn).
Hiçbir şey silinmez, hiçbir veri ağa gitmez."""
import datetime
import glob
import os
import re
import struct
import time
import xml.etree.ElementTree as ET

from ..config import DATA_DIR, log_error, read_json, write_json
from . import wmi

NS = "{http://schemas.microsoft.com/win/2004/08/events/event}"
HISTORY_FILE = os.path.join(DATA_DIR, "health-history.json")
WINDIR = os.environ.get("SystemRoot", r"C:\Windows")

# Sık görülen hata denetimi (bugcheck) kodları → ad (Microsoft belgelerindeki adlar)
BUGCHECK = {
    0x0A: "IRQL_NOT_LESS_OR_EQUAL", 0x1A: "MEMORY_MANAGEMENT", 0x1E: "KMODE_EXCEPTION_NOT_HANDLED",
    0x24: "NTFS_FILE_SYSTEM", 0x3B: "SYSTEM_SERVICE_EXCEPTION", 0x4E: "PFN_LIST_CORRUPT",
    0x50: "PAGE_FAULT_IN_NONPAGED_AREA", 0x7A: "KERNEL_DATA_INPAGE_ERROR", 0x7E: "SYSTEM_THREAD_EXCEPTION_NOT_HANDLED",
    0x7F: "UNEXPECTED_KERNEL_MODE_TRAP", 0x9C: "MACHINE_CHECK_EXCEPTION", 0x9F: "DRIVER_POWER_STATE_FAILURE",
    0xA0: "INTERNAL_POWER_ERROR", 0xBE: "ATTEMPTED_WRITE_TO_READONLY_MEMORY", 0xC2: "BAD_POOL_CALLER",
    0xC4: "DRIVER_VERIFIER_DETECTED_VIOLATION", 0xC5: "DRIVER_CORRUPTED_EXPOOL",
    0xD1: "DRIVER_IRQL_NOT_LESS_OR_EQUAL", 0xEF: "CRITICAL_PROCESS_DIED", 0xF4: "CRITICAL_OBJECT_TERMINATION",
    0xFC: "ATTEMPTED_EXECUTE_OF_NOEXECUTE_MEMORY", 0x101: "CLOCK_WATCHDOG_TIMEOUT",
    0x109: "CRITICAL_STRUCTURE_CORRUPTION", 0x10E: "VIDEO_MEMORY_MANAGEMENT_INTERNAL", 0x113: "VIDEO_DXGKRNL_FATAL_ERROR",
    0x116: "VIDEO_TDR_FAILURE", 0x117: "VIDEO_TDR_TIMEOUT_DETECTED", 0x119: "VIDEO_SCHEDULER_INTERNAL_ERROR",
    0x11A: "EM_INITIALIZATION_FAILURE", 0x124: "WHEA_UNCORRECTABLE_ERROR", 0x133: "DPC_WATCHDOG_VIOLATION",
    0x139: "KERNEL_SECURITY_CHECK_FAILURE", 0x13A: "KERNEL_MODE_HEAP_CORRUPTION", 0x141: "VIDEO_ENGINE_TIMEOUT_DETECTED",
    0x144: "BUGCODE_USB3_DRIVER", 0x154: "UNEXPECTED_STORE_EXCEPTION", 0x15F: "CONNECTED_STANDBY_WATCHDOG_TIMEOUT_LIVEDUMP",
    0x18B: "SECURE_KERNEL_ERROR", 0x1CA: "SYNTHETIC_WATCHDOG_TIMEOUT",
    0x161: "LIVE_SYSTEM_DUMP", 0x193: "VIDEO_DXGKRNL_LIVEDUMP", 0x1B8: "MANUALLY_INITIATED_POWER_BUTTON_HOLD",
    0xE2: "MANUALLY_INITIATED_CRASH",
}

# (günlük, sağlayıcı, olay kimlikleri | None = hepsi) → tür
SYSTEM_RULES = [
    ("Microsoft-Windows-WER-SystemErrorReporting", (1001,), "bsod"),
    ("Microsoft-Windows-Kernel-Power", (41,), "shutdown"),
    ("EventLog", (6008,), "shutdown"),
    ("Microsoft-Windows-WHEA-Logger", None, "whea"),
    ("disk", (7, 51, 153), "disk"),
    ("Microsoft-Windows-Ntfs", (55, 98), "disk"),
    ("Display", (4101,), "gpu"),
    ("Microsoft-Windows-Resource-Exhaustion-Detector", (2004,), "memory"),
    ("Service Control Manager", (7031, 7034), "service"),
]
APP_RULES = [
    ("Application Error", (1000,), "app_crash"),
    ("Application Hang", (1002,), "app_hang"),
]
KINDS = ["bsod", "shutdown", "whea_fatal", "whea", "gpu", "disk", "memory", "service", "app_crash", "app_hang"]
SERIOUS = {"bsod", "shutdown", "whea_fatal", "disk"}


def bugcheck_name(code):
    if code is None:
        return ""
    return BUGCHECK.get(int(code), "")


def bugcheck_text(code):
    if not code:
        return ""
    n = bugcheck_name(code)
    return f"0x{int(code):X}" + (f" {n}" if n else "")


def _xpath(rules, days):
    parts = []
    for prov, ids, _k in rules:
        p = f"Provider[@Name='{prov}']"
        if ids:
            p = f"({p} and (" + " or ".join(f"EventID={i}" for i in ids) + "))"
        parts.append(p)
    ms = int(days * 86400 * 1000)
    return f"*[System[({' or '.join(parts)}) and TimeCreated[timediff(@SystemTime) <= {ms}]]]"


def _local_iso(st):
    """'2026-11-28T14:19:57.5242699Z' → yerel saat ISO (saniye)."""
    try:
        d = datetime.datetime.strptime(st[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=datetime.timezone.utc)
        return d.astimezone().replace(tzinfo=None).isoformat(timespec="seconds")
    except (ValueError, TypeError):
        return ""


def _hex(v):
    try:
        return int(str(v), 0)
    except (TypeError, ValueError):
        return None


def classify(prov, eid, level, data, message):
    """Bir olay → (tür, başlık, kod) ya da None. Saf işlev (test edilebilir)."""
    kind = None
    for p, ids, k in SYSTEM_RULES + APP_RULES:
        if p == prov and (ids is None or eid in ids):
            kind = k
            break
    if kind is None:
        return None
    if kind == "disk" and level == 4:          # bilgi düzeyi ("birim sağlıklı")
        return None
    code = None
    title = ""
    if kind == "bsod":
        m = re.search(r"0x[0-9a-fA-F]+", " ".join(str(v) for v in data.values() if v) or message or "")
        code = _hex(m.group(0)) if m else None
        title = bugcheck_text(code)
    elif kind == "shutdown":
        if eid == 41:
            code = _hex(data.get("BugcheckCode")) or None
            if code:
                title = bugcheck_text(code)
            elif _hex(data.get("PowerButtonTimestamp")):
                title = "power_button"
            else:
                title = "kernel_power"
        else:
            title = "unexpected"
    elif kind == "whea":
        if level in (1, 2) or eid in (18, 20, 46):
            kind = "whea_fatal"
        m = re.search(r"(?:Component|Bileşen)\s*:\s*(.+)", message or "")
        title = m.group(1).strip() if m else ""
    elif kind in ("app_crash", "app_hang"):
        title = data.get("AppName") or data.get("param1") or ""
        mod = data.get("ModuleName")
        if mod and kind == "app_crash":
            title += f" · {mod}"
        exc = data.get("ExceptionCode")
        if exc:
            code = _hex("0x" + str(exc).replace("0x", ""))
    elif kind == "service":
        title = data.get("param1") or ""
    elif kind == "gpu":
        title = data.get("param1") or ""
    if not title:
        title = (message or "").strip().split("\n")[0][:160]
    return kind, title, code


def _query(log, rules, days, limit):
    import win32evtlog as E
    out = []
    meta = {}
    try:
        h = E.EvtQuery(log, E.EvtQueryReverseDirection, _xpath(rules, days))
    except Exception as e:
        log_error(f"health/{log}: {e!r}")
        return out
    while len(out) < limit:
        try:
            batch = E.EvtNext(h, 64)
        except Exception:
            break
        if not batch:
            break
        for ev in batch:
            try:
                x = ET.fromstring(E.EvtRender(ev, E.EvtRenderEventXml))
            except Exception:
                continue
            s = x.find(NS + "System")
            prov = s.find(NS + "Provider").get("Name")
            eid = int(s.find(NS + "EventID").text or 0)
            lv = s.find(NS + "Level")
            level = int(lv.text) if lv is not None and lv.text else 0
            rid = s.find(NS + "EventRecordID")
            data = {}
            for i, d in enumerate(x.iter(NS + "Data")):
                data[d.get("Name") or f"param{i + 1}"] = d.text
            if prov not in meta:
                try:
                    meta[prov] = E.EvtOpenPublisherMetadata(prov)
                except Exception:
                    meta[prov] = None
            msg = ""
            if meta[prov] is not None:
                try:
                    msg = E.EvtFormatMessage(meta[prov], ev, E.EvtFormatMessageEvent) or ""
                except Exception:
                    msg = ""
            c = classify(prov, eid, level, data, msg)
            if c is None:
                continue
            kind, title, code = c
            out.append({"id": f"{log}:{rid.text if rid is not None else len(out)}", "log": log,
                        "time": _local_iso(s.find(NS + "TimeCreated").get("SystemTime")),
                        "kind": kind, "source": prov, "event_id": eid, "title": title, "code": code,
                        "message": msg.strip(), "app_path": data.get("AppPath") or ""})
    return out


def events(days=365, apps=True, limit=1500):
    """Olay günlüğünden çökme / sağlık olayları, yeniden eskiye."""
    rows = _query("System", SYSTEM_RULES, days, limit)
    if apps:
        rows += _query("Application", APP_RULES, days, limit)
    rows.sort(key=lambda r: r["time"], reverse=True)
    return rows


def summary(rows, days=30):
    """Son `days` gündeki olay sayıları {tür: n}."""
    since = (datetime.datetime.now() - datetime.timedelta(days=days)).isoformat(timespec="seconds")
    out = {}
    for r in rows:
        if r["time"] >= since:
            out[r["kind"]] = out.get(r["kind"], 0) + 1
    return out


def stability():
    """Windows kararlılık endeksi (1–10): {"now", "min30", "days": [(gün, ort)]} ya da None."""
    rows = wmi.query("SELECT SystemStabilityIndex, TimeGenerated FROM Win32_ReliabilityStabilityMetrics", quiet=True)
    if not rows:
        return None
    by_day = {}
    for r in rows:
        v, tg = r.get("SystemStabilityIndex"), str(r.get("TimeGenerated") or "")
        if v is None or len(tg) < 8:
            continue
        by_day.setdefault(f"{tg[:4]}-{tg[4:6]}-{tg[6:8]}", []).append(float(v))
    days = sorted((d, sum(v) / len(v)) for d, v in by_day.items())
    if not days:
        return None
    latest = max(rows, key=lambda r: str(r.get("TimeGenerated") or ""))
    return {"now": round(float(latest["SystemStabilityIndex"]), 1),
            "min30": round(min(v for _d, v in days[-30:]), 1), "days": days}


# ---------------------------------------------------------------------------------------------- döküm dosyaları
def dump_bugcheck(path):
    """Çekirdek dökümünün başlığından (DUMP_HEADER64 "PAGEDU64") hata denetimi kodu ve parametreleri."""
    try:
        with open(path, "rb") as f:
            head = f.read(0x60)
    except OSError:
        return None, []
    if head[:8] == b"PAGEDU64":
        code, *params = struct.unpack_from("<I4x4Q", head, 0x38)
        return code, list(params)
    if head[:8] == b"PAGEDUMP":          # 32 bit
        code, *params = struct.unpack_from("<I4I", head, 0x20)
        return code, list(params)
    return None, []


def _file_row(path, kind, name=""):
    try:
        st = os.stat(path)
    except OSError:
        return None
    r = {"id": path, "path": path, "kind": kind, "name": name or os.path.basename(path), "size": st.st_size,
         "time": datetime.datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"), "code": None}
    if kind in ("minidump", "memory", "live"):
        r["code"], r["params"] = dump_bugcheck(path)
    return r


def dumps():
    """-> (satırlar, erişilemeyen klasörler). Çekirdek mini dökümleri, MEMORY.DMP, canlı çekirdek raporları
    (LiveKernelReports, çoğu zaman yönetici ister), uygulama dökümleri (%LOCALAPPDATA%\\CrashDumps)."""
    rows, denied = [], []

    def scan(pattern, kind, name_fn=None, folder=None):
        if folder and os.path.isdir(folder):
            try:
                os.listdir(folder)
            except PermissionError:
                denied.append(folder)
                return
        for p in glob.glob(pattern, recursive=True):
            r = _file_row(p, kind, name_fn(p) if name_fn else "")
            if r:
                rows.append(r)

    scan(os.path.join(WINDIR, "Minidump", "*.dmp"), "minidump", folder=os.path.join(WINDIR, "Minidump"))
    scan(os.path.join(WINDIR, "MEMORY.DMP"), "memory")
    lkr = os.path.join(WINDIR, "LiveKernelReports")
    scan(os.path.join(lkr, "**", "*.dmp"), "live",
         lambda p: os.path.relpath(os.path.dirname(p), lkr).replace("\\", "/") + " · " + os.path.basename(p)
         if os.path.dirname(p) != lkr else os.path.basename(p), folder=lkr)
    cd = os.path.join(os.environ.get("LOCALAPPDATA", ""), "CrashDumps")
    scan(os.path.join(cd, "*.dmp"), "app", lambda p: re.sub(r"\.\d+\.dmp$", "", os.path.basename(p), flags=re.I))
    rows.sort(key=lambda r: r["time"], reverse=True)
    return rows, denied


# ---------------------------------------------------------------------------------------------- günlük ölçüm geçmişi
def _disk_health():
    rows = wmi.query("SELECT DeviceId,FriendlyName,Model,HealthStatus,MediaType,BusType FROM MSFT_PhysicalDisk",
                     "root\\Microsoft\\Windows\\Storage", quiet=True)
    out = {}
    for d in rows:
        name = wmi.clean(d.get("FriendlyName") or d.get("Model")) or f"Disk {d.get('DeviceId')}"
        hs = d.get("HealthStatus")
        out[f"disk:{name}"] = {"name": name, "health": {0: "healthy", 1: "warning", 2: "unhealthy"}.get(hs, "unknown")}
    return out


def snapshot():
    """Bugünün ölçümü: pil (tam şarj / tasarım mWh, sağlık %, çevrim), diskler (Windows sağlık durumu)."""
    from . import battery
    snap = {}
    for i, b in enumerate(battery.batteries()):
        key = f"battery:{b.get('name') or i}"
        snap[key] = {k: b.get(k) for k in ("name", "design", "full", "health", "cycles")}
    snap.update(_disk_health())
    return snap


def load_history(path=None):
    d = read_json(path or HISTORY_FILE) or {}
    return d if isinstance(d.get("days"), dict) else {"version": 1, "days": {}}


def record(snap=None, smart=None, path=None, today=None):
    """Bugünün ölçümünü geçmişe ekler (günde bir kayıt, aynı gün üzerine yazar; en çok ~3 yıl)."""
    path = path or HISTORY_FILE
    h = load_history(path)
    day = today or datetime.date.today().isoformat()
    cur = h["days"].get(day, {})
    if snap is None and smart is None:
        snap = snapshot()
    if snap:
        cur.update(snap)
    if smart:
        cur.update(smart)
    h["days"][day] = cur
    for old in sorted(h["days"])[:-1100]:
        del h["days"][old]
    try:
        write_json(path, h)
    except OSError as e:
        log_error(f"health history: {e!r}")
    return h


def recorded_today(path=None):
    return datetime.date.today().isoformat() in load_history(path)["days"]


SMART_KEYS = {"remaining life": "life", "percentage used": "used", "power on hours": "hours",
              "power-on hours": "hours", "data written": "written", "total bytes written": "written",
              "temperature": None}


def smart_from_sensors(msg):
    """Yardımcının iletisinden disk başına SMART özeti {"smart:<ad>": {life, used, hours, written}}."""
    out = {}
    for h in (msg or {}).get("hardware", []):
        if str(h.get("type", "")).lower() != "storage":
            continue
        d = {}
        for s in h.get("sensors", []):
            n = str(s.get("name", "")).lower()
            v = s.get("value")
            if v is None:
                continue
            for pat, key in SMART_KEYS.items():
                if key and pat in n and key not in d:
                    d[key] = round(float(v), 1)
        if d:
            d["name"] = h.get("name") or "disk"
            out[f"smart:{d['name']}"] = d
    return out


_last_smart = [0.0]


def note_sensors(msg):
    """Sensör servisi her iletide çağırır; SMART değerleri saatte en çok bir kez geçmişe yazılır."""
    if time.time() - _last_smart[0] < 3600:
        return
    sm = smart_from_sensors(msg)
    if sm:
        _last_smart[0] = time.time()
        record(snap={}, smart=sm)


def trends(hist=None, today=None):
    """Geçmişten ölçüm başına satır: ilk / son değer, 30 günlük değişim, uyarı.
    -> [{id, kind, name, first_day, first, last_day, last, d30, alert, series: [(gün, değer)]}]"""
    hist = hist or load_history()
    days = sorted(hist["days"])
    series = {}
    for day in days:
        for key, v in hist["days"][day].items():
            if not isinstance(v, dict):
                continue
            series.setdefault(key, []).append((day, v))
    today = today or datetime.date.today()
    cut = (today - datetime.timedelta(days=30)).isoformat()
    out = []
    for key, pts in series.items():
        kind = key.split(":", 1)[0]
        name = pts[-1][1].get("name") or key.split(":", 1)[-1]
        if kind == "battery":
            metric, unit = "health", "%"
        elif kind == "smart":
            metric = "life" if any("life" in v for _d, v in pts) else "used" if any("used" in v for _d, v in pts) \
                else "hours"
            unit = "%" if metric in ("life", "used") else "h"
        else:
            metric, unit = "health", ""
        vals = [(d, v.get(metric)) for d, v in pts if v.get(metric) is not None]
        if not vals:
            continue
        first_day, first = vals[0]
        last_day, last = vals[-1]
        base = next((v for d, v in vals if d >= cut), first)
        d30 = (last - base) if isinstance(last, (int, float)) and isinstance(base, (int, float)) else None
        alert = ""
        if kind == "battery" and isinstance(last, (int, float)):
            if last < 60:
                alert = "battery_low"
            elif d30 is not None and d30 <= -5:
                alert = "battery_drop"
        elif kind == "disk" and last in ("warning", "unhealthy"):
            alert = "disk_" + last
        elif kind == "smart" and metric == "life" and isinstance(last, (int, float)) and last <= 10:
            alert = "smart_life"
        elif kind == "smart" and metric == "used" and isinstance(last, (int, float)) and last >= 90:
            alert = "smart_life"
        out.append({"id": key, "kind": kind, "metric": metric, "unit": unit, "name": name,
                    "first_day": first_day, "first": first, "last_day": last_day, "last": last, "d30": d30,
                    "alert": alert, "extra": pts[-1][1], "series": vals})
    out.sort(key=lambda r: (not r["alert"], r["kind"], r["name"]))
    return out
