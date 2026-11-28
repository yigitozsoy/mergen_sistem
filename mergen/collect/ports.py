"""Bilgisayarın fiziksel bağlantı noktaları (yönetici istemez):

- SMBIOS tip 8 (Port Connector): üreticinin bildirdiği dış bağlantı noktaları (HDMI, Mini DP, USB-A, USB-C,
  Thunderbolt, RJ-45, ses girişi, SD kart okuyucu …). Varsa liste bunun üzerine kurulur.
- USB kök hub'ı (IOCTL): kullanıcıya açık bağlantı noktaları, USB 3 eşlikçileri (aynı fiziksel girişin SuperSpeed
  hattı), Type-C bayrağı, takılı aygıt ve çalıştığı hız.
- Sürüm bilgisi (DisplayPort / HDMI / Thunderbolt) Windows'tan okunamaz: ekran kartına / işlemciye göre "en fazla"
  tahmini verilir ve öyle etiketlenir."""
import re

from . import devprop, usbinfo, winapi

IOCTL_NODE_INFO = 0x220408


def _classify(name, port_type, ext):
    n = (name or "").lower()
    if re.search(r"tbt|thunderbolt|usb4", n):
        return "thunderbolt"
    if re.search(r"type.?c", n):
        return "usb_c"
    if "usb" in n or port_type == 0x10:
        return "usb_a"
    if "hdmi" in n:
        return "hdmi"
    if re.search(r"\bm(ini)?.?dp\b|mini.?display", n):
        return "minidp"
    if re.search(r"\bdp\b|displayport", n):
        return "dp"
    if "vga" in n:
        return "vga"
    if re.search(r"lan|rj.?45|ethernet", n) or port_type == 0x1F or ext == 0x0B:
        return "lan"
    if re.search(r"\bmic", n):
        return "mic"
    if re.search(r"\bhp\b|head|combo|audio|jack", n) or port_type == 0x1D:
        return "audio"
    if re.search(r"\bsd\b|card", n):
        return "sd"
    if re.search(r"\bdc\b|power", n):
        return "power"
    return "other"


def smbios_ports():
    from .system import _sstr, _smbios
    out = []
    for typ, raw, strs in _smbios():
        if typ != 8 or len(raw) < 9:
            continue
        ext_ref, ext, ptype = _sstr(strs, raw[6]), raw[7], raw[8]
        if not ext_ref and ext == 0:
            continue                                  # yalnızca iç bağlayıcı
        out.append({"designator": _sstr(strs, raw[4]) or ext_ref, "label": ext_ref or _sstr(strs, raw[4]),
                    "kind": _classify(ext_ref or _sstr(strs, raw[4]), ptype, ext)})
    return out


def _root_hubs():
    from . import wmi
    with wmi.com_thread():
        return [r["PNPDeviceID"] for r in wmi.query(
            "SELECT PNPDeviceID FROM Win32_PnPEntity WHERE PNPDeviceID LIKE 'USB\\\\ROOT_HUB%'", quiet=True)]


def usb_groups():
    """Kullanıcıya açık fiziksel USB girişleri: [{hub, usb2, ss: [..], type_c, usb3, device, speed, flags}]."""
    out = []
    for hub in _root_hubs():
        children = {}
        for ch in devprop.get(hub, "children") or []:
            a = devprop.get(ch, "address")
            if a:
                children[a] = ch
        for path in devprop.interfaces(usbinfo.HUB_GUID, hub):
            h = usbinfo._k32.CreateFileW(path, 0x40000000, 0x2, None, 3, 0, None)
            if h in (None, usbinfo.INVALID):
                continue
            try:
                ni = usbinfo._ioctl(h, IOCTL_NODE_INFO, bytes(76))
                n = ni[6] if ni and len(ni) > 6 else 0
                ports = {}
                for p in range(1, n + 1):
                    pp = usbinfo._ioctl(h, usbinfo.IOCTL_PORT_PROPS, p.to_bytes(4, "little") + bytes(16))
                    v2 = usbinfo._ioctl(h, usbinfo.IOCTL_INFO_EX_V2, p.to_bytes(4, "little") + (16).to_bytes(4, "little")
                                        + (7).to_bytes(4, "little") + bytes(4))
                    ex = usbinfo._ioctl(h, usbinfo.IOCTL_INFO_EX, p.to_bytes(4, "little") + bytes(31), 35)
                    props = int.from_bytes(pp[8:12], "little") if pp and len(pp) >= 16 else 0
                    ports[p] = {"props": props, "companion": int.from_bytes(pp[14:16], "little") if pp else 0,
                                "proto": int.from_bytes(v2[8:12], "little") if v2 else 0,
                                "flags": int.from_bytes(v2[12:16], "little") if v2 else 0,
                                "connected": bool(ex and int.from_bytes(ex[31:35], "little") == 1),
                                "speed": ex[23] if ex else None}
            finally:
                usbinfo._k32.CloseHandle(h)
            for p, d in ports.items():
                if not (d["props"] & 1) or not (d["proto"] & 3):        # kullanıcı girişi + USB 2 hattı
                    continue
                ss = [q for q, e in ports.items() if e["proto"] & 4 and e["companion"] == p]
                g = {"hub": hub, "usb2": p, "ss": ss, "type_c": bool(d["props"] & 8 or any(ports[q]["props"] & 8 for q in ss)),
                     "usb3": bool(ss), "device": None, "speed": None, "flags": 0}
                for q in [p] + ss:
                    if ports[q]["connected"]:
                        g["device"] = children.get(q)
                        g["speed"] = ports[q]["speed"]
                        g["flags"] = ports[q]["flags"]
                        g["port"] = q
                        break
                out.append(g)
            break
    return out


def root_port_of(inst):
    """USB aygıtının (hub arkasında da olsa) bağlı olduğu kök hub girişi: ("HS", n) / ("SS", n) ya da None."""
    for p in devprop.get(inst, "location_paths") or []:
        m = re.search(r"ACPI\((HS|SS|USB|PRT)(\d+)\)", p)
        if m:
            return m.group(1), int(m.group(2))
    p = devprop.get(inst, "location_paths") or []
    for s in p:
        m = re.search(r"USBROOT\(\d+\)#USB\((\d+)\)", s)
        if m:
            return "?", int(m.group(1))
    return None


def group_for(groups, inst):
    rp = root_port_of(inst)
    if not rp:
        return None
    kind, n = rp
    for g in groups:
        if (kind in ("HS", "?") and g["usb2"] == n) or (kind == "SS" and n in g["ss"]):
            return g
    # SSxx numarası bazen ss dizinine göre (1 = ilk SuperSpeed girişi) verilir
    if kind == "SS":
        ss_all = sorted(q for g in groups for q in g["ss"])
        if 0 < n <= len(ss_all):
            q = ss_all[n - 1]
            return next((g for g in groups if q in g["ss"]), None)
    return None


# ------------------------------------------------------------------------------------------------ sürüm tahminleri
def video_caps(gpu_name):
    """Ekran kartının desteklediği en yüksek DisplayPort / HDMI sürümü (tahmin; bağlantı noktası daha düşük olabilir)."""
    n = (gpu_name or "").lower()
    table = [
        (r"rtx\s*50", "DP 2.1b", "HDMI 2.1b"), (r"rtx\s*[34]0", "DP 1.4a", "HDMI 2.1"),
        (r"rtx\s*20|gtx\s*16", "DP 1.4a", "HDMI 2.0b"), (r"gtx\s*10", "DP 1.4", "HDMI 2.0b"),
        (r"rx\s*[79]\d{3}|radeon\s*(780m|880m|890m)", "DP 2.1", "HDMI 2.1"),
        (r"rx\s*6\d{3}|radeon\s*(660m|680m)", "DP 1.4a", "HDMI 2.1"),
        (r"\barc\b|core ultra", "DP 2.1", "HDMI 2.1"),
        (r"iris\s*xe|uhd graphics", "DP 1.4a", "HDMI 2.0b"),
    ]
    for rx, dp, hdmi in table:
        if re.search(rx, n):
            return {"dp": dp, "hdmi": hdmi}
    return None


def cpu_name():
    return winapi.reg(winapi.HKLM, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0", "ProcessorNameString") or ""


def thunderbolt_caps(cpu=None):
    n = (cpu or cpu_name()).lower()
    m = re.search(r"i[3579]-(1[1-4])\d{3}", n)
    if m:
        return {"version": "Thunderbolt 4", "gbps": 40}
    if "core(tm) ultra" in n or "core ultra" in n:
        return {"version": "Thunderbolt 4 / 5", "gbps": 40}
    if re.search(r"ryzen.*(7[0-9]40|8[0-9]40|ai)", n):
        return {"version": "USB4", "gbps": 40}
    return None


def usb_speed_text(g):
    """Grubun yeteneği: "USB 3.x (5 Gb/s+)" / "USB 2.0"."""
    if g is None:
        return None
    return "USB 3" if g["usb3"] else "USB 2.0"


def collect(gpus=()):
    """→ {"ports": [...], "groups": [...], "source": "smbios" | "usb"}"""
    groups = usb_groups()
    sm = smbios_ports()
    ports = []
    if sm:
        c_groups = [g for g in groups if g["type_c"]]
        a_groups = [g for g in groups if not g["type_c"] and g["usb3"]] + \
                   [g for g in groups if not g["type_c"] and not g["usb3"]]
        for p in sm:
            g = None
            if p["kind"] in ("usb_c", "thunderbolt") and c_groups:
                g = c_groups.pop(0)
            elif p["kind"] == "usb_a" and a_groups:
                g = a_groups.pop(0)
            ports.append(dict(p, usb=g))
        source = "smbios"
    else:
        for g in groups:
            ports.append({"designator": f"USB {g['usb2']}", "label": "USB-C" if g["type_c"] else "USB",
                          "kind": "usb_c" if g["type_c"] else "usb_a", "usb": g})
        source = "usb"
    caps = [video_caps(x) for x in gpus]
    caps = [c for c in caps if c]
    tb = thunderbolt_caps()
    for p in ports:
        if p["kind"] in ("hdmi", "dp", "minidp") and caps:
            key = "hdmi" if p["kind"] == "hdmi" else "dp"
            p["max_version"] = max((c[key] for c in caps), key=lambda s: [int(x) for x in re.findall(r"\d+", s)])
        if p["kind"] == "thunderbolt" and tb:
            p["max_version"] = f"{tb['version']} ({tb['gbps']} Gb/s)"
        if p.get("usb"):
            p["usb_cap"] = usb_speed_text(p["usb"])
    return {"ports": ports, "groups": groups, "source": source}
