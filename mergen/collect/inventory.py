"""Envanter / varlık kaydı (IT): bir bilgisayarın kimlik kartı — model, seri, işlemci, bellek, diskler, Windows ve
lisans, ağ kartları, BitLocker, destek sayfası, kurulu yazılımlar.

Arayüzsüz; CLI (`inventory`, `support-bundle`) ve MCP kullanır. WMI çağırdığı için arayüz iş parçacığında çağırma.
Kişisel / kimlik alanları (PERSONAL) `strip()` ile çıkarılır; varsayılan olarak çıkarılmış verilir.
CSV tek satır = tek makine: çok makineden toplarken aynı dosyaya `append` ile eklenir."""
import csv
import datetime
import html
import io
import os

from .. import __version__
from ..config import log_error

# Çıkarılınca yerine None konan alanlar (makine, ağ, disk düzeyinde)
PERSONAL = {"computer", "user", "domain", "serial", "uuid", "product_key", "mac", "ipv4"}

# CSV sütunları (düz; yazılımlar yalnızca sayı olarak)
CSV_COLS = ["collected", "computer", "user", "domain", "manufacturer", "model", "serial", "chassis", "bios", "bios_date",
            "cpu", "cores", "threads", "memory_gb", "memory_modules", "gpus", "disks", "os", "os_build", "os_install",
            "last_boot", "license", "license_channel", "secure_boot", "bitlocker", "macs", "support_url",
            "software_count"]

CHASSIS = {3: "desktop", 4: "desktop", 5: "desktop", 6: "desktop", 7: "desktop", 13: "all-in-one", 15: "desktop",
           8: "laptop", 9: "laptop", 10: "laptop", 14: "laptop", 31: "laptop", 32: "laptop", 30: "tablet", 35: "mini-pc",
           36: "mini-pc", 17: "server", 23: "server", 28: "server"}
LICENSE = {0: "unlicensed", 1: "licensed", 2: "oob-grace", 3: "oot-grace", 4: "non-genuine-grace", 5: "notification",
           6: "extended-grace"}
WINDOWS_APP_ID = "55c92734-d682-4d71-983e-d6ec3f16059f"


def _d(v):
    dt = _wmi().cim_date(v)
    return dt.strftime("%Y-%m-%d") if dt else None


def _wmi():
    from . import wmi
    return wmi


def _secure_boot():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\SecureBoot\State") as k:
            return bool(winreg.QueryValueEx(k, "UEFISecureBootEnabled")[0])
    except OSError:
        return None


def gather(software=True):
    """→ sözlük (kişisel alanlar dahil; dışarı vermeden önce strip())."""
    wmi = _wmi()
    q, cl = wmi.query, wmi.clean
    out = {"collected": datetime.datetime.now().isoformat(timespec="seconds"), "mergen": __version__}
    with wmi.com_thread():
        cs = (q("SELECT Name,Manufacturer,Model,Domain,PartOfDomain,UserName,SystemType FROM Win32_ComputerSystem",
                quiet=True) or [{}])[0]
        bios = (q("SELECT SerialNumber,SMBIOSBIOSVersion,ReleaseDate FROM Win32_BIOS", quiet=True) or [{}])[0]
        prod = (q("SELECT UUID FROM Win32_ComputerSystemProduct", quiet=True) or [{}])[0]
        enc = (q("SELECT ChassisTypes FROM Win32_SystemEnclosure", quiet=True) or [{}])[0]
        cpu = (q("SELECT Name,NumberOfCores,NumberOfLogicalProcessors FROM Win32_Processor", quiet=True) or [{}])[0]
        mem = q("SELECT Capacity,Manufacturer,PartNumber,Speed FROM Win32_PhysicalMemory", quiet=True)
        gpus = q("SELECT Name,DriverVersion FROM Win32_VideoController", quiet=True)
        disks = q("SELECT Model,Size,SerialNumber,InterfaceType,MediaType FROM Win32_DiskDrive", quiet=True)
        osr = (q("SELECT Caption,Version,BuildNumber,OSArchitecture,InstallDate,LastBootUpTime FROM "
                 "Win32_OperatingSystem", quiet=True) or [{}])[0]
        lic = q("SELECT LicenseStatus,Description,PartialProductKey FROM SoftwareLicensingProduct WHERE "
                f"ApplicationID='{WINDOWS_APP_ID}' AND PartialProductKey IS NOT NULL", quiet=True)
        nics = q("SELECT Description,MACAddress,IPAddress FROM Win32_NetworkAdapterConfiguration WHERE IPEnabled=True",
                 quiet=True)
        try:
            from .protect import _bitlocker
            bl = _bitlocker()
        except Exception as e:
            log_error(f"inventory bitlocker: {e!r}")
            bl = {}
    user = cs.get("UserName") or os.environ.get("USERNAME")
    ch = (enc.get("ChassisTypes") or [None])
    manufacturer, model = cl(cs.get("Manufacturer")), cl(cs.get("Model"))
    support = None
    try:
        from . import brands
        key = brands.detect(model, manufacturer=manufacturer)
        b = brands.info(key) if key else None
        support = b["url"] if b else None
    except Exception:
        pass
    out.update({
        "computer": cs.get("Name"), "user": user,
        "domain": cs.get("Domain") if cs.get("PartOfDomain") else None,
        "workgroup": None if cs.get("PartOfDomain") else cs.get("Domain"),
        "joined": "domain" if cs.get("PartOfDomain") else "workgroup",
        "manufacturer": manufacturer, "model": model, "serial": cl(bios.get("SerialNumber")),
        "uuid": cl(prod.get("UUID")), "chassis": CHASSIS.get(ch[0] if ch else None, "other"),
        "bios": cl(bios.get("SMBIOSBIOSVersion")), "bios_date": _d(bios.get("ReleaseDate")),
        "cpu": cl(cpu.get("Name")), "cores": cpu.get("NumberOfCores"), "threads": cpu.get("NumberOfLogicalProcessors"),
        "memory_gb": round(sum(int(m.get("Capacity") or 0) for m in mem) / 2 ** 30, 1) if mem else None,
        "memory_modules": [{"size_gb": round(int(m.get("Capacity") or 0) / 2 ** 30, 1), "speed": m.get("Speed"),
                            "maker": cl(m.get("Manufacturer")), "part": cl(m.get("PartNumber"))} for m in mem],
        "gpus": [{"name": cl(g.get("Name")), "driver": g.get("DriverVersion")} for g in gpus if cl(g.get("Name"))],
        "disks": [{"model": cl(d.get("Model")), "size_gb": round(int(d.get("Size") or 0) / 1e9),
                   "bus": d.get("InterfaceType"), "serial": cl(d.get("SerialNumber"))} for d in disks],
        "os": cl(osr.get("Caption")), "os_version": osr.get("Version"), "os_build": osr.get("BuildNumber"),
        "os_arch": osr.get("OSArchitecture"), "os_install": _d(osr.get("InstallDate")),
        "last_boot": (wmi.cim_date(osr.get("LastBootUpTime")) or datetime.datetime.min).isoformat(timespec="minutes")
        if osr.get("LastBootUpTime") else None,
        "license": LICENSE.get((lic or [{}])[0].get("LicenseStatus")) if lic else None,
        "license_channel": _channel((lic or [{}])[0].get("Description")) if lic else None,
        "product_key": ("*****-" + lic[0]["PartialProductKey"]) if lic and lic[0].get("PartialProductKey") else None,
        "secure_boot": _secure_boot(),
        "bitlocker": {k: {1: "on", 2: "off", 3: "encrypting", 4: "decrypting", 5: "suspended", 6: "locked"}.get(v, str(v))
                      for k, v in bl.items()},
        "network": [{"name": cl(n.get("Description")), "mac": n.get("MACAddress"),
                     "ipv4": [ip for ip in (n.get("IPAddress") or []) if ":" not in ip]} for n in nics],
        "support_url": support,
    })
    if software:
        try:
            from . import programs
            rows = programs.collect()
            out["software"] = sorted(({"name": r.get("name"), "version": r.get("version"),
                                       "publisher": r.get("publisher"), "kind": r.get("kind")}
                                      for r in rows if r.get("name")), key=lambda r: r["name"].casefold())
        except Exception as e:
            log_error(f"inventory programs: {e!r}")
            out["software"] = []
    return out


def _channel(desc):
    """'Windows(R) Operating System, OEM_DM channel' → OEM_DM."""
    d = str(desc or "")
    if "," in d:
        d = d.rsplit(",", 1)[1]
    return d.replace("channel", "").strip() or None


def strip(d):
    """Kişisel alanları çıkarılmış kopya (saf)."""
    def clean(o):
        if isinstance(o, dict):
            return {k: (None if k in PERSONAL else clean(v)) for k, v in o.items()}
        if isinstance(o, list):
            return [clean(x) for x in o]
        return o
    return clean(d)


def flat(d):
    """CSV satırı (saf): listeler kısa metne indirgenir."""
    r = {k: d.get(k) for k in CSV_COLS}
    r["memory_modules"] = len(d.get("memory_modules") or [])
    r["gpus"] = "; ".join(g["name"] for g in d.get("gpus") or [] if g.get("name"))
    r["disks"] = "; ".join(f"{x.get('model')} {x.get('size_gb')} GB" for x in d.get("disks") or [])
    r["bitlocker"] = "; ".join(f"{k} {v}" for k, v in (d.get("bitlocker") or {}).items())
    r["macs"] = "; ".join(n["mac"] for n in d.get("network") or [] if n.get("mac"))
    r["software_count"] = len(d.get("software") or []) if "software" in d else None
    r["secure_boot"] = {True: "on", False: "off"}.get(d.get("secure_boot"))
    return {k: ("" if v is None else v) for k, v in r.items()}


def to_csv(d, header=True):
    buf = io.StringIO()
    w = csv.DictWriter(buf, CSV_COLS, lineterminator="\n")
    if header:
        w.writeheader()
    w.writerow(flat(d))
    return buf.getvalue()


def to_html(d, title="mergen envanter"):
    e = html.escape

    def table(rows, cols):
        h = "".join(f"<th>{e(c)}</th>" for c in cols)
        b = "".join("<tr>" + "".join(f"<td>{e(str(r.get(c) if r.get(c) is not None else ''))}</td>" for c in cols)
                    + "</tr>" for r in rows)
        return f"<table><tr>{h}</tr>{b}</table>"

    f = flat(d)
    main = "".join(f"<tr><th>{e(k)}</th><td>{e(str(v))}</td></tr>" for k, v in f.items() if v not in ("", None))
    parts = [f"<h1>{e(d.get('model') or title)}</h1><table>{main}</table>"]
    if d.get("network"):
        parts.append("<h2>Network</h2>" + table([{**n, "ipv4": ", ".join(n.get("ipv4") or [])}
                                                 for n in d["network"]], ["name", "mac", "ipv4"]))
    if d.get("software"):
        parts.append(f"<h2>Software ({len(d['software'])})</h2>" + table(d["software"], ["name", "version", "publisher"]))
    css = ("body{font:14px Segoe UI,sans-serif;margin:24px;color:#1a1a1a}table{border-collapse:collapse;margin:8px 0 20px}"
           "th,td{text-align:left;padding:4px 10px;border-bottom:1px solid #e4e4e4;vertical-align:top}"
           "th{color:#666;font-weight:500}h1{font-size:22px}h2{font-size:16px;margin-top:24px}")
    return (f"<!doctype html><html><head><meta charset='utf-8'><title>{e(title)}</title><style>{css}</style></head>"
            f"<body>{''.join(parts)}</body></html>")


def write(path, d, append=False):
    """Uzantıya göre .csv / .html / .json yazar. CSV + append: başlık yalnızca dosya yoksa / boşsa."""
    import json
    ext = os.path.splitext(path)[1].lower()
    if ext == ".csv":
        exists = append and os.path.exists(path) and os.path.getsize(path) > 0
        with open(path, "a" if append else "w", encoding="utf-8-sig" if not exists else "utf-8", newline="") as fh:
            fh.write(to_csv(d, header=not exists))
    elif ext in (".html", ".htm"):
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(to_html(d))
    elif ext == ".json":
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(d, fh, ensure_ascii=False, indent=1, default=str)
    else:
        raise ValueError(ext)
    return path
