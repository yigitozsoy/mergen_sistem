"""Sistem hijyeni, tanı ve yedekli güvenli onarım:
- Yazılımsal OpenGL/GPU ortam değişkeni tuzağı (GALLIUM_DRIVER=llvmpipe, QT_OPENGL_DLL=opengl32.dll…)
- Kullanıcı PATH içindeki var olmayan / tekrarlı girdiler
- Yetim OneDrive klasör yönlendirmesi (OneDrive kapalıyken User Shell Folders'ın OneDrive'a bakması)
- BIOS yaşı ve Secure Boot / TPM-WMI (1796 / 1797 — UEFI CA 2023) denetimi
- Yedekli güvenli otomatik onarım (plan_safe / apply_safe / undo_safe)
- Windows sistem bütünlüğü onarımı (DISM / SFC / Winsock)

Kayıt defteri yazan tüm işlevler `env_key` ve `undo_path` parametresi alır; gerçek sisteme dokunmadan test edilebilir.
"""
import ctypes
import datetime
import json
import os
import time
import winreg

from ..config import DATA_DIR, log_error
from ..i18n import is_tr

ENV_KEY = r"Environment"
UNDO_FILE = os.path.join(DATA_DIR, "sysfix-undo.json")

# Değer eşleştiğinde ekran kartı yerine CPU yazılımsal çizime zorlayan ortam değişkenleri
SW_OPENGL_TRAPS = {
    "GALLIUM_DRIVER": {"llvmpipe", "softpipe", "swr"},
    "QT_OPENGL_DLL": {"opengl32.dll", "software"},
    "QT_OPENGL": {"software"},
    "LIBGL_ALWAYS_SOFTWARE": {"1", "true", "yes"},
}


def _L(tr, en):
    return tr if is_tr() else en


def _broadcast_env():
    try:
        HWND_BROADCAST, WM_SETTINGCHANGE = 0xFFFF, 0x001A
        ctypes.windll.user32.SendMessageTimeoutW(HWND_BROADCAST, WM_SETTINGCHANGE, 0, "Environment", 0x0002, 1000, None)
    except Exception:
        pass


def _load_undo(path=UNDO_FILE):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save_undo(data, path=UNDO_FILE):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _read_env(env_key=ENV_KEY):
    out = {}
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, env_key, 0, winreg.KEY_READ) as k:
            i = 0
            while True:
                try:
                    name, val, typ = winreg.EnumValue(k, i)
                except OSError:
                    break
                out[name] = (val, typ)
                i += 1
    except OSError:
        pass
    return out


# ------------------------------------------------------------------------------------------------ yazılımsal OpenGL
def find_sw_opengl(env_key=ENV_KEY):
    """Harici GPU'yu devre dışı bırakan yazılımsal OpenGL ortam değişkenleri: [(ad, değer, tip)]."""
    env = _read_env(env_key)
    found = []
    for name, (val, typ) in env.items():
        bad = SW_OPENGL_TRAPS.get(name.upper())
        if bad and str(val or "").strip().lower() in bad:
            found.append((name, str(val), typ))
    return found


def fix_sw_opengl(env_key=ENV_KEY, undo_path=UNDO_FILE, broadcast=True):
    """Yazılımsal OpenGL değişkenlerini yedekleyip kaldırır. -> {"ok", "removed": [(ad, değer)]}."""
    found = find_sw_opengl(env_key)
    if not found:
        return {"ok": True, "removed": []}
    undo = _load_undo(undo_path)
    saved = undo.setdefault("env_removed", {})
    removed = []
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, env_key, 0, winreg.KEY_SET_VALUE) as k:
            for name, val, typ in found:
                saved.setdefault(name, [val, typ])
                winreg.DeleteValue(k, name)
                removed.append((name, val))
        undo["t"] = time.time()
        _save_undo(undo, undo_path)
        if broadcast:
            _broadcast_env()
    except OSError as e:
        log_error(f"sysfix sw_opengl: {e!r}")
        return {"ok": False, "error": str(e), "removed": removed}
    return {"ok": True, "removed": removed}


# ------------------------------------------------------------------------------------------------ ölü / tekrarlı PATH
def find_dead_path(env_key=ENV_KEY):
    """Kullanıcı PATH'inde var olmayan veya tekrarlanan girdiler: {"raw", "typ", "dead": [...], "dups": [...], "kept": [...]}."""
    env = _read_env(env_key)
    entry = next(((v, typ) for k, (v, typ) in env.items() if k.lower() == "path"), None)
    if not entry:
        return {"raw": "", "typ": winreg.REG_EXPAND_SZ, "dead": [], "dups": [], "kept": []}
    raw, typ = str(entry[0] or ""), entry[1]
    parts = [p for p in raw.split(";") if p.strip()]
    kept, dead, dups, seen = [], [], [], set()
    for p in parts:
        exp = os.path.normcase(os.path.normpath(os.path.expandvars(p)))
        if not os.path.exists(os.path.expandvars(p)):
            dead.append(p)
        elif exp in seen:
            dups.append(p)
        else:
            seen.add(exp)
            kept.append(p)
    return {"raw": raw, "typ": typ, "dead": dead, "dups": dups, "kept": kept}


def fix_dead_path(env_key=ENV_KEY, undo_path=UNDO_FILE, broadcast=True):
    """Kullanıcı PATH'inden ölü / tekrarlı girdileri yedekleyip temizler."""
    info = find_dead_path(env_key)
    if not info["dead"] and not info["dups"]:
        return {"ok": True, "removed": []}
    undo = _load_undo(undo_path)
    undo.setdefault("path_old", [info["raw"], info["typ"]])
    undo["t"] = time.time()
    _save_undo(undo, undo_path)
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, env_key) as k:
            winreg.SetValueEx(k, "Path", 0, winreg.REG_EXPAND_SZ, ";".join(info["kept"]))
        if broadcast:
            _broadcast_env()
    except OSError as e:
        log_error(f"sysfix dead_path: {e!r}")
        return {"ok": False, "error": str(e), "removed": []}
    return {"ok": True, "removed": info["dead"] + info["dups"]}


def undo_env(env_key=ENV_KEY, undo_path=UNDO_FILE, broadcast=True):
    """sysfix-undo.json içindeki eski ortam değişkeni ve PATH değerlerini geri yazar. -> geri yazılan adet."""
    undo = _load_undo(undo_path)
    n = 0
    if not undo:
        return 0
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, env_key) as k:
        for name, (val, typ) in (undo.get("env_removed") or {}).items():
            winreg.SetValueEx(k, name, 0, typ or winreg.REG_SZ, val)
            n += 1
        po = undo.get("path_old")
        if po and len(po) == 2:
            winreg.SetValueEx(k, "Path", 0, po[1] or winreg.REG_EXPAND_SZ, po[0])
            n += 1
    if n:
        try:
            os.replace(undo_path, undo_path + ".applied")
        except OSError:
            pass
        if broadcast:
            _broadcast_env()
    return n


# ------------------------------------------------------------------------------------------------ BIOS & TPM-WMI
def _parse_wmi_date(s):
    s = str(s or "")
    if len(s) >= 8 and s[:8].isdigit():
        try:
            return datetime.date(int(s[:4]), int(s[4:6]), int(s[6:8]))
        except ValueError:
            return None
    return None


def gather_bios_tpm():
    """BIOS sürümü/yaşı + son 30 gündeki TPM-WMI 1796/1797 (Secure Boot CA 2023) olay sayısı."""
    from . import troubleshoot, wmi
    bios = wmi.first("SELECT Manufacturer, SMBIOSBIOSVersion, ReleaseDate FROM Win32_BIOS", quiet=True) or {}
    cs = wmi.first("SELECT Manufacturer, Model FROM Win32_ComputerSystem", quiet=True) or {}
    rd = _parse_wmi_date(bios.get("ReleaseDate"))
    age_days = (datetime.date.today() - rd).days if rd else None
    tpm_ev = troubleshoot.events(
        "System",
        "*[System[Provider[@Name='Microsoft-Windows-TPM-WMI'] and (EventID=1796 or EventID=1797)"
        " and TimeCreated[timediff(@SystemTime) <= 2592000000]]]",
        limit=10,
    ) or []
    return {
        "bios_vendor": wmi.clean(bios.get("Manufacturer")) or "",
        "bios_version": wmi.clean(bios.get("SMBIOSBIOSVersion")) or "",
        "bios_date": rd.isoformat() if rd else "",
        "bios_age_days": age_days,
        "pc_vendor": wmi.clean(cs.get("Manufacturer")) or "",
        "pc_model": wmi.clean(cs.get("Model")) or "",
        "tpm_ca_events": len(tpm_ev),
    }


def bios_advice(d):
    """Üreticiye göre BIOS güncelleme notu (Monster/Clevo kasalar özel uyarılır)."""
    m = f"{d.get('pc_vendor', '')} {d.get('pc_model', '')}".lower()
    if any(k in m for k in ("abra", "tulpar", "semruk", "huma", "monster", "clevo")):
        return _L("Monster / Clevo modellerde BIOS dosyası seri numarasıyla teknik destekten veya ücretsiz bakımda alınır; "
                  "doğrulanmamış forum dosyalarını yüklemeyin.",
                  "On Monster / Clevo laptops, obtain the BIOS from official support using your serial number; "
                  "do not flash unverified forum files.")
    return _L("Üreticinin resmi destek sayfasından modelinize uygun son BIOS sürümünü denetleyin.",
              "Check the manufacturer's official support page for the latest BIOS for your model.")


# ------------------------------------------------------------------------------------------------ güvenli otomatik onarım
def plan_safe(env_key=ENV_KEY):
    """Risksiz ve geri alınabilir onarımları tarar: [{"id", "title", "detail", "count"}]."""
    from . import cleanup
    items = []
    sw = find_sw_opengl(env_key)
    if sw:
        items.append({
            "id": "sw_opengl",
            "title": _L("Yazılımsal OpenGL ortam değişkenlerini kaldır", "Remove software OpenGL environment variables"),
            "detail": ", ".join(f"{k}={v}" for k, v, _ in sw),
            "count": len(sw),
        })
    dp = find_dead_path(env_key)
    bad_p = dp["dead"] + dp["dups"]
    if bad_p:
        items.append({
            "id": "dead_path",
            "title": _L("Kullanıcı PATH'indeki geçersiz / tekrarlı yolları temizle",
                        "Clean dead / duplicate entries in User PATH"),
            "detail": "; ".join(bad_p[:5]) + (f" (+{len(bad_p) - 5})" if len(bad_p) > 5 else ""),
            "count": len(bad_p),
        })
    cl_rows = [r for r in cleanup.scan() if not r["admin"] and not r["busy"] and r["size"] and r["key"] != "recycle"]
    cl_total = sum(r["size"] for r in cl_rows)
    if cl_total >= 50 * 1024 * 1024:
        items.append({
            "id": "cleanup_safe",
            "title": _L("Güvenli kullanıcı önbelleklerini temizle", "Clean safe user caches"),
            "detail": f"{len(cl_rows)} " + _L("kategori", "categories") + f" ({cl_total / (1024 ** 2):.0f} MB)",
            "count": len(cl_rows),
            "bytes": cl_total,
        })
    return items


def apply_safe(ids=None, env_key=ENV_KEY, undo_path=UNDO_FILE):
    """Seçili (veya tüm) güvenli onarımları uygular. -> {"ok", "results": [...]}."""
    from . import cleanup
    wanted = set(ids) if ids else {"sw_opengl", "dead_path", "cleanup_safe"}
    results = []
    if "sw_opengl" in wanted:
        r = fix_sw_opengl(env_key=env_key, undo_path=undo_path)
        if r.get("removed") or not r.get("ok"):
            results.append({"id": "sw_opengl", **r})
    if "dead_path" in wanted:
        r = fix_dead_path(env_key=env_key, undo_path=undo_path)
        if r.get("removed") or not r.get("ok"):
            results.append({"id": "dead_path", **r})
    if "cleanup_safe" in wanted:
        rows = [r for r in cleanup.scan() if not r["admin"] and not r["busy"] and r["size"] and r["key"] != "recycle"]
        freed = 0
        for row in rows:
            f, _n = cleanup.delete_files(row["file_list"], row.get("age") or 0)
            freed += f
        results.append({"id": "cleanup_safe", "ok": True, "freed": freed})
    return {"ok": all(r.get("ok", True) for r in results), "results": results}


# ------------------------------------------------------------------------------------------------ sistem bütünlüğü (DISM / SFC / ağ)
REPAIR_KINDS = ("sfc", "dism", "network", "all")


def sysrepair_script(kind):
    """Yönetici yetkisiyle çalışacak şeffaf Windows onarım PowerShell betiği."""
    k = (kind or "all").lower()
    if k not in REPAIR_KINDS:
        raise ValueError(f"unknown repair kind: {kind}")
    lines = ["$ErrorActionPreference = 'Continue'"]
    if k in ("dism", "all"):
        lines.append("Write-Host '=== DISM RestoreHealth ===' -ForegroundColor Cyan")
        lines.append("DISM.exe /Online /Cleanup-Image /RestoreHealth")
    if k in ("sfc", "all"):
        lines.append("Write-Host '=== SFC /scannow ===' -ForegroundColor Cyan")
        lines.append("sfc.exe /scannow")
    if k == "network":
        lines.append("Write-Host '=== Ag Yigini Sifirlama ===' -ForegroundColor Cyan")
        lines.append("netsh winsock reset")
        lines.append("netsh int ip reset")
        lines.append("ipconfig /flushdns")
    lines.append("Write-Host 'Tamamlandi. Kapatmak icin Enter...' -ForegroundColor Green")
    lines.append("Read-Host")
    return "\n".join(lines)


def run_sysrepair(kind):
    """DISM / SFC / ağ sıfırlama betiğini tek UAC penceresiyle (görünür konsolda) başlatır."""
    from ..actions import run_elevated
    script = sysrepair_script(kind)
    win = os.environ.get("SystemRoot", r"C:\Windows")
    ps = os.path.join(win, r"System32\WindowsPowerShell\v1.0\powershell.exe")
    import base64
    enc = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    return run_elevated(ps, f"-NoProfile -ExecutionPolicy Bypass -EncodedCommand {enc}", hidden=False)
