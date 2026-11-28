"""bediz'in (Bambu yazıcı uygulaması) masaüstü bileşeni için yazdığı durum dosyalarını salt okunur okur.

mergen yazıcıya kendisi bağlanmaz (MQTT / erişim kodu bediz'in işi); bediz'in Credential Manager kayıtları asla
okunmaz. Dosyalar: %LOCALAPPDATA%\\bediz\\Widgets\\State\\<SERİ>.json (sözleşme v1, bediz
windows/docs/widget-state.md). savedAt 30 dakikadan eskiyse uygulama kapanmış sayılır → çevrimdışı."""
import glob
import json
import os
import time

STALE_S = 30 * 60
DIRS = (("bediz", "Widgets", "State"), ("Bambu Bar", "Widgets", "State"))


def state_dirs(root=None):
    root = root or os.environ.get("LOCALAPPDATA") or ""
    return [os.path.join(root, *d) for d in DIRS]


def _load(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def parse(d, now=None):
    """Durum dosyasından masa için gereken alanlar (biçim bilinmiyorsa None)."""
    if not d or not d.get("serial") or int(d.get("v") or 0) < 1:
        return None
    now = time.time() if now is None else now
    saved = d.get("savedAt") or 0
    stale = not saved or now - float(saved) > STALE_S
    link = "offline" if stale else (d.get("link") or "offline")
    state = d.get("state") or "idle"
    progress = d.get("progress")
    remaining = d.get("remainingMinutes")
    if link == "online" and state == "printing" and d.get("endsAt") and d.get("updatedAt"):
        # bediz'in bileşen kuralı: ilerleme updatedAt → endsAt arasında doğrusal, en çok %99
        span = float(d["endsAt"]) - float(d["updatedAt"])
        if span > 0:
            frac = (now - float(d["updatedAt"])) / span
            p0 = float(progress or 0)
            progress = min(99.0, max(p0, p0 + (100 - p0) * frac))
        remaining = max(0, int((float(d["endsAt"]) - now + 59) // 60))
    temps = []
    for tmp in d.get("temps") or []:
        if isinstance(tmp, dict) and tmp.get("label"):
            temps.append({"label": tmp.get("label"), "value": tmp.get("value"), "target": tmp.get("target"),
                          "kind": tmp.get("kind")})
    active = state in ("printing", "preparing", "paused") and link == "online"
    serial = str(d["serial"])
    return {
        "serial": serial,
        "name": d.get("name") or serial,
        "model": d.get("model") or "",
        "link": link,
        "stale": stale,
        "state": state if link == "online" else "offline",
        "caption": d.get("caption"),
        "headline": d.get("headline"),
        "state_line": d.get("stateLine"),
        "reason": d.get("reason"),
        "progress": round(progress) if active and progress is not None else None,
        "remaining": remaining if active else None,
        "layers": d.get("layers"),
        "temps": temps,
        "ams": (d.get("ams") or {}).get("title") if isinstance(d.get("ams"), dict) else None,
        "humidity": (d.get("ams") or {}).get("humidity") if isinstance(d.get("ams"), dict) else None,
        "spool": d.get("activeSpoolLine"),
        "issue": (d.get("issue") or {}).get("text") if isinstance(d.get("issue"), dict) else None,
        "last_job": d.get("lastJob") if isinstance(d.get("lastJob"), dict) else None,
        "light": (d.get("tint") or d.get("stateColor")) if active else None,
        "url": d.get("url") if str(d.get("url") or "").startswith(("bediz://", "bambubar://"))
        else f"bediz://printer/{serial}",
        "saved_at": saved,
    }


def printers(root=None, now=None):
    """bediz'e kayıtlı yazıcılar (seri numarasına göre tekil; ilk bulunan klasör kazanır)."""
    out, seen = [], set()
    for folder in state_dirs(root):
        for path in sorted(glob.glob(os.path.join(folder, "*.json"))):
            if os.path.basename(path).lower() == "default.json":
                continue
            p = parse(_load(path), now)
            if p and p["serial"] not in seen:
                seen.add(p["serial"])
                out.append(p)
    return out


def as_device(p):
    """Masadaki cihaz kaydı (desk.collect()'in external biçimi)."""
    return {"id": "bediz:" + p["serial"], "kind": "printer3d", "name": p["name"], "connection": "network",
            "connected": p["link"] == "online", "brand": "bambu", "bediz": p, "members": []}
