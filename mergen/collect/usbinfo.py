"""USB aygıt ayrıntıları (USBView'ün gösterdikleri): bağlantı hızı, USB sürümü, en çok güç, Type-C bağlantı noktası,
aygıtın kendi bildirdiği üretici / ürün adı. Hub sürücüsüne IOCTL ile sorulur; yönetici istemez, aygıta yalnızca
standart GET_DESCRIPTOR isteği gider (hiçbir şey yazılmaz)."""
import ctypes
from ctypes import wintypes

from . import devprop

HUB_GUID = "f18a0e88-c30c-11d0-8815-00a0c906bed8"
IOCTL_INFO_EX = 0x220448
IOCTL_INFO_EX_V2 = 0x22045C
IOCTL_PORT_PROPS = 0x220458
IOCTL_DESCRIPTOR = 0x220410
SPEEDS = {0: (1.5, "Low Speed"), 1: (12, "Full Speed"), 2: (480, "High Speed"), 3: (5000, "SuperSpeed")}

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateFileW.restype = wintypes.HANDLE
_k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                             wintypes.DWORD, wintypes.HANDLE]
_k32.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p,
                                 wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
_k32.CloseHandle.argtypes = [wintypes.HANDLE]
INVALID = wintypes.HANDLE(-1).value


def _ioctl(h, code, inbuf, out_size=None):
    out = ctypes.create_string_buffer(out_size or len(inbuf))
    ctypes.memmove(out, inbuf, len(inbuf))
    n = wintypes.DWORD()
    if not _k32.DeviceIoControl(h, code, out, len(inbuf), out, len(out), ctypes.byref(n), None):
        return None
    return out.raw[:n.value]


def _descriptor(h, port, dtype, index=0, lang=0, length=255):
    # USB_DESCRIPTOR_REQUEST: ConnectionIndex(4) + SETUP_PACKET(8) + Data
    req = (port.to_bytes(4, "little") + bytes([0x80, 6]) + ((dtype << 8) | index).to_bytes(2, "little")
           + lang.to_bytes(2, "little") + length.to_bytes(2, "little"))
    r = _ioctl(h, IOCTL_DESCRIPTOR, req, 12 + length)
    return r[12:] if r and len(r) > 12 else None


def _string(h, port, index):
    if not index:
        return None
    d = _descriptor(h, port, 3, index, 0x0409)
    if not d or len(d) < 2 or d[1] != 3:
        return None
    s = d[2:d[0]].decode("utf-16-le", "ignore").strip().strip("\0")
    return s or None


def _port_info(hub_path, port):
    h = _k32.CreateFileW(hub_path, 0x40000000, 0x2, None, 3, 0, None)        # GENERIC_WRITE, FILE_SHARE_WRITE
    if h in (None, INVALID):
        return None
    try:
        r = _ioctl(h, IOCTL_INFO_EX, port.to_bytes(4, "little") + bytes(31), 35)
        if not r or len(r) < 35:
            return None
        dd = r[4:22]                                       # USB_DEVICE_DESCRIPTOR
        out = {"bcd_usb": int.from_bytes(dd[2:4], "little"), "class": dd[4],
               "bcd_device": int.from_bytes(dd[12:14], "little"), "speed": r[23], "hub": bool(r[24])}
        v2 = _ioctl(h, IOCTL_INFO_EX_V2, port.to_bytes(4, "little") + (16).to_bytes(4, "little")
                    + (7).to_bytes(4, "little") + bytes(4))
        if v2 and len(v2) >= 16:
            out["protocols"] = int.from_bytes(v2[8:12], "little")      # 1 = USB 1.1, 2 = USB 2.0, 4 = USB 3
            out["flags"] = int.from_bytes(v2[12:16], "little")
        pp = _ioctl(h, IOCTL_PORT_PROPS, port.to_bytes(4, "little") + bytes(16))
        if pp and len(pp) >= 12:
            props = int.from_bytes(pp[8:12], "little")
            out["type_c"] = bool(props & 8)
            out["user_port"] = bool(props & 1)
        cfg = _descriptor(h, port, 2, 0, 0, 9)
        if cfg and len(cfg) >= 9 and cfg[1] == 2:
            unit = 8 if out["speed"] >= 3 else 2
            out["max_power_ma"] = cfg[8] * unit
            out["self_powered"] = bool(cfg[7] & 0x40)
        out["manufacturer"] = _string(h, port, dd[14])
        out["product"] = _string(h, port, dd[15])
        return out
    finally:
        _k32.CloseHandle(h)


def details(inst):
    """USB aygıt örneği (USB\\VID_…&PID_…\\…, arabirim değil) için ayrıntılar; okunamazsa {}."""
    out = {}
    for k in ("bus_desc", "service", "driver_version", "driver_provider", "first_install", "last_arrival", "removal",
              "location_paths"):
        out[k] = devprop.get(inst, k)
    parent, port = devprop.get(inst, "parent"), devprop.get(inst, "address")
    if parent and port:
        for path in devprop.interfaces(HUB_GUID, parent):
            info = _port_info(path, port)
            if info:
                out.update(info)
                break
    out["port"] = port
    return out


def speed_text(d):
    """(Mb/s, ad) — SuperSpeed+ için V2 bayrakları."""
    s = d.get("speed")
    if s is None:
        return None
    flags = d.get("flags", 0)
    if flags & 4:                       # SuperSpeed+ üzerinde çalışıyor
        return 10000, "SuperSpeed+"
    if flags & 1 or s >= 3:             # SuperSpeed (eski IOCTL hızı High olarak bildirir)
        return 5000, "SuperSpeed"
    return SPEEDS.get(s, (None, None))


def usb_version(bcd):
    if not bcd:
        return None
    major, minor = bcd >> 8, (bcd >> 4) & 0xF
    return f"USB {major}.{minor}"
