"""Aygıt sürücüleri: Win32_PnPSignedDriver (sürüm, tarih, sağlayıcı, .inf, imza) + Win32_PnPEntity (sorun kodu,
servis) + kayıt defteri (servisin .sys yolu, .inf'in DriverStore klasörü). Win32_SystemDriver 7+ sn sürdüğü için
.sys yolu doğrudan Services\\<ad>\\ImagePath'ten okunur."""
import ctypes
import os
import re
import winreg
from urllib.parse import quote

from . import wmi
from .services import service_exe

# Aygıt Yöneticisi sorun kodları (CM_PROB_*) — en sık görülenler; diğerleri "Kod N" olarak gösterilir
PROBLEMS = {1: "prob_1", 3: "prob_3", 10: "prob_10", 12: "prob_12", 14: "prob_14", 18: "prob_18", 19: "prob_19",
            21: "prob_21", 22: "prob_22", 24: "prob_24", 28: "prob_28", 31: "prob_31", 32: "prob_32",
            37: "prob_37", 39: "prob_39", 41: "prob_41", 43: "prob_43", 45: "prob_45", 52: "prob_52"}
SYSROOT = os.environ.get("SystemRoot", r"C:\Windows")


def _reg(path, name=""):
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def driver_store(inf):
    """oemNN.inf -> DriverStore\\FileRepository\\<paket> klasörü (yoksa None)."""
    if not inf:
        return None
    v = _reg(r"SYSTEM\DriverDatabase\DriverInfFiles" + "\\" + inf)
    if isinstance(v, list) and v:
        v = v[-1]
    if not v:
        return None
    p = os.path.join(SYSROOT, "System32", "DriverStore", "FileRepository", str(v))
    return p if os.path.isdir(p) else None


def collect():
    signed = {}
    for r in wmi.query("SELECT DeviceID,DeviceName,DeviceClass,DriverProviderName,DriverVersion,DriverDate,"
                       "InfName,IsSigned,Signer,Manufacturer FROM Win32_PnPSignedDriver"):
        if r.get("DeviceID"):
            signed[r["DeviceID"].upper()] = r
    rows = []
    sys_cache = {}
    for e in wmi.query("SELECT DeviceID,Name,PNPClass,ClassGuid,Service,ConfigManagerErrorCode,Present,Manufacturer,"
                       "HardwareID,Status FROM Win32_PnPEntity"):
        dev = e.get("DeviceID") or ""
        key = dev.upper()
        s = signed.get(key, {})
        svc = e.get("Service") or None
        sys_path = None
        if svc:
            if svc not in sys_cache:
                sys_cache[svc] = service_exe(_reg(r"SYSTEM\CurrentControlSet\Services" + "\\" + svc, "ImagePath"))
            sys_path = sys_cache[svc]
        inf = s.get("InfName")
        code = e.get("ConfigManagerErrorCode") or 0
        rows.append({
            "id": "dev:" + dev, "device": e.get("Name") or s.get("DeviceName") or dev,
            "class": e.get("PNPClass") or s.get("DeviceClass"),
            "provider": s.get("DriverProviderName"), "manufacturer": e.get("Manufacturer") or s.get("Manufacturer"),
            "version": s.get("DriverVersion"), "date": _date(s.get("DriverDate")),
            "inf": inf, "inf_path": os.path.join(SYSROOT, "INF", inf) if inf else None,
            "store": driver_store(inf) if inf and inf.lower().startswith("oem") else None,
            "service": svc, "sys": sys_path, "signed": s.get("IsSigned"), "signer": s.get("Signer"),
            "problem": code, "problem_key": PROBLEMS.get(code) if code else None, "device_id": dev,
            "present": e.get("Present") is not False, "class_guid": e.get("ClassGuid"),
            "class_name": class_description(e.get("ClassGuid")) or e.get("PNPClass") or s.get("DeviceClass"),
            "hwids": [str(x) for x in (e.get("HardwareID") or [])],
            "no_driver": code == 28 or (not inf and not svc and code != 0),
        })
    return rows


def _date(v):
    d = wmi.cim_date(v)
    return d.date().isoformat() if d else None


_class_cache = {}


def class_description(guid):
    """Aygıt Yöneticisi'nin Windows diline göre sınıf adı ("Görüntü bağdaştırıcıları") — SetupDiGetClassDescriptionW."""
    if not guid:
        return None
    if guid in _class_cache:
        return _class_cache[guid]
    name = None
    try:
        g = (ctypes.c_byte * 16)()
        if ctypes.windll.ole32.CLSIDFromString(ctypes.c_wchar_p(guid), g) == 0:
            buf = ctypes.create_unicode_buffer(256)
            if ctypes.windll.setupapi.SetupDiGetClassDescriptionW(g, buf, 256, None):
                name = buf.value or None
    except OSError:
        pass
    _class_cache[guid] = name
    return name


CATALOG = "https://www.catalog.update.microsoft.com/Search.aspx?q="


def vendor_id(ids):
    for h in ids:
        m = re.search(r"(?:VEN|VID)_([0-9A-F]{4})", str(h), re.I)
        if m:
            return m.group(1).upper()
    return None


def catalog_query(ids):
    """Microsoft Update Kataloğu'nda aranacak en kısa kimlik: PCI\\VEN_x&DEV_y, USB\\VID_x&PID_y, ACPI\\INT3472…"""
    for h in ids:
        h = str(h)
        m = re.match(r"HDAUDIO\\FUNC_\d+&(VEN_[0-9A-F]{4}&DEV_[0-9A-F]{4})", h, re.I)
        if m:
            return "HDAUDIO\\FUNC_01&" + m.group(1)
        m = re.match(r"([A-Z0-9]+)\\((?:VEN|VID)_[0-9A-F]{4}&(?:DEV|PID)_[0-9A-F]{4})", h, re.I)
        if m:
            return m.group(1) + "\\" + m.group(2)
    return str(ids[0]) if ids else None


def brand_of(row):
    """Aygıtın markası: önce PCI VEN_ / USB VID_ kimliği (yonga üreticisi), sonra ad. Windows'un genel sürücüleri
    ("Microsoft" üreticili HID aygıtları) adla Microsoft'a eşlenmez."""
    from . import brands
    ids = row.get("hwids") or [row.get("device_id") or ""]
    vid = vendor_id(ids)
    if vid in brands.IDS:
        return brands.IDS[vid]
    k = brands.detect(name=row.get("device"))
    return None if k == "microsoft" else k


def links(row, oem=None, oem_key=None):
    """Sürücü bulma bağlantıları: [(etiket anahtarı, biçim değerleri, URL)]. Hiçbiri otomatik açılmaz / indirilmez.
    1) yonga / aygıt üreticisinin kendi sürücü sayfası (sınıfa ya da ürün adına göre), 2) bilgisayar üreticisinin
    destek sayfası (dizüstüde ses / dokunmatik yüzey / yonga seti sürücüleri çoğunlukla oradan), 3) Microsoft Update
    Kataloğu (donanım kimliğiyle)."""
    from . import brands
    ids = row.get("hwids") or [row.get("device_id") or ""]
    out = []
    key = brand_of(row)
    info = brands.info(key) if key else None
    if info and (info["url"] or (key, row.get("class")) in brands.BY_CLASS or key in brands.SEARCH):
        out.append(("drv_link_vendor", {"v": info["name"]}, brands.driver_url(key, row.get("device"), row.get("class"))))
    if oem:
        oi = brands.info(oem_key) if oem_key else None
        url = brands.driver_url(oem_key) if oi and oi["url"] else brands.search_url(f"{oem} {row.get('device') or ''}")
        if not out or url != out[0][2]:
            out.append(("drv_link_oem", {"v": oi["name"] if oi and oi["url"] else oem}, url))
    q = catalog_query(ids)
    if q:
        out.append(("drv_link_catalog", {}, CATALOG + quote(q)))
    return out
