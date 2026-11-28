"""Fare / klavye / dokunmatik yüzey ayarları (Windows'un kendi kullanıcı ayarları; yönetici istemez, anında geçerli).

- İşaretçi hızı 1–20 (SPI_GET/SETMOUSESPEED), klavye tekrar gecikmesi 0–3 ve tekrar hızı 0–31.
- Dokunmatik yüzey (Precision Touchpad) ayarları yalnızca okunur: değerler HKCU\\...\\PrecisionTouchPad'de ama Windows
  onları yalnızca Ayarlar uygulamasından değişince uygular; değiştirmek için ms-settings:devices-touchpad açılır."""
import ctypes
from ctypes import wintypes

from . import winapi

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT]
user32.SystemParametersInfoW.restype = wintypes.BOOL

SPI_GETKEYBOARDSPEED, SPI_SETKEYBOARDSPEED = 0x0A, 0x0B
SPI_GETKEYBOARDDELAY, SPI_SETKEYBOARDDELAY = 0x16, 0x17
SPI_GETMOUSESPEED, SPI_SETMOUSESPEED = 0x70, 0x71
SPIF_SAVE = 0x01 | 0x02            # UPDATEINIFILE | SENDCHANGE
TOUCHPAD_KEY = r"Software\Microsoft\Windows\CurrentVersion\PrecisionTouchPad"
TOUCHPAD_SENS = {0: "most", 1: "high", 2: "medium", 3: "low"}


def _get(action):
    v = ctypes.c_int()
    return v.value if user32.SystemParametersInfoW(action, 0, ctypes.byref(v), 0) else None


def mouse_speed():
    return _get(SPI_GETMOUSESPEED)


def set_mouse_speed(v):
    v = max(1, min(20, int(v)))
    return bool(user32.SystemParametersInfoW(SPI_SETMOUSESPEED, 0, ctypes.c_void_p(v), SPIF_SAVE))


def keyboard():
    return {"delay": _get(SPI_GETKEYBOARDDELAY), "speed": _get(SPI_GETKEYBOARDSPEED)}


def set_keyboard(delay=None, speed=None):
    ok = True
    if delay is not None:
        ok &= bool(user32.SystemParametersInfoW(SPI_SETKEYBOARDDELAY, max(0, min(3, int(delay))), None, SPIF_SAVE))
    if speed is not None:
        ok &= bool(user32.SystemParametersInfoW(SPI_SETKEYBOARDSPEED, max(0, min(31, int(speed))), None, SPIF_SAVE))
    return ok


def touchpad():
    """→ {taps, two_finger_tap, scroll_reverse, zoom, sensitivity, cursor_speed} (yoksa boş sözlük)."""
    def r(name):
        return winapi.reg(winapi.HKCU, TOUCHPAD_KEY, name)
    out = {}
    for key, name in (("taps", "TapsEnabled"), ("two_finger_tap", "TwoFingerTapEnabled"), ("tap_drag", "TapAndDrag"),
                      ("zoom", "ZoomEnabled"), ("pan", "PanEnabled"), ("off_with_mouse", "LeaveOnWithMouse")):
        v = r(name)
        if v is not None:
            out[key] = bool(v)
    d = r("ScrollDirection")
    if d is not None:
        out["scroll_reverse"] = not bool(d)      # 0 = "aşağı kaydırma aşağı gider" (Windows varsayılanı)
    s = r("AAPThreshold")
    if s is not None:
        out["sensitivity"] = TOUCHPAD_SENS.get(s)
    c = r("CursorSpeed")
    if c is not None:
        out["cursor_speed"] = c
    return out
