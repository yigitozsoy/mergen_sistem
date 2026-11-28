"""Clevo tabanlı dizüstüler (Monster, Tulpar, Casper Excalibur, Schenker/XMG, System76 …) — Control Center 3.0'ın
kullandığı InsydeDCHU.dll → AcpiBridge1.sys yolu.

- DLL Clevo'nundur: mergen onu kopyalamaz/dağıtmaz; CCDCHUService servisinin DriverStore klasöründen yüklenir.
- Okuma: GetDCHU_Data_Buffer (12 = canlı fan/sıcaklık, 13 = yetenekler) ve ReadAppSettings.
- Yazma: WriteAppSettings hiç bağlanmaz. SetDCHU_Data yalnızca klavye ışığı için, tek kod (103) ve beyaz listedeki
  alt komutlarla (KB_SUBCMDS) çağrılır: FnKey servisinin her açılışta kendisinin yazdığı değerler (OutLog:
  "WMI_Write cmd=103 SubCMD=240/241/242/244"). Parlaklık (244) 2026-11-24'te kullanıcı onayıyla denendi. Güç modu Control Center'ın yaptığı gibi
  OutLog olay günlüğüne "clevocc30^101^<mod>" yazılarak değiştirilir; Clevo'nun FnKey servisi mesajı alıp BIOS'a
  kendisi yazar (WMI cmd=121 SubCMD=25) ve yenileme hızı / fan tablosunu da ayarlar. Yönetici istemez; 2026-11-24'te
  kullanıcı onayıyla bu makinede doğrulandı (2 → 3 → 2).
- Fan: SetDCHU_Data(121, alt 1 = mod 0 otomatik / 1 en yüksek; alt 14 = otomatik eğriye eklenen ofset 0..255) +
  Control Center'ın kendi kaydı WriteAppSettings(4, 5) mod / (4, 7) ofset % + OutLog "clevocc30^113^<mod>" (FnKey'in
  OSD durumu). Kodlar cc30-nova (Windows) ve clevo-control-center-linux'tan (protocol.md); yetenek biti
  GetDCHU_Data_Integer(16) & 0x80. Özel eğri (paket 0x0E + mod 6) iki projede de donanımda denenmemiş → yok.
  Yazılabilir iki kip de fanı otomatik eğrinin ALTINA indiremez. Güvenlik ağı vendors/fanguard.py'de.
- Komut kodları belgesizdir; açık kaynak projelerden derlendi (cc30-nova, OpenControl, ClevoFanControl) ve bu
  makinede doğrulandı (Abra A5 V17.2, InsydeDCHU 2026-03). Yönetici izni gerekmez.
- Bir GetDCHU_Data_Buffer çağrısı ~5–30 ms; arayüz bunu arka plan iş parçacığında, en sık 2 sn'de bir çağırır."""
import ctypes
import os
import threading

from .base import Vendor

SERVICE = "CCDCHUService"
DLL = "InsydeDCHU.dll"

# ReadAppSettings(sayfa, konum, uzunluk) — Control Center'ın kendi kayıtlı ayarları (BIOS/servis tarafı)
APP_POWER_MODE = (1, 1, 1)
APP_FAN_MODE = (4, 5, 1)
APP_FAN_OFFSET = (4, 7, 1)

POWER_EVENT_SOURCE = "PowerBIOSServer_Out"     # OutLog günlüğünün kaynağı (Clevo kurulumu kaydeder)
SETTABLE_POWER_MODES = (0, 1, 3, 2)             # Sessiz+ (4) her modelde yok: yalnızca okunur
POWER_MODES = {0: "quiet", 1: "power_saving", 2: "performance", 3: "entertainment", 4: "quiet_plus"}
FAN_MODES = {0: "auto", 1: "max", 5: "maxq", 6: "custom"}
# Fan yazma: SetDCHU_Data(121, <alt << 24 | değer>), 4 bayt küçük-sonlu (klavyeyle aynı paket biçimi)
FAN_CMD = 121
FAN_SUB_MODE = 1                                # değer: 0 otomatik, 1 en yüksek
FAN_SUB_OFFSET = 14                             # değer: 0..255 (= ofset % · 255 / 100)
SETTABLE_FAN_MODES = (0, 1)
FAN_SUBCMDS = (FAN_SUB_MODE, FAN_SUB_OFFSET)
CAP_FAN = 0x80                                  # GetDCHU_Data_Integer(16) yetenek sözcüğü
# buffer 13: otomatik fan eğrisi (sıcaklık °C, görev 0..255) × 4 nokta; CPU 0x10, GPU 0x18, GPU2 0x20
_CURVE = (0x10, 0x18, 0x20)
FAN_NAMES = ["cpu", "gpu", "gpu2"]
# buffer 12: büyük-sonlu takometre [2..3] CPU, [4..5] GPU1, [6..7] GPU2; görev oranı [16] [19] [22]; sıcaklık [18] [21] [24]
_TACH = (2, 4, 6)
_DUTY = (16, 19, 22)
_TEMP = (18, 21, 24)
# DLL "256 bayt" arabelleğe 257 bayt yazıyor (bu makinede ölçüldü): daha küçük arabellek Python yığınını bozar → çökme.
BUF = 1024
# Klavye ışığı: SetDCHU_Data(103, <alt komut << 24 | değer>), 4 bayt küçük-sonlu
KB_CMD = 103
KB_BRIGHTNESS = 0xF4                            # 0..255
KB_ZONES = (0xF0, 0xF1, 0xF2)                   # sol / orta / sağ bölge rengi: değer = BB << 16 | RR << 8 | GG
KB_SUBCMDS = (KB_BRIGHTNESS,) + KB_ZONES
CC_PROCESSES = ("controlcenter30.exe", "controlcenter3.exe", "controlcenter.exe")


def service_dir():
    """CCDCHUService'in exe klasörü (etkin DriverStore kopyası) ya da None."""
    from ..collect import winapi
    from ..collect.services import service_exe
    img = winapi.reg(winapi.HKLM, rf"SYSTEM\CurrentControlSet\Services\{SERVICE}", "ImagePath")
    if not img:
        return None
    exe = service_exe(img)
    return os.path.dirname(exe) if exe else None


def rpm(raw):
    """Takometre ham değeri → devir/dk (OpenControl: 60 / (5.565e-5 · raw) · 2)."""
    return round(2156250 / raw) if raw else 0


def parse_live(b, fans=2):
    out = []
    for i in range(max(1, min(fans, 3))):
        t = _TACH[i]
        raw = (b[t] << 8) | b[t + 1]
        out.append({"name": FAN_NAMES[i], "rpm": rpm(raw), "duty": round(b[_DUTY[i]] * 100 / 255),
                    "temp": b[_TEMP[i]] or None})
    return out


def parse_curves(b, fans=2):
    """buffer 13 → [[(°C, %), …] × fan]. Geçersiz noktalar (0 °C) atlanır."""
    out = []
    for i in range(max(1, min(fans, 3))):
        o = _CURVE[i]
        pts = [(b[o + 2 * k], round(b[o + 2 * k + 1] * 100 / 255)) for k in range(4)]
        out.append([p for p in pts if p[0]])
    return out


def fan_packet(sub, value):
    """Fan için 4 baytlık SetDCHU_Data verisi; beyaz liste dışı her şey ValueError."""
    if sub not in FAN_SUBCMDS:
        raise ValueError(f"izin verilmeyen fan alt komutu {sub}")
    value = int(value)
    if sub == FAN_SUB_MODE and value not in SETTABLE_FAN_MODES:
        raise ValueError(f"geçersiz fan modu {value}")
    if sub == FAN_SUB_OFFSET and not 0 <= value <= 255:
        raise ValueError(f"geçersiz fan ofseti {value}")
    return ((sub << 24) | value).to_bytes(4, "little")


def offset_raw(pct):
    pct = int(pct)
    if not 0 <= pct <= 100:
        raise ValueError(f"geçersiz ofset % {pct}")
    return round(255 * pct / 100)


def fan_plan(mode, offset=0):
    """Uygulanacak yazmaların tam listesi (onay penceresinde aynen gösterilir); doğrulanır ama yazılmaz.
    [(tür, açıklama, çağrı)]: tür "dchu" / "app" / "event"."""
    mode, offset = int(mode), int(offset or 0)
    if mode not in SETTABLE_FAN_MODES:
        raise ValueError(f"geçersiz fan modu {mode}")
    if mode == 1:
        offset = 0
    raw = offset_raw(offset)
    steps = []
    if mode == 0:
        steps.append(("dchu", f"SetDCHU_Data({FAN_CMD}, alt {FAN_SUB_OFFSET}, {raw})", (FAN_SUB_OFFSET, raw)))
    steps.append(("dchu", f"SetDCHU_Data({FAN_CMD}, alt {FAN_SUB_MODE}, {mode})", (FAN_SUB_MODE, mode)))
    steps.append(("app", f"WriteAppSettings(4, 5, [{mode}])", APP_FAN_MODE[:2] + (mode,)))
    if mode == 0:
        steps.append(("app", f"WriteAppSettings(4, 7, [{offset}])", APP_FAN_OFFSET[:2] + (offset,)))
    steps.append(("event", f"OutLog / {POWER_EVENT_SOURCE}: clevocc30^113^{mode}", f"clevocc30^113^{mode}"))
    for kind, _d, call in steps:
        if kind == "dchu":
            fan_packet(*call)
    return steps


def kb_color_value(color):
    """"#RRGGBB" → Clevo'nun bölge rengi değeri (BB RR GG). Geçersizse ValueError."""
    c = str(color).strip().lstrip("#")
    if len(c) != 6 or any(ch not in "0123456789abcdefABCDEF" for ch in c):
        raise ValueError(f"geçersiz renk {color!r}")
    r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    return (b << 16) | (r << 8) | g


def kb_packet(sub, value):
    """Beyaz listedeki alt komut için 4 baytlık SetDCHU_Data verisi; başka her şey ValueError."""
    if sub not in KB_SUBCMDS:
        raise ValueError(f"izin verilmeyen alt komut {sub:#x}")
    if sub == KB_BRIGHTNESS and not 0 <= int(value) <= 255:
        raise ValueError(f"geçersiz parlaklık {value}")
    if not 0 <= int(value) <= 0xFFFFFF:
        raise ValueError(f"geçersiz değer {value}")
    return ((sub << 24) | int(value)).to_bytes(4, "little")


def control_center_running():
    """Control Center 3.0 açık mı (ikisi aynı anda fanı yönetirse birbirini ezer)."""
    try:
        import psutil
        for p in psutil.process_iter(["name"]):
            if (p.info["name"] or "").lower() in CC_PROCESSES:
                return True
    except Exception:
        pass
    return False


class Clevo(Vendor):
    name = "Clevo"

    def __init__(self):
        self._dll = None
        self._set = None
        self._wapp = None
        self._lock = threading.Lock()
        self._caps = None

    def detect(self):
        d = service_dir()
        return bool(d and os.path.isfile(os.path.join(d, DLL)))

    # ---- DLL (yalnızca okuma işlevleri bağlanır)
    def _lib(self):
        if self._dll is None:
            d = service_dir()
            path = os.path.join(d, DLL) if d else None
            if not path or not os.path.isfile(path):
                raise OSError("InsydeDCHU.dll bulunamadı")
            with os.add_dll_directory(d):
                dll = ctypes.WinDLL(path)
            dll.GetDCHU_Data_Buffer.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_ubyte)]
            dll.GetDCHU_Data_Buffer.restype = ctypes.c_int
            dll.ReadAppSettings.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_ubyte)]
            dll.ReadAppSettings.restype = ctypes.c_int
            dll.GetDCHU_Data_Integer.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_int)]
            dll.GetDCHU_Data_Integer.restype = ctypes.c_int
            self._dll = dll
            self.dll_path = path
        return self._dll

    def _dchu_set(self, cmd, data):
        """SetDCHU_Data — yalnızca _kb_write / _fan_write çağırır (paket önceden beyaz listeyle doğrulanmış)."""
        if cmd not in (KB_CMD, FAN_CMD) or len(data) != 4:
            raise ValueError(f"izin verilmeyen komut {cmd}")
        if self._set is None:
            fn = self._lib().SetDCHU_Data
            fn.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_ubyte), ctypes.c_int]
            fn.restype = ctypes.c_int
            self._set = fn
        b = (ctypes.c_ubyte * BUF)(*data)
        with self._lock:
            return self._set(cmd, b, 4)

    def _kb_write(self, sub, value):
        """Klavye ışığı için tek yazma yolu (yalnızca KB_CMD + beyaz listedeki alt komutlar)."""
        return self._dchu_set(KB_CMD, kb_packet(sub, value))

    def _fan_write(self, sub, value):
        """Fan için tek yazma yolu (yalnızca FAN_CMD + FAN_SUBCMDS)."""
        return self._dchu_set(FAN_CMD, fan_packet(sub, value))

    def _app_write(self, page, off, value):
        """WriteAppSettings — yalnızca fan modu (4, 5) ve ofseti (4, 7), tek bayt."""
        if (page, off) not in (APP_FAN_MODE[:2], APP_FAN_OFFSET[:2]) or not 0 <= int(value) <= 255:
            raise ValueError(f"izin verilmeyen ayar ({page}, {off})")
        if self._wapp is None:
            fn = self._lib().WriteAppSettings
            fn.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_ubyte)]
            fn.restype = ctypes.c_int
            self._wapp = fn
        b = (ctypes.c_ubyte * BUF)(int(value))
        with self._lock:
            return self._wapp(page, off, 1, b)

    def _integer(self, cmd):
        x = ctypes.c_int(0)
        with self._lock:
            ok = self._lib().GetDCHU_Data_Integer(cmd, ctypes.byref(x))
        return x.value if ok else None

    def _buffer(self, cmd):
        b = (ctypes.c_ubyte * BUF)()
        with self._lock:
            self._lib().GetDCHU_Data_Buffer(cmd, b)
        return bytes(b[:256])

    def _app(self, page, off, ln):
        b = (ctypes.c_ubyte * BUF)()
        with self._lock:
            self._lib().ReadAppSettings(page, off, ln, b)
        return bytes(b[:ln])

    # ---- arayüz
    def capabilities(self):
        if self._caps is None:
            b = self._buffer(13)
            fans = b[12] if 1 <= b[12] <= 3 else 2
            try:
                cap = self._integer(16)
            except (OSError, AttributeError):
                cap = None
            fan_ok = bool(cap is not None and cap & CAP_FAN)
            self._caps = {"curves": parse_curves(b, fans), "cap_word": cap,
                          "settable_fan_modes": list(SETTABLE_FAN_MODES) if fan_ok else [],
                          "fans": fans, "keyboard_type": b[15], "power_modes": list(POWER_MODES),
                          "fan_modes": list(FAN_MODES),
                          "settable_power_modes": list(SETTABLE_POWER_MODES),
                          "write": ["power_mode"] + (["keyboard"] if b[15] else []) + (["fan"] if fan_ok else [])}
        return self._caps

    def read(self):
        caps = self.capabilities()
        live = self._buffer(12)
        pm = self._app(*APP_POWER_MODE)[0]
        fm = self._app(*APP_FAN_MODE)[0]
        off = self._app(*APP_FAN_OFFSET)[0]
        return {"fans": parse_live(live, caps["fans"]), "power_mode": pm, "power_mode_key": POWER_MODES.get(pm),
                "fan_mode": fm, "fan_mode_key": FAN_MODES.get(fm), "fan_offset": off,
                "control_center": control_center_running()}

    def sensors(self, data=None):
        """EC'nin CPU / GPU sıcaklığı ve fan devri — yönetici ve PawnIO istemez."""
        d = data or self.read()
        out = []
        for f in d.get("fans", []):
            label = {"cpu": "CPU", "gpu": "GPU", "gpu2": "GPU 2"}.get(f["name"], f["name"])
            base = "/vendor/clevo/" + f["name"]
            if f.get("temp") is not None:
                out.append({"id": base + "/temp", "name": label, "type": "Temperature", "value": float(f["temp"])})
            out.append({"id": base + "/rpm", "name": label + " fan", "type": "Fan", "value": float(f["rpm"])})
            out.append({"id": base + "/duty", "name": label + " fan", "type": "Control", "value": float(f["duty"])})
        return {"id": "/vendor/clevo", "name": "Clevo EC", "type": "EmbeddedController", "sensors": out}

    def fan_plan(self, mode, offset=0):
        return [(kind, desc) for kind, desc, _c in fan_plan(mode, offset)]

    def set_fan(self, mode, offset=0):
        """Fan modu: 0 otomatik (+ ofset %, otomatik eğriye eklenir), 1 en yüksek. Yalnızca kullanıcı onayından sonra
        ve vendors/fanguard.py üzerinden çağrılır. Önce tüm plan doğrulanır, sonra yazılır. Dönüş: adım sonuçları."""
        steps = fan_plan(mode, offset)
        if "fan" not in (self.capabilities().get("write") or []):
            raise OSError("fan denetimi desteklenmiyor")
        out = []
        for kind, desc, call in steps:
            if kind == "dchu":
                r = self._fan_write(*call)
                if not r:
                    raise OSError(f"{desc} başarısız ({r})")
            elif kind == "app":
                r = self._app_write(*call)
            else:
                r = self._event(call)
            out.append((desc, r))
        return out

    @staticmethod
    def _event(text):
        """OutLog'a Control Center biçiminde bilgi olayı (FnKey servisi dinler). Yalnızca clevocc30^101 / ^113."""
        if not (text.startswith("clevocc30^101^") or text.startswith("clevocc30^113^")):
            raise ValueError(f"izin verilmeyen olay {text!r}")
        import win32evtlog
        h = win32evtlog.RegisterEventSource(None, POWER_EVENT_SOURCE)
        try:
            win32evtlog.ReportEvent(h, win32evtlog.EVENTLOG_INFORMATION_TYPE, 0, 0, None, [text], None)
        finally:
            win32evtlog.DeregisterEventSource(h)
        return True

    def set_power_mode(self, mode):
        """Güç modunu değiştirir (yalnızca kullanıcı onayından sonra çağrılır). Uygulanması ~1 sn sürer."""
        mode = int(mode)
        if mode not in SETTABLE_POWER_MODES:
            raise ValueError(f"geçersiz güç modu {mode}")
        self._event(f"clevocc30^101^{mode}")

    def set_keyboard(self, brightness=None, color=None):
        """Klavye ışığı: brightness 0..255, color "#RRGGBB" (üç bölgeye aynı). Önce her şey doğrulanır, sonra yazılır;
        yalnızca kullanıcı onayından sonra çağrılır. Okuma yolu yok: son değer tercihlerde tutulur."""
        writes = []
        if color is not None:
            v = kb_color_value(color)
            writes += [(z, v) for z in KB_ZONES]
        if brightness is not None:
            writes.append((KB_BRIGHTNESS, int(brightness)))
        if not writes:
            raise ValueError("yazılacak değer yok")
        for sub, v in writes:
            kb_packet(sub, v)                       # hepsi geçerli değilse hiçbiri yazılmaz
        if not self.capabilities().get("keyboard_type"):
            raise OSError("klavye ışığı yok")
        return [self._kb_write(sub, v) for sub, v in writes]


vendor = Clevo()
