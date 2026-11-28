"""Aygıt özellikleri (Aygıt Yöneticisi › Ayrıntılar): CfgMgr32 CM_Get_DevNode_PropertyW. Yönetici istemez.

get(instance_id, KEY) -> str | int | bool | datetime | [str] | None"""
import ctypes
import datetime
import uuid
from ctypes import wintypes

_cm = ctypes.WinDLL("cfgmgr32")


class DEVPROPKEY(ctypes.Structure):
    _fields_ = [("fmtid", ctypes.c_byte * 16), ("pid", wintypes.ULONG)]


def _key(guid, pid):
    k = DEVPROPKEY()
    ctypes.memmove(k.fmtid, uuid.UUID(guid).bytes_le, 16)
    k.pid = pid
    return k


_DEV = "a45c254e-df1c-4efd-8020-67d146a850e0"
_REL = "4340a6c5-93fa-4706-972c-7b648008a5a7"
_DRV = "a8b865dd-2e3d-4094-ad97-e593a70c75d6"
_DATES = "83da6326-97a6-4088-9453-a1923f573b29"
_PCI = "3ab22e31-8264-4b4e-9af5-a8d2d8e33e62"
KEYS = {
    "desc": (_DEV, 2), "service": (_DEV, 6), "class": (_DEV, 9), "manufacturer": (_DEV, 13),
    "friendly": (_DEV, 14), "location": (_DEV, 15), "address": (_DEV, 30), "removal": (_DEV, 33),
    "location_paths": (_DEV, 37),
    "bus_desc": ("540b947e-8b40-45bc-a8a2-6a0b894cbda2", 4),
    "parent": (_REL, 8), "children": (_REL, 9),
    "driver_date": (_DRV, 2), "driver_version": (_DRV, 3), "driver_provider": (_DRV, 9),
    "install_date": (_DATES, 100), "first_install": (_DATES, 101), "last_arrival": (_DATES, 102),
    "link_speed": (_PCI, 9), "link_width": (_PCI, 10), "max_link_speed": (_PCI, 11), "max_link_width": (_PCI, 12),
}
_cm.CM_Locate_DevNodeW.argtypes = [ctypes.POINTER(wintypes.DWORD), wintypes.LPCWSTR, wintypes.ULONG]
_cm.CM_Get_DevNode_PropertyW.argtypes = [wintypes.DWORD, ctypes.POINTER(DEVPROPKEY), ctypes.POINTER(wintypes.ULONG),
                                         ctypes.c_void_p, ctypes.POINTER(wintypes.ULONG), wintypes.ULONG]
_cm.CM_Get_Device_Interface_List_SizeW.argtypes = [ctypes.POINTER(wintypes.ULONG), ctypes.c_void_p, wintypes.LPCWSTR,
                                                   wintypes.ULONG]
_cm.CM_Get_Device_Interface_ListW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, ctypes.c_void_p, wintypes.ULONG,
                                              wintypes.ULONG]


def _node(inst):
    dn = wintypes.DWORD()
    return dn.value if _cm.CM_Locate_DevNodeW(ctypes.byref(dn), inst, 0) == 0 else None


def _decode(typ, raw):
    base = typ & 0x0FFF
    if typ == 0x2012:                                    # DEVPROP_TYPE_STRING_LIST
        return [s for s in raw.decode("utf-16-le", "ignore").split("\0") if s]
    if base == 0x12:                                     # STRING
        return raw.decode("utf-16-le", "ignore").rstrip("\0")
    if base in (0x07, 0x06, 0x05, 0x04, 0x03, 0x02):     # (U)INT8..32
        return int.from_bytes(raw[:4], "little")
    if base == 0x11:                                     # BOOLEAN
        return raw[:1] != b"\0"
    if base == 0x10:                                     # FILETIME
        ft = int.from_bytes(raw[:8], "little")
        if not ft:
            return None
        return (datetime.datetime(1601, 1, 1) + datetime.timedelta(microseconds=ft // 10)).replace(
            tzinfo=datetime.timezone.utc).astimezone().replace(tzinfo=None, microsecond=0)
    if base == 0x0D:                                     # GUID
        return str(uuid.UUID(bytes_le=bytes(raw[:16])))
    return None


def get(inst, name):
    dn = _node(inst)
    if dn is None:
        return None
    key = _key(*KEYS[name])
    typ, size = wintypes.ULONG(), wintypes.ULONG(0)
    _cm.CM_Get_DevNode_PropertyW(dn, ctypes.byref(key), ctypes.byref(typ), None, ctypes.byref(size), 0)
    if not size.value:
        return None
    buf = ctypes.create_string_buffer(size.value)
    if _cm.CM_Get_DevNode_PropertyW(dn, ctypes.byref(key), ctypes.byref(typ), buf, ctypes.byref(size), 0) != 0:
        return None
    return _decode(typ.value, buf.raw[:size.value])


def interfaces(guid, inst=None):
    """Aygıt arabirimi yolları (ör. USB hub'ının \\\\?\\usb#… yolu)."""
    g = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(guid).bytes_le)
    size = wintypes.ULONG(0)
    if _cm.CM_Get_Device_Interface_List_SizeW(ctypes.byref(size), ctypes.byref(g), inst, 0) != 0 or size.value < 2:
        return []
    buf = ctypes.create_unicode_buffer(size.value)
    if _cm.CM_Get_Device_Interface_ListW(ctypes.byref(g), inst, buf, size.value, 0) != 0:
        return []
    return [s for s in ctypes.wstring_at(buf, size.value).split("\0") if s]
