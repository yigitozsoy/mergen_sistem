"""Harici ekran parlaklığı / karşıtlığı — DDC/CI (dxva2: Monitor Configuration API, yönetici istemez).

VCP 0x10 parlaklık, 0x12 karşıtlık. Dahili dizüstü paneli DDC desteklemez (o, WmiMonitorBrightness ile
`power.brightness`); DDC yanıtı vermeyen ekran listelenmez. Her DDC çağrısı ~40–100 ms sürer: arayüz iş
parçacığında çağırma. Fiziksel ekran tanıtıcıları her çağrıda açılıp kapatılır (ekran takılıp çıkarılabilir)."""
import ctypes
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
dxva2 = ctypes.WinDLL("dxva2", use_last_error=True)

VCP_BRIGHTNESS = 0x10
VCP_CONTRAST = 0x12


class PHYSICAL_MONITOR(ctypes.Structure):
    _fields_ = [("hPhysicalMonitor", wintypes.HANDLE), ("szPhysicalMonitorDescription", wintypes.WCHAR * 128)]


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD), ("szDevice", wintypes.WCHAR * 32)]


MONITORENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT),
                                     wintypes.LPARAM)
user32.EnumDisplayMonitors.argtypes = [wintypes.HDC, ctypes.c_void_p, MONITORENUMPROC, wintypes.LPARAM]
user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFOEXW)]
dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR.argtypes = [wintypes.HMONITOR, ctypes.POINTER(wintypes.DWORD)]
dxva2.GetPhysicalMonitorsFromHMONITOR.argtypes = [wintypes.HMONITOR, wintypes.DWORD, ctypes.POINTER(PHYSICAL_MONITOR)]
dxva2.DestroyPhysicalMonitors.argtypes = [wintypes.DWORD, ctypes.POINTER(PHYSICAL_MONITOR)]
dxva2.GetVCPFeatureAndVCPFeatureReply.argtypes = [wintypes.HANDLE, ctypes.c_ubyte, ctypes.c_void_p,
                                                  ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD)]
dxva2.SetVCPFeature.argtypes = [wintypes.HANDLE, ctypes.c_ubyte, wintypes.DWORD]


def _hmonitors():
    out = []

    def cb(hmon, _hdc, _rc, _lp):
        out.append(hmon)
        return True
    user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(cb), 0)
    return out


def _device(hmon):
    mi = MONITORINFOEXW()
    mi.cbSize = ctypes.sizeof(MONITORINFOEXW)
    user32.GetMonitorInfoW(hmon, ctypes.byref(mi))
    return mi.szDevice


def _physical(hmon):
    n = wintypes.DWORD()
    if not dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR(hmon, ctypes.byref(n)) or not n.value:
        return None
    arr = (PHYSICAL_MONITOR * n.value)()
    if not dxva2.GetPhysicalMonitorsFromHMONITOR(hmon, n.value, arr):
        return None
    return arr


def _get(h, code):
    cur, mx = wintypes.DWORD(), wintypes.DWORD()
    if dxva2.GetVCPFeatureAndVCPFeatureReply(h, code, None, ctypes.byref(cur), ctypes.byref(mx)):
        return cur.value, mx.value
    return None


def monitors():
    """DDC/CI yanıtı veren ekranlar: [{id, name, device, brightness, max, contrast, contrast_max}]."""
    out = []
    for hmon in _hmonitors():
        arr = _physical(hmon)
        if arr is None:
            continue
        dev = _device(hmon)
        try:
            for i, pm in enumerate(arr):
                b = _get(pm.hPhysicalMonitor, VCP_BRIGHTNESS)
                if b is None:
                    continue
                c = _get(pm.hPhysicalMonitor, VCP_CONTRAST)
                out.append({"id": f"{dev}#{i}", "device": dev, "index": i,
                            "name": pm.szPhysicalMonitorDescription or dev,
                            "brightness": b[0], "max": b[1] or 100,
                            "contrast": c[0] if c else None, "contrast_max": (c[1] or 100) if c else None})
        finally:
            dxva2.DestroyPhysicalMonitors(len(arr), arr)
    return out


def set_vcp(mon_id, code, value):
    """mon_id: monitors()'daki id ("\\\\.\\DISPLAY2#0"). code yalnızca parlaklık / karşıtlık."""
    if code not in (VCP_BRIGHTNESS, VCP_CONTRAST):
        raise ValueError("yalnızca parlaklık / karşıtlık")
    dev, _, idx = str(mon_id).rpartition("#")
    for hmon in _hmonitors():
        if _device(hmon) != dev:
            continue
        arr = _physical(hmon)
        if arr is None:
            return False
        try:
            i = int(idx or 0)
            if i >= len(arr):
                return False
            cur = _get(arr[i].hPhysicalMonitor, code)
            mx = cur[1] if cur else 100
            v = max(0, min(int(value), mx or 100))
            return bool(dxva2.SetVCPFeature(arr[i].hPhysicalMonitor, code, v))
        finally:
            dxva2.DestroyPhysicalMonitors(len(arr), arr)
    return False


def set_brightness(mon_id, value):
    return set_vcp(mon_id, VCP_BRIGHTNESS, value)
