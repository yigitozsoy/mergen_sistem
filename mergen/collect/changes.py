"""Ne değişti? "Dün çalışıyordu, bugün çalışmıyor" sorusu için zaman çizelgesi.

İki kaynak: (1) Windows'un kendi kayıtları (kurulan / kaldırılan programlar, güncellemeler, yeni servisler, yeni sürücüler) ve
(2) mergen'in günde bir aldığı küçük anlık kayıt (`%LOCALAPPDATA%\\mergen\\changes.json`): program, sürücü, servis, başlangıç
listelerinin farkı. Kayıt yalnızca bu bilgisayarda kalır."""
import datetime
import json
import os
import time

from ..config import DATA_DIR, log_error
from . import wmi
from .troubleshoot import STORE, _wu_history, events

FILE = os.path.join(DATA_DIR, "changes.json")
KEEP_DAYS = 180


# ------------------------------------------------------------------------------------------------ anlık kayıt ve fark
def snapshot():
    from . import drivers, programs, services, startup
    svc = services.collect()
    return {"programs": _joined((p.get("name"), p.get("version")) for p in programs.collect()),
            "drivers": _joined((d["device"], d.get("version")) for d in drivers.collect() if d.get("present") and d.get("version")),
            "services": {s["display"]: s["start"] or "" for s in svc if not _per_user(s["name"])},
            "startup": {f"{r.get('name')}": "on" if r.get("enabled") else "off" for r in startup.collect(svc)
                        if r.get("name") and r.get("source") != "service"}}


def _joined(pairs):
    """Aynı adlı öğelerin sürümleri tek, sıralı metinde (yoksa her turda biri seçilip sahte değişiklik çıkar)."""
    d = {}
    for name, ver in pairs:
        if name:
            d.setdefault(name, set()).add(ver or "")
    return {n: ", ".join(sorted(v)) for n, v in d.items()}


def _per_user(name):
    """"CDPUserSvc_3b1a2" gibi her oturumda adı değişen kullanıcı servisleri."""
    head, _sep, tail = (name or "").rpartition("_")
    return bool(head) and 4 <= len(tail) <= 8 and all(c in "0123456789abcdef" for c in tail.lower())


def diff(old, new):
    """Saf: [{area, what ("added" | "removed" | "changed"), name, detail}]."""
    out = []
    for area in ("programs", "drivers", "services", "startup"):
        a, b = old.get(area), new.get(area)
        if not a or not b:                       # bir taraf okunamadıysa her şeyi "kalktı" sayma
            continue
        for n in sorted(b.keys() - a.keys()):
            out.append({"area": area, "what": "added", "name": n, "detail": b[n]})
        for n in sorted(a.keys() - b.keys()) if area != "drivers" else ():      # aygıtın çıkarılması değişiklik sayılmaz
            out.append({"area": area, "what": "removed", "name": n, "detail": a[n]})
        for n in sorted(a.keys() & b.keys()):
            if a[n] != b[n]:
                out.append({"area": area, "what": "changed", "name": n, "detail": f"{a[n] or '—'} → {b[n] or '—'}"})
    return out


def load(path=None):
    try:
        with open(path or FILE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def record(snap=None, path=None, now=None):
    """Anlık kaydı öncekiyle karşılaştırıp farkı listeye ekler. Dönüş: yeni farklar."""
    path = path or FILE
    now = now or datetime.datetime.now().isoformat(timespec="seconds")
    d = load(path)
    snap = snap or snapshot()
    new = [dict(x, time=now, since=d.get("time", "")) for x in diff(d.get("snap") or {}, snap)]
    limit = (datetime.datetime.fromisoformat(now) - datetime.timedelta(days=KEEP_DAYS)).isoformat()
    # okunamayan alan eski haliyle kalsın
    merged = {k: snap.get(k) or (d.get("snap") or {}).get(k) or {} for k in ("programs", "drivers", "services", "startup")}
    d = {"time": now, "snap": merged, "log": [x for x in (d.get("log") or []) if x["time"] >= limit] + new}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, path)
    return new


def recorded_today(path=None):
    return load(path).get("time", "")[:10] == datetime.date.today().isoformat()


# ------------------------------------------------------------------------------------------------ Windows kayıtları
def windows_rows(days=30):
    since = (datetime.datetime.now() - datetime.timedelta(days=days)).isoformat(timespec="seconds")
    ms = days * 86400000
    out = []

    def add(when, area, what, name, detail=""):
        if when and when >= since and name:
            out.append({"time": when, "area": area, "what": what, "name": name, "detail": detail})
    for h in _wu_history(400):
        if STORE.match(h["title"]):
            area, name = "store", h["title"].split("-", 1)[1]
        else:
            area, name = "updates", h["title"]
        if "KB2267602" in name:                  # Defender tanımları günde birkaç kez gelir
            continue
        # WUA tarihleri UTC
        when = datetime.datetime.fromisoformat(h["time"]).replace(tzinfo=datetime.timezone.utc).astimezone()
        add(when.replace(tzinfo=None).isoformat(timespec="seconds"), area, {2: "added", 3: "added", 4: "failed", 5: "failed"}.get(h["result"], ""), name,
            f"0x{h['code']:08X}" if h["result"] in (4, 5) else "")
    for r in wmi.query("SELECT ProductName, TimeGenerated, EventIdentifier FROM Win32_ReliabilityRecords WHERE SourceName='MsiInstaller'", quiet=True):
        what = {1033: "added", 11707: "added", 1034: "removed", 11724: "removed", 1035: "changed", 1036: "changed"}.get((r.get("EventIdentifier") or 0) & 0xFFFF)
        d = wmi.cim_date(r.get("TimeGenerated"))
        if what and d:
            d = d.replace(tzinfo=datetime.timezone.utc).astimezone().replace(tzinfo=None)
            add(d.isoformat(timespec="seconds"), "programs", what, r.get("ProductName"))
    from . import programs
    try:
        for p in programs.registry_programs():
            if p.get("date"):
                add(p["date"][:10] + "T00:00:00", "programs", "added", p["name"], p.get("version") or "")
    except OSError as e:
        log_error(f"changes programs: {e!r}")
    tm = f"TimeCreated[timediff(@SystemTime) <= {ms}]"
    for when, _i, x in events("System", f"*[System[Provider[@Name='Service Control Manager'] and EventID=7045 and {tm}]]", 200) or []:
        add(when, "services", "added", x.get("ServiceName"), x.get("ImagePath", ""))
    for when, _i, x in events("System", f"*[System[Provider[@Name='Microsoft-Windows-UserPnp'] and EventID=20001 and {tm}]]", 200) or []:
        add(when, "drivers", "added", x.get("DriverDescription") or x.get("DriverName") or x.get("DeviceInstanceID"), x.get("DriverVersion", ""))
    return out


def merge(rows):
    """Saf: aynı gün, aynı alan ve ad iki kez geldiyse saati belli olan kalır; yeniden eskiye sıralar."""
    best = {}
    for r in rows:
        if not r["what"]:
            continue
        k = (r["time"][:10], r["area"], r["what"], (r["name"] or "").casefold())
        old = best.get(k)
        if old is None or (old["time"].endswith("T00:00:00") and not r["time"].endswith("T00:00:00")):
            best[k] = r
    out = sorted(best.values(), key=lambda r: r["time"], reverse=True)
    for i, r in enumerate(out):
        r["id"] = f"ch{i}"
    return out


def collect(days=30):
    since = (datetime.datetime.now() - datetime.timedelta(days=days)).isoformat(timespec="seconds")
    d = load()
    return merge(windows_rows(days) + [dict(x) for x in d.get("log", []) if x["time"] >= since])


def daily():
    """Günde bir, arka planda (app.py çağırır)."""
    if recorded_today():
        return
    try:
        with wmi.com_thread():
            t0 = time.time()
            record()
            if time.time() - t0 > 30:
                log_error("changes: snapshot slow")
    except Exception as e:
        log_error(f"changes: {e!r}")
