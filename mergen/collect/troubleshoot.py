"""Çözüm sekmesi: "ne çalışmıyor?" denetimleri (yazıcı, ses, mikrofon, kamera, Bluetooth, USB, Windows Update, uyku, açılış).

Her konu ikiye ayrılır: gather_X() Windows'tan okur (salt okunur, yönetici istemez), check_X(veri) saf işlevdir ve bulgu
listesi döndürür. Bulgu: {id, sev ("crit" | "warn" | "info" | "ok"), title, why, fix, action}; action arayüzde bir düğmedir
(pages/fix.py ACTIONS). Konu: {key, title, sev, findings}."""
import ctypes
import datetime
import os
import re
import subprocess
import time
import winreg
import xml.etree.ElementTree as ET

from ..config import log_error
from ..i18n import is_tr
from . import wmi

SEV_ORDER = {"crit": 0, "warn": 1, "info": 2, "ok": 3}
HKLM, HKCU = winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER
CAM = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore"


def _L(tr, en):
    return tr if is_tr() else en


def finding(fid, sev, title, why="", fix="", action=None):
    return {"id": fid, "sev": sev, "title": title, "why": why, "fix": fix, "action": action}


def topic(key, title, findings):
    fs = sorted(findings, key=lambda f: SEV_ORDER[f["sev"]])
    return {"key": key, "title": title, "sev": fs[0]["sev"] if fs else "ok", "findings": fs}


def reg(hive, path, name, default=None):
    try:
        with winreg.OpenKey(hive, path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return default


def subkeys(hive, path):
    out = []
    try:
        with winreg.OpenKey(hive, path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            for i in range(winreg.QueryInfoKey(k)[0]):
                out.append(winreg.EnumKey(k, i))
    except OSError:
        pass
    return out


def run(args, timeout=15):
    """Salt okunur bir Windows komutu → çıktı metni ("" = başarısız)."""
    exe = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", args[0])
    try:
        p = subprocess.run([exe] + args[1:], capture_output=True, timeout=timeout, creationflags=subprocess.CREATE_NO_WINDOW,
                           stdin=subprocess.DEVNULL)
        return p.stdout.decode("oem", "replace") if p.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired) as e:
        log_error(f"troubleshoot {args[0]}: {e!r}")
        return ""


def events(log, xpath, limit=20):
    """[(yerel ISO zaman, olay no, {alan: değer})], yeniden eskiye; okunamazsa None."""
    import win32evtlog as E
    from .health import NS, _local_iso
    try:
        h = E.EvtQuery(log, E.EvtQueryReverseDirection, xpath)
        raw = E.EvtNext(h, limit) or []
    except Exception:
        return None
    out = []
    for ev in raw:
        try:
            x = ET.fromstring(E.EvtRender(ev, E.EvtRenderEventXml))
        except Exception:
            continue
        s = x.find(NS + "System")
        data = {}
        for i, d in enumerate(x.iter(NS + "Data")):
            data[d.get("Name") or f"param{i + 1}"] = d.text or ""
        for part in x:
            if part.tag.endswith("UserData"):
                for d in part.iter():
                    if d.text and d.text.strip():
                        data[d.tag.split("}")[-1]] = d.text.strip()
        out.append((_local_iso(s.find(NS + "TimeCreated").get("SystemTime")), int(s.find(NS + "EventID").text or 0), data))
    return out


def day(iso):
    if not iso:
        return "—"
    y, m, d = iso[:10].split("-")
    return (f"{d}.{m}.{y}" if is_tr() else iso[:10]) + (" " + iso[11:16] if len(iso) > 11 else "")


def service_findings(svc, names):
    """Gerekli servis kapalı mı? names: {servis: (tr ad, en ad)}; svc: {ad: {"state", "start"}}."""
    out = []
    for n, label in names.items():
        s = svc.get(n)
        if s is None:
            continue
        if s["start"] == "disabled":
            out.append(finding("svc_" + n, "crit", _L(f"{label[0]} servisi kapatılmış", f"{label[1]} service is disabled"),
                               _L(f"Windows'un {n} servisi devre dışı, o yüzden çalışamaz.", f"The {n} service is disabled."),
                               _L("Servisler'de başlangıç türünü Otomatik yapın.", "Set it to Automatic in Services."), "services"))
        elif s["start"] in ("auto", "auto_delayed") and s["state"] != "running":
            out.append(finding("svc_" + n, "crit", _L(f"{label[0]} servisi durmuş", f"{label[1]} service has stopped"),
                               _L("Servis açık olmalıydı ama çalışmıyor.", "It should be running but is not."),
                               _L("Servisi başlatın ya da bilgisayarı yeniden başlatın.", "Start it or restart the PC."), "services"))
    return out


def services(names):
    out = {}
    for n in names:
        s = wmi.first(f"SELECT State, StartMode, DelayedAutoStart FROM Win32_Service WHERE Name='{n}'", quiet=True)
        if s:
            out[n] = {"state": (s.get("State") or "").lower(),
                      "start": {"Auto": "auto", "Manual": "manual", "Disabled": "disabled"}.get(s.get("StartMode"), "")}
    return out


# Aygıt Yöneticisi hata kodu → (tr neden, en neden, tr çözüm, en çözüm)
PNP = {
    10: ("Aygıt başlatılamadı.", "The device cannot start.", "Çıkarıp takın; olmazsa sürücüsünü yeniden kurun.",
         "Unplug and replug; otherwise reinstall its driver."),
    14: ("Bilgisayarın yeniden başlatılmasını bekliyor.", "Waiting for a restart.", "Bilgisayarı yeniden başlatın.", "Restart the PC."),
    22: ("Aygıt Yöneticisi'nden kapatılmış.", "Disabled in Device Manager.", "Aygıt Yöneticisi'nde Etkinleştir deyin.",
         "Enable it in Device Manager."),
    24: ("Aygıt yok ya da düzgün çalışmıyor.", "Not present or not working.", "Bağlantısını denetleyin.", "Check its connection."),
    28: ("Sürücüsü kurulu değil.", "No driver installed.", "Aygıtlar sekmesinden sürücü bağlantısına bakın.",
         "See the driver links in Devices."),
    31: ("Windows sürücüsünü yükleyemiyor.", "Windows cannot load its driver.", "Sürücüyü yeniden kurun.", "Reinstall the driver."),
    43: ("Aygıt sorun bildirdiği için Windows onu durdurdu.", "Windows stopped it because it reported problems.",
         "Çıkarıp başka girişe takın; sürerse aygıt ya da kablo arızalı olabilir.",
         "Try another port; if it persists the device or cable may be faulty."),
    45: ("Şu an bağlı değil.", "Not connected.", "", ""),
    52: ("Sürücünün imzası doğrulanamadı.", "The driver signature could not be verified.", "İmzalı, güncel sürücü kurun.",
         "Install a signed, current driver."),
}


def pnp_findings(rows, prefix):
    out = []
    for r in rows:
        code = r.get("ConfigManagerErrorCode") or 0
        if not code or code == 45:
            continue
        p = PNP.get(code) or (f"Aygıt Yöneticisi hata kodu {code}.", f"Device Manager code {code}.",
                              "Sürücüsünü yeniden kurun.", "Reinstall its driver.")
        name = r.get("Name") or r.get("DeviceID") or "?"
        out.append(finding(f"{prefix}_{code}", "crit", f"{name}: " + _L(f"sorun var (kod {code})", f"problem (code {code})"),
                           _L(p[0], p[1]), _L(p[2], p[3]), "devices"))
    return out


# ------------------------------------------------------------------------------------------------ yazıcı
PRN_ERR = {3: ("Kâğıt az", "Low paper"), 4: ("Kâğıt yok", "No paper"), 5: ("Toner / mürekkep az", "Low toner"),
           6: ("Toner / mürekkep bitti", "No toner"), 7: ("Kapağı açık", "Door open"), 8: ("Kâğıt sıkıştı", "Paper jam"),
           10: ("Servis istiyor", "Service requested"), 11: ("Çıkış tepsisi dolu", "Output bin full")}
VIRTUAL = re.compile(r"pdf|xps|onenote|fax|faks|send to|anydesk", re.I)


def gather_printer():
    return {"svc": services(["Spooler"]),
            "printers": wmi.query("SELECT Name, Default, WorkOffline, PrinterStatus, PrinterState, DetectedErrorState, PortName "
                                  "FROM Win32_Printer"),
            "jobs": wmi.query("SELECT Name, Document, JobStatus, StatusMask, TimeSubmitted FROM Win32_PrintJob", quiet=True)}


def check_printer(d):
    out = service_findings(d["svc"], {"Spooler": ("Yazdırma", "Print Spooler")})
    real = [p for p in d["printers"] if not VIRTUAL.search(p["Name"] or "")]
    if not real:
        out.append(finding("none", "info", _L("Kurulu yazıcı yok", "No printer installed"),
                           fix=_L("Yazıcınız varsa Ayarlar'dan ekleyin.", "Add your printer in Settings."), action="set_printers"))
        return out
    dead = 0
    for p in real:
        n = p["Name"]
        off = p.get("WorkOffline") or (p.get("PrinterState") or 0) & 0x80 or p.get("PrinterStatus") == 7
        err = PRN_ERR.get(p.get("DetectedErrorState"))
        paused = (p.get("PrinterState") or 0) & 1
        if off:
            dead += 1
            wsd = (p.get("PortName") or "").upper().startswith("WSD")
            out.append(finding("offline", "warn" if p.get("Default") else "info", _L(f"{n} çevrimdışı", f"{n} is offline"),
                               _L("Yazıcı kapalı ya da bilgisayarla aynı ağda değil.", "It is off or not on the same network.")
                               + (_L(" Bağlantısı adresi sık değişebilen WSD türünde.", " It uses a WSD port, which often loses its address.")
                                  if wsd else ""),
                               _L("Açık ve aynı Wi-Fi'de olduğuna bakın. Sürerse yazıcıyı kaldırıp IP adresiyle yeniden ekleyin.",
                                  "Check it is on and on the same Wi-Fi. Otherwise remove it and add it again by IP address."),
                               "set_printers"))
        elif err:
            out.append(finding("err", "warn", f"{n}: " + _L(*err), fix=_L("Yazıcının kendisine bakın.", "Check the printer itself.")))
        if paused:
            out.append(finding("paused", "warn", _L(f"{n} duraklatılmış", f"{n} is paused"),
                               fix=_L("Kuyruğu açıp Yazdırmayı Duraklat işaretini kaldırın.", "Open its queue and resume printing."),
                               action="set_printers"))
    bad = [j for j in d["jobs"] if (j.get("StatusMask") or 0) & 0x2 or re.search("error|hata", j.get("JobStatus") or "", re.I)]
    if d["jobs"]:
        n = len(d["jobs"])
        out.append(finding("jobs", "warn" if bad or dead else "info", _L(f"Kuyrukta {n} belge bekliyor", f"{n} document(s) in the queue"),
                           ", ".join((j.get("Document") or "?")[:50] for j in d["jobs"][:4]),
                           _L("Takılan belge arkasındakileri de bekletir. Kuyruğu temizleyip yeniden yazdırın.",
                              "A stuck document blocks the rest. Clear the queue and print again.") if bad or dead else "",
                           "clear_queue" if bad or dead else None))
    if not any(p.get("Default") for p in d["printers"]):
        out.append(finding("nodef", "info", _L("Varsayılan yazıcı seçili değil", "No default printer"), action="set_printers"))
    return out or [finding("ok", "ok", _L(f"{len(real)} yazıcı hazır", f"{len(real)} printer(s) ready"))]


# ------------------------------------------------------------------------------------------------ ses / mikrofon / kamera
def consent(cap):
    """Windows gizlilik izni + o aygıtı kullanan programlar: {"user", "machine", "desktop", "apps": [{name, start, stop, now}]}."""
    base = CAM + "\\" + cap
    d = {"user": reg(HKCU, base, "Value"), "machine": reg(HKLM, base, "Value"),
         "desktop": reg(HKCU, base + r"\NonPackaged", "Value"), "apps": []}
    for sub, pre in [(base, "")] + [(base + r"\NonPackaged", "np")]:
        for k in subkeys(HKCU, sub):
            if k == "NonPackaged":
                continue
            st, en = reg(HKCU, f"{sub}\\{k}", "LastUsedTimeStart", 0), reg(HKCU, f"{sub}\\{k}", "LastUsedTimeStop", 0)
            if not st:
                continue
            path = k.replace("#", "\\") if pre else ""
            name = os.path.basename(path) if pre else re.sub(r"^[^.]*\.", "", k.split("_")[0]) or k
            d["apps"].append({"name": name, "path": path, "start": filetime(st), "stop": filetime(en) if en else "",
                              "now": not en})
    d["apps"].sort(key=lambda a: a["start"], reverse=True)
    return d


def filetime(v):
    try:
        return datetime.datetime.fromtimestamp(v / 1e7 - 11644473600).isoformat(timespec="seconds")
    except (OSError, ValueError, OverflowError, TypeError):
        return ""


def consent_findings(c, tr, en, action):
    if "Deny" in (c["machine"], c["user"]):
        return [finding("denied", "crit", _L(f"{tr} izni kapalı", f"{en} access is off"),
                        _L("Windows gizlilik ayarı bütün programları engelliyor.", "A Windows privacy setting blocks every app."),
                        _L("Ayarlar'da izni açın.", "Turn it on in Settings."), action)]
    if c["desktop"] == "Deny":
        return [finding("denied_desktop", "warn", _L(f"Masaüstü programlarının {tr.lower()} izni kapalı", f"{en} is off for desktop apps"),
                        _L("Tarayıcı, Discord, Zoom gibi programlar kullanamaz.", "Browsers, Discord, Zoom and so on cannot use it."),
                        _L("Ayarlar'da masaüstü uygulamalarına izin verin.", "Allow desktop apps in Settings."), action)]
    return []


def gather_audio():
    from . import audio
    return {"svc": services(["Audiosrv", "AudioEndpointBuilder"]), "eps": audio.endpoints(),
            "pnp": wmi.query("SELECT Name, ConfigManagerErrorCode FROM Win32_PnPEntity WHERE PNPClass='MEDIA' AND "
                             "ConfigManagerErrorCode<>0"), "mic": consent("microphone")}


def _volume(e, what):
    n = e.get("name") or "?"
    if e.get("mute"):
        return [finding("mute", "warn", _L(f"{n} sessize alınmış", f"{n} is muted"),
                        fix=_L("Ses ayarından sessizi kaldırın.", "Unmute it in sound settings."), action="set_sound")]
    v = e.get("volume")
    if v is not None and v < 0.06:
        return [finding("low", "warn", _L(f"{n} düzeyi %{v * 100:.0f}", f"{n} level is {v * 100:.0f}%"),
                        fix=_L(f"{what[0]} düzeyini yükseltin.", f"Raise the {what[1]} level."), action="set_sound")]
    return []


def check_sound(d):
    out = service_findings(d["svc"], {"Audiosrv": ("Windows ses", "Windows Audio"),
                                      "AudioEndpointBuilder": ("Ses uç noktası", "Audio endpoint")})
    out += pnp_findings(d["pnp"], "snd")
    eps = [e for e in d["eps"] if e["flow"] == "render"]
    cur = next((e for e in eps if e["default"]), None)
    if not eps:
        out.append(finding("none", "crit", _L("Ses çıkışı yok", "No sound output"),
                           _L("Hoparlör ya da kulaklık takılı görünmüyor, ya da kapatılmış.", "Nothing is plugged in, or it is disabled."),
                           _L("Kabloyu denetleyin, Ayarlar'da kapalı aygıtlara bakın.", "Check the cable and disabled devices."),
                           "set_sound"))
    elif cur:
        out += _volume(cur, ("Ses", "volume"))
        if cur.get("form_factor") == "display" and len(eps) > 1:
            out.append(finding("display", "info", _L(f"Ses ekrana gidiyor: {cur.get('name')}", f"Sound goes to the display: {cur.get('name')}"),
                               _L("Ekranın hoparlörü yoksa ses duyulmaz.", "If it has no speakers you hear nothing."),
                               _L("Doğru çıkışı seçin.", "Pick the right output."), "set_sound"))
    return out or [finding("ok", "ok", _L(f"Ses çıkışı çalışır durumda: {cur['name'] if cur else ''}",
                                          f"Sound output looks fine: {cur['name'] if cur else ''}"))]


def check_mic(d):
    out = consent_findings(d["mic"], "Mikrofon", "Microphone", "set_mic")
    eps = [e for e in d["eps"] if e["flow"] == "capture"]
    cur = next((e for e in eps if e["default"]), None)
    if not eps:
        out.append(finding("none", "warn", _L("Mikrofon yok", "No microphone"),
                           _L("Takılı değil ya da kapatılmış.", "Not plugged in or disabled."), "", "set_sound"))
    elif cur:
        out += _volume(cur, ("Mikrofon", "microphone"))
    now = [a["name"] for a in d["mic"]["apps"] if a["now"]]
    if now:
        out.append(finding("now", "info", _L("Şu an mikrofonu kullanan: ", "Using the microphone now: ") + ", ".join(now[:5])))
    return out or [finding("ok", "ok", _L(f"Mikrofon çalışır durumda: {cur['name'] if cur else ''}",
                                          f"Microphone looks fine: {cur['name'] if cur else ''}"))]


def gather_camera():
    return {"pnp": wmi.query("SELECT Name, ConfigManagerErrorCode FROM Win32_PnPEntity WHERE PNPClass='Camera' OR "
                             "(PNPClass='Image' AND Service='usbvideo')"),
            "cam": consent("webcam"), "svc": services(["FrameServer"])}


def check_camera(d):
    out = consent_findings(d["cam"], "Kamera", "Camera", "set_camera") + pnp_findings(d["pnp"], "cam")
    out += [f for f in service_findings(d["svc"], {"FrameServer": ("Windows kamera", "Windows camera")}) if f["sev"] == "crit"]
    if not d["pnp"]:
        out.append(finding("none", "warn", _L("Windows kamera görmüyor", "Windows sees no camera"),
                           _L("Dizüstülerde kamera çoğu zaman bir Fn tuşuyla ya da yandaki anahtarla tamamen kapatılır.",
                              "Laptops often switch the camera off with an Fn key or a side switch."),
                           _L("Fn + kamera simgeli tuşu deneyin; USB kameraysa başka girişe takın.",
                              "Try Fn + the camera key; for a USB camera try another port."), "devices"))
    now = [a["name"] for a in d["cam"]["apps"] if a["now"]]
    if now:
        out.append(finding("now", "info", _L("Şu an kamerayı kullanan: ", "Using the camera now: ") + ", ".join(now[:5]),
                           _L("Kamera bir programdayken öbürleri açamayabilir.", "Other apps may not be able to open it.")))
    return out or [finding("ok", "ok", _L("Kamera hazır: ", "Camera ready: ") + ", ".join(p["Name"] for p in d["pnp"][:2]))]


# ------------------------------------------------------------------------------------------------ Bluetooth
def radio_on():
    """Bluetooth radyosu açık mı? (True / False / None = bilinmiyor)"""
    try:
        dll = ctypes.WinDLL("bthprops.cpl")
        k32 = ctypes.WinDLL("kernel32")
        f = dll.BluetoothFindFirstRadio
        f.restype = ctypes.c_void_p
        f.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        size = (ctypes.c_uint32 * 1)(4)
        radio = ctypes.c_void_p()
        h = f(size, ctypes.byref(radio))
        if not h:
            return False
        dll.BluetoothFindRadioClose.argtypes = [ctypes.c_void_p]
        dll.BluetoothFindRadioClose(h)
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        k32.CloseHandle(radio)
        return True
    except (OSError, AttributeError):
        return None


def gather_bluetooth():
    return {"pnp": wmi.query("SELECT Name, DeviceID, ConfigManagerErrorCode FROM Win32_PnPEntity WHERE PNPClass='Bluetooth'"),
            "svc": services(["bthserv"]), "on": radio_on()}


def check_bluetooth(d):
    hw = [p for p in d["pnp"] if not (p.get("DeviceID") or "").upper().startswith("BTH")]
    if not hw:
        return [finding("none", "info", _L("Bluetooth donanımı görünmüyor", "No Bluetooth hardware"),
                        _L("Bilgisayarda yok, ya da uçak kipi / Fn tuşuyla kapalı.", "Not fitted, or off by airplane mode / Fn key."),
                        "", "set_bt")]
    out = pnp_findings(hw, "bt") + [f for f in service_findings(d["svc"], {"bthserv": ("Bluetooth", "Bluetooth")})
                                    if d["svc"].get("bthserv", {}).get("start") == "disabled"]
    if not out and d["on"] is False:
        out.append(finding("off", "warn", _L("Bluetooth kapalı", "Bluetooth is off"),
                           fix=_L("Ayarlar'dan ya da hızlı ayarlardan açın.", "Turn it on in Settings."), action="set_bt"))
    return out or [finding("ok", "ok", _L("Bluetooth açık", "Bluetooth is on"))]


# ------------------------------------------------------------------------------------------------ USB ve aygıtlar
def gather_usb():
    return {"pnp": wmi.query("SELECT Name, DeviceID, PNPClass, ConfigManagerErrorCode FROM Win32_PnPEntity WHERE "
                             "ConfigManagerErrorCode<>0"),
            "events": events("System", "*[System[Provider[@Name='Microsoft-Windows-Kernel-PnP'] and (EventID=219 or EventID=411) "
                                       "and TimeCreated[timediff(@SystemTime) <= 604800000]]]", 50) or []}


def check_usb(d):
    out = pnp_findings(d["pnp"], "dev")
    n = len(d["events"])
    if n >= 5 and not out:
        ids = [e[2].get("DriverName") or e[2].get("DeviceInstanceId") or "" for e in d["events"]]
        top = max(set(ids), key=ids.count)
        out.append(finding("flaky", "info", _L(f"Son 7 günde {n} kez bir aygıt düzgün başlamadı", f"Devices failed to start {n} times in 7 days"),
                           top.split("\\")[-1][:80] or "", _L("Bir USB aygıtı takılıp kopuyorsa kabloyu ve girişi değiştirin.",
                                                            "If a USB device drops, try another cable or port."), "devices"))
    return out or [finding("ok", "ok", _L("Bütün aygıtlar çalışıyor", "All devices are working"))]


# ------------------------------------------------------------------------------------------------ Windows Update
def gather_update():
    import psutil
    d = {"svc": services(["wuauserv", "BITS", "CryptSvc"]), "history": [], "reboot": False, "paused": None, "noauto": False,
         "free": None}
    from .doctor import _reboot_pending
    d["reboot"] = bool(_reboot_pending())
    d["paused"] = reg(HKLM, r"SOFTWARE\Microsoft\WindowsUpdate\UX\Settings", "PauseUpdatesExpiryTime")
    d["noauto"] = reg(HKLM, r"SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU", "NoAutoUpdate") == 1
    try:
        d["free"] = psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\").free
    except OSError:
        pass
    with wmi.com_thread():
        d["history"] = _wu_history()
    return d


def _wu_history(n=150):
    try:
        import win32com.client
        s = win32com.client.Dispatch("Microsoft.Update.Session").CreateUpdateSearcher()
        total = s.GetTotalHistoryCount()
        h = s.QueryHistory(0, min(n, total)) if total else None
        out = []
        for i in range(h.Count if h else 0):
            x = h.Item(i)
            out.append({"time": x.Date.strftime("%Y-%m-%dT%H:%M:%S"), "result": x.ResultCode, "code": x.HResult & 0xFFFFFFFF,
                        "title": x.Title or "", "op": x.Operation})
        del h, s
        return out
    except Exception as e:
        log_error(f"wu history: {e!r}")
        return []


STORE = re.compile(r"^9[A-Z0-9]{10,12}-")


def check_update(d, today=None):
    today = today or datetime.datetime.now()
    out = []
    for n, s in d["svc"].items():
        if s["start"] == "disabled":
            out.append(finding("svc_" + n, "crit", _L(f"Güncelleme servisi kapalı: {n}", f"Update service disabled: {n}"),
                               _L("Bu servis kapalıyken Windows güncellenemez.", "Windows cannot update while it is off."),
                               _L("Servisler'de Elle / Otomatik yapın.", "Set it to Manual / Automatic."), "services"))
    if d["noauto"]:
        out.append(finding("policy", "warn", _L("Otomatik güncelleme bir kuralla kapatılmış", "Automatic updates are disabled by policy"),
                           fix=_L("Windows ayarları › Güncellemeler'den geri açılabilir.", "Can be restored in Windows tweaks › Updates."),
                           action="tweak_updates"))
    if d["paused"]:
        try:
            end = datetime.datetime.strptime(d["paused"][:10], "%Y-%m-%d")
            if end > today:
                out.append(finding("paused", "info", _L(f"Güncellemeler {end:%d.%m.%Y} tarihine kadar duraklatılmış",
                                                        f"Updates are paused until {end:%Y-%m-%d}"), action="set_update"))
        except ValueError:
            pass
    if d["free"] is not None and d["free"] < 10 * 1024 ** 3:
        out.append(finding("space", "warn", _L("Windows diskinde 10 GB'tan az yer var", "Less than 10 GB free on the Windows drive"),
                           _L("Büyük güncellemeler yer olmadığı için kurulamaz.", "Large updates need room."),
                           _L("Temizlik sekmesinden yer açın.", "Free space in Clean-up."), "cleanup"))
    if d["reboot"]:
        out.append(finding("reboot", "info", _L("Yeniden başlatma bekleniyor", "A restart is pending"),
                           _L("Kurulan güncelleme yeniden başlatınca tamamlanır.", "Updates finish after a restart.")))
    ok = {h["title"] for h in d["history"] if h["result"] in (2, 3)}
    since = (today - datetime.timedelta(days=60)).isoformat()
    bad = {}
    for h in d["history"]:
        if h["result"] == 4 and h["time"] >= since and h["title"] not in ok and not STORE.match(h["title"]):
            bad.setdefault(h["title"], h)
    from .errcodes import explain
    for h in list(bad.values())[:4]:
        e = explain(f"0x{h['code']:08X}")
        out.append(finding("fail", "warn", _L("Kurulamadı: ", "Failed: ") + h["title"][:90],
                           f"0x{h['code']:08X}" + (f": {e[0]['text']}" if e else ""),
                           (e[0]["fix"] if e and e[0]["fix"] else _L("Yeniden deneyin; sürerse Windows ayarları › Özellikler'deki "
                            "güncelleme sıfırlamayı kullanın.", "Retry; otherwise use the update reset in Windows tweaks › Features.")),
                           "set_update"))
    q = [h for h in d["history"] if h["result"] in (2, 3) and re.search(r"cumulative|toplu|\.NET|servicing", h["title"], re.I)]
    if q:
        age = (today - datetime.datetime.fromisoformat(q[0]["time"])).days
        if age > 60:
            out.append(finding("old", "warn", _L(f"Son Windows güncellemesi {age} gün önce", f"Last Windows update was {age} days ago"),
                               fix=_L("Güncelleştirmeleri denetleyin.", "Check for updates."), action="set_update"))
    return out or [finding("ok", "ok", _L("Windows Update düzgün", "Windows Update is fine"))]


# ------------------------------------------------------------------------------------------------ uyku
def gather_sleep():
    wakes = events("System", "*[System[Provider[@Name='Microsoft-Windows-Power-Troubleshooter'] and EventID=1]]", 12) or []
    armed = [x.strip() for x in run(["powercfg.exe", "/devicequery", "wake_armed"]).splitlines() if x.strip()]
    if len(armed) == 1 and armed[0].upper() in ("NONE", "YOK"):
        armed = []
    return {"wakes": wakes, "armed": armed}


def check_sleep(d):
    out = []
    night = []
    for when, _i, x in d["wakes"]:
        src = x.get("WakeSourceText") or ""
        if when and 1 <= int(when[11:13]) < 6:
            night.append((when, src))
    if len(night) >= 2:
        src = next((s for _w, s in night if s), "")
        out.append(finding("night", "warn", _L(f"Bilgisayar gece {len(night)} kez uyanmış", f"The PC woke {len(night)} times at night"),
                           _L("Son: ", "Latest: ") + f"{day(night[0][0])}" + (f" · {src}" if src else ""),
                           _L("Uyandırabilen aygıtları kapatın (Aygıt Yöneticisi › Güç Yönetimi).",
                              "Turn off wake for devices (Device Manager › Power Management)."), "devmgmt"))
    if d["wakes"]:
        when, _i, x = d["wakes"][0]
        out.append(finding("last", "info", _L(f"Son uyanma: {day(when)}", f"Last wake: {day(when)}"),
                           x.get("WakeSourceText") or _L("Uyandıran bilinmiyor (güç düğmesi ya da kapak olabilir).",
                                                         "Source unknown (power button or lid).")))
    if d["armed"]:
        out.append(finding("armed", "info", _L(f"{len(d['armed'])} aygıt bilgisayarı uyandırabilir", f"{len(d['armed'])} devices may wake the PC"),
                           ", ".join(d["armed"][:6])))
    return out or [finding("ok", "ok", _L("Uyku sorunu görünmüyor", "No sleep problems"))]


# ------------------------------------------------------------------------------------------------ açılış
def gather_boot():
    import psutil
    from . import startup
    ev = events("System", "*[System[Provider[@Name='Microsoft-Windows-Kernel-Boot'] and EventID=27]]", 60) or []
    rows = startup.collect()
    return {"boots": ev, "uptime": time.time() - psutil.boot_time(),
            "startup": [r for r in rows if r.get("enabled") and r.get("source") != "service"],
            "fast": reg(HKLM, r"SYSTEM\CurrentControlSet\Control\Session Manager\Power", "HiberbootEnabled"),
            "hdd": _system_on_hdd()}


def _system_on_hdd():
    rows = wmi.query("SELECT MediaType, DeviceId FROM MSFT_PhysicalDisk", "root\\Microsoft\\Windows\\Storage", quiet=True)
    part = wmi.query("SELECT DiskNumber FROM MSFT_Partition WHERE IsBoot=TRUE", "root\\Microsoft\\Windows\\Storage", quiet=True)
    if not part and len(rows) == 1:
        return rows[0].get("MediaType") == 3
    num = str(part[0]["DiskNumber"]) if part else None
    return any(r.get("MediaType") == 3 and str(r.get("DeviceId")) == num for r in rows)


def check_boot(d):
    out = []
    if d["hdd"]:
        out.append(finding("hdd", "warn", _L("Windows mekanik diskte", "Windows is on a hard disk"),
                           _L("Açılışın yavaş olmasının en büyük nedeni.", "The main reason for slow starts."),
                           _L("SSD'ye geçmek en büyük hızlanmayı sağlar.", "Moving to an SSD helps the most."), "upgrade"))
    n = len(d["startup"])
    if n > 15:
        out.append(finding("startup", "warn", _L(f"Açılışta {n} program başlıyor", f"{n} programs start with Windows"),
                           ", ".join(str(r.get("name") or "") for r in d["startup"][:8]),
                           _L("Gerekmeyenleri kapatın; silinmez, geri açılır.", "Turn off what you do not need."), "startup"))
    full = next((e for e in d["boots"] if e[2].get("BootType", "").strip() in ("0", "0x0")), None)
    if full:
        days = (datetime.datetime.now() - datetime.datetime.fromisoformat(full[0])).days
        if days >= 14:
            out.append(finding("full", "warn" if days > 30 else "info", _L(f"Windows {days} gündür baştan başlatılmadı", f"No full restart for {days} days"),
                               _L("Kapat deyince Windows hızlı başlatma için hafızasını saklar; küçük hatalar birikir.",
                                  "Shut down keeps the system state for fast startup, so small faults pile up."),
                               _L("Başlat › Güç › Yeniden başlat deyin (Kapat değil).", "Use Restart, not Shut down.")))
    return out or [finding("ok", "ok", _L("Açılışı yavaşlatan bir şey görünmüyor", "Nothing slows the start-up"))]


TOPICS = [("printer", ("Yazıcı", "Printer"), gather_printer, check_printer),
          ("sound", ("Ses", "Sound"), gather_audio, check_sound),
          ("mic", ("Mikrofon", "Microphone"), gather_audio, check_mic),
          ("camera", ("Kamera", "Camera"), gather_camera, check_camera),
          ("bluetooth", ("Bluetooth", "Bluetooth"), gather_bluetooth, check_bluetooth),
          ("usb", ("USB ve diğer aygıtlar", "USB and other devices"), gather_usb, check_usb),
          ("update", ("Windows Update", "Windows Update"), gather_update, check_update),
          ("sleep", ("Uyku ve uyanma", "Sleep and wake"), gather_sleep, check_sleep),
          ("boot", ("Yavaş açılış", "Slow start-up"), gather_boot, check_boot)]
KEYS = [x[0] for x in TOPICS]


def run_topics(table, only=None, progress=None):
    out, cache = [], {}
    for key, name, gather, check in table:
        if only and key != only:
            continue
        if progress:
            progress(_L(*name) + "…")
        try:
            if gather not in cache:
                cache[gather] = gather()
            fs = check(cache[gather])
        except Exception as e:
            log_error(f"troubleshoot {key}: {e!r}")
            fs = [finding("fail", "info", _L("Okunamadı", "Could not be read"), str(e))]
        out.append(topic(key, _L(*name), fs))
    return out


def topics(only=None, progress=None):
    return run_topics(TOPICS, only, progress)
