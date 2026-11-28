"""Bilgisayara bağlı cihazlar (Windows'un "Cihazlar ve Yazıcılar"ı gibi, kapsayıcı kimliğine göre birleştirilmiş):
fare, klavye, kulaklık, hoparlör, monitör, kamera, telefon, yazıcı, disk … Her cihaz için marka, bağlantı türü
(kablolu USB / 2.4 GHz alıcı / Bluetooth / görüntü kablosu / ağ), Bluetooth pil düzeyi, USB hızı ve çektiği akım,
takılı olduğu giriş, sürücü sorunu, üretici yazılımı kurulu mu. Dizüstünün kendi parçaları (dahili klavye, dokunmatik
yüzey, kamera, mikrofon, hoparlör) ayrı listelenir. Yönetici istemez; WMI arka plan iş parçacığında çağrılmalı.

Pil: Windows yalnızca Bluetooth (LE / HFP) cihazların pilini bildirir. 2.4 GHz alıcılı fare / kulaklıkların pili ve
şarj hızı üreticiye özel protokolle okunur → burada yok (üretici yazılımı gösterir)."""
import re

from . import brands, devprop, ports, usbinfo, wmi

ROOT_CONTAINER = "00000000-0000-0000-ffff-ffffffffffff"
devprop.KEYS.setdefault("container", ("8c7ed206-3f8a-4827-b3ab-ae9e1faefc6c", 2))
devprop.KEYS.setdefault("bt_battery", ("104ea319-6ee2-4701-bd47-8ddbf425bbe5", 2))
devprop.KEYS.setdefault("bt_connected", ("83da6326-97a6-4088-9453-a1923f573b29", 15))

KIND_ORDER = ["monitor", "camera", "headset", "speaker", "microphone", "mouse", "keyboard", "gamepad", "storage",
              "phone", "hub", "printer", "tv", "other"]
_DONGLE = re.compile(r"dongle|receiver|nano|wireless|2\.4|unifying|lightspeed|bolt|alıcı", re.I)


def _kind(members, name, audio_eps):
    n = (name or "").lower()
    classes = {m.get("PNPClass") for m in members}
    insts = " ".join(m["PNPDeviceID"] for m in members).upper()
    flows = {e["flow"] for e in audio_eps}
    if "Monitor" in classes:
        return "monitor"
    if classes & {"Printer", "PrintQueue", "WSDPrintDevice"}:
        return "printer"
    if "SWD\\DAF" in insts:
        return "tv"
    if re.search(r"iphone|ipad|galaxy|pixel|phone|telefon", n):
        return "phone"
    if re.search(r"headset|headphone|kulaklık|airpods|buds|earphone|cloud|arctis", n) or flows == {"render", "capture"}:
        return "headset"
    if "render" in flows or re.search(r"speaker|hoparlör|soundbar|\bjbl go\b", n):
        return "speaker"
    if "capture" in flows:
        return "microphone"
    if re.search(r"mouse|fare", n):
        return "mouse"
    if re.search(r"keyboard|klavye", n):
        return "keyboard"
    if "Mouse" in classes and "Keyboard" not in classes:
        return "mouse"
    if "Keyboard" in classes:
        return "keyboard"
    if "Mouse" in classes:
        return "mouse"
    if classes & {"Camera", "Image"}:
        return "camera"
    if re.search(r"controller|gamepad|xbox|dualsense|joystick", n) or "XnaComposite" in classes:
        return "gamepad"
    if classes & {"DiskDrive", "WPD", "Volume"}:
        return "storage"
    if "USB" in classes and all(re.search(r"hub", m.get("Name") or "", re.I) for m in members if m.get("PNPClass") == "USB"):
        return "hub"
    return "other"


def _connection(members, usb):
    insts = [m["PNPDeviceID"].upper() for m in members]
    if any(i.startswith(("BTHENUM", "BTHLE", "BTHHFENUM")) for i in insts):
        return "bluetooth"
    if any(i.startswith("DISPLAY\\") for i in insts):
        return "display"
    if any(i.startswith("SWD\\") for i in insts) and not any(i.startswith("USB\\") for i in insts):
        return "network"
    if usb:
        text = " ".join(x or "" for x in (usb.get("product"), usb.get("bus_desc"), usb.get("_inst")))
        return "wireless" if _DONGLE.search(text) else "usb"
    return "other"


def _usb_root(members):
    """Kapsayıcının USB aygıt örneği (arabirim değil: MI_ olmayan)."""
    usb = [m["PNPDeviceID"] for m in members if m["PNPDeviceID"].upper().startswith("USB\\")]
    for i in usb:
        if "&MI_" not in i.upper():
            return i
    return usb[0] if usb else None


def _best_name(members, usb, audio_eps):
    for m in members:                                          # Bluetooth aygıt düğümü
        i = m["PNPDeviceID"].upper()
        if (i.startswith("BTHENUM\\DEV_") or i.startswith("BTHLE\\DEV_")) and m.get("Name"):
            return m["Name"]
    if usb and usb.get("product"):
        return usb["product"]
    for m in members:
        if m.get("PNPClass") == "Monitor" and m.get("Name"):
            mm = re.search(r"\((.+)\)", m["Name"])
            return mm.group(1) if mm else m["Name"]
    for e in audio_eps:
        if e.get("adapter"):
            return e["adapter"]
    for m in members:
        if m.get("PNPClass") == "MEDIA" and m.get("Name"):
            return m["Name"]
    generic = re.compile(r"^(USB (Input|Composite) Device|HID[- ]|Generic|USB Root|Standard)", re.I)
    for m in members:
        if m.get("Name") and not generic.search(m["Name"]):
            return m["Name"]
    return members[0].get("Name") if members else None


def _query():
    with wmi.com_thread():
        return [r for r in wmi.query("SELECT PNPDeviceID,Name,PNPClass,Present,Manufacturer,ConfigManagerErrorCode,"
                                     "Service FROM Win32_PnPEntity", quiet=True)
                if r.get("PNPDeviceID") and r.get("Present")]


def collect(audio_eps=None, programs=None, port_groups=None):
    """→ {"external": [cihaz], "internal": {...}}. audio_eps: audio.endpoints(); programs: kurulu program adları."""
    from . import audio
    rows = _query()
    audio_eps = audio.endpoints() if audio_eps is None else audio_eps
    groups = ports.usb_groups() if port_groups is None else port_groups
    programs = programs or []
    by = {}
    for r in rows:
        c = devprop.get(r["PNPDeviceID"], "container")
        by.setdefault((c or ROOT_CONTAINER).lower(), []).append(r)
    eps_by = {}
    for e in audio_eps:
        eps_by.setdefault((e.get("container") or ROOT_CONTAINER).lower(), []).append(e)
    external = []
    for c, members in by.items():
        if c == ROOT_CONTAINER:
            continue
        members = [m for m in members if m.get("PNPClass") != "AudioEndpoint" or eps_by.get(c)]
        eps = eps_by.get(c, [])
        uinst = _usb_root(members)
        usb = usbinfo.details(uinst) if uinst else None
        if usb is not None:
            usb["_inst"] = uinst
        name = _best_name(members, usb, eps)
        kind = _kind(members, name, eps)
        if kind == "printer" and any(re.search(r"PDF|OneNote|Fax|XPS", m.get("Name") or "") for m in members):
            continue
        insts = [m["PNPDeviceID"] for m in members]
        brand = brands.detect(name, insts, (usb or {}).get("manufacturer"))
        d = {"id": c, "name": name, "kind": kind, "brand": brand, "connection": _connection(members, usb),
             "members": [{"inst": m["PNPDeviceID"], "name": m.get("Name"), "class": m.get("PNPClass"),
                          "problem": m.get("ConfigManagerErrorCode") or 0} for m in members],
             "problem": max((m.get("ConfigManagerErrorCode") or 0) for m in members),
             "audio": eps, "usb": None, "battery": None, "connected": True, "port": None}
        for m in members:
            b = devprop.get(m["PNPDeviceID"], "bt_battery")
            if b is not None and 0 <= b <= 100:
                d["battery"] = b
            if m["PNPDeviceID"].upper().startswith(("BTHENUM\\DEV_", "BTHLE\\DEV_")):
                con = devprop.get(m["PNPDeviceID"], "bt_connected")
                if con is not None:
                    d["connected"] = bool(con) or bool(eps)
        if usb:
            sp = usbinfo.speed_text(usb)
            d["usb"] = {"manufacturer": usb.get("manufacturer"), "product": usb.get("product"),
                        "version": usbinfo.usb_version(usb.get("bcd_usb")), "speed_mbps": sp[0] if sp else None,
                        "speed_name": sp[1] if sp else None, "max_power_ma": usb.get("max_power_ma"),
                        "self_powered": usb.get("self_powered"), "vid": brands.vid_of(uinst),
                        "pid": (re.search(r"PID_([0-9A-F]{4})", uinst, re.I) or [None, None])[1]}
            g = ports.group_for(groups, uinst)
            if g:
                d["port"] = g["usb2"]
                d["behind_hub"] = (g.get("device") or "").upper() != uinst.upper()
        drv = next((m for m in members if m["PNPDeviceID"] == uinst), None) or members[0]
        d["driver"] = {"provider": devprop.get(drv["PNPDeviceID"], "driver_provider"),
                       "version": devprop.get(drv["PNPDeviceID"], "driver_version"),
                       "service": drv.get("Service")}
        d["software"] = brands.software_installed(brand, programs) if brand else None
        external.append(d)
    seen, uniq = set(), []
    for d in external:
        k = (d["kind"], d["name"])
        if k not in seen:
            seen.add(k)
            uniq.append(d)
    external = uniq
    external.sort(key=lambda d: (KIND_ORDER.index(d["kind"]) if d["kind"] in KIND_ORDER else 99, d["name"] or ""))
    return {"external": external, "internal": _internal(by.get(ROOT_CONTAINER, []), eps_by.get(ROOT_CONTAINER, []))}


def _internal(members, eps):
    out = {"keyboard": [], "touchpad": [], "camera": [], "microphone": [], "speaker": [], "bluetooth": [], "wifi": [],
           "ethernet": [], "card_reader": [], "fingerprint": []}
    for m in members:
        n = m.get("Name") or ""
        i = m["PNPDeviceID"].upper()
        cls = m.get("PNPClass")
        item = {"inst": m["PNPDeviceID"], "name": n, "problem": m.get("ConfigManagerErrorCode") or 0,
                "brand": brands.detect(n, [m["PNPDeviceID"]])}
        if cls == "Keyboard" and i.startswith("ACPI\\"):
            out["keyboard"].append(item)
        elif re.search(r"touch ?pad|precision", n, re.I) and cls in ("HIDClass", "Mouse"):
            out["touchpad"].append(item)
        elif cls == "Camera" or (cls == "Image" and i.startswith("USB\\")):
            out["camera"].append(item)
        elif cls == "Bluetooth" and i.startswith(("USB\\", "PCI\\")):
            out["bluetooth"].append(item)
        elif cls == "Net" and i.startswith("PCI\\"):
            out["wifi" if re.search(r"wi-?fi|wireless|802\.11|wlan", n, re.I) else "ethernet"].append(item)
        elif re.search(r"card ?reader|sd host|sdxc|sd/mmc", n, re.I) or cls == "SDHost":
            out["card_reader"].append(item)
        elif cls == "Biometric":
            out["fingerprint"].append(item)
    for e in eps:
        out["speaker" if e["flow"] == "render" else "microphone"].append(e)
    return out
