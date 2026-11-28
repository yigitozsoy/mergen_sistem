"""Ses uç noktaları (Core Audio, ctypes COM; ek bağımlılık yok, yönetici istemez):
ad, yön (çıkış / giriş), varsayılan mı, biçim (kanal, örnekleme hızı, bit), hoparlör düzeni (7.1 …), ses düzeyi
(yüzde + dB aralığı = mikrofon hassasiyeti), sessiz, kapsayıcı kimliği (aynı fiziksel cihazın diğer parçalarıyla
eşleştirmek için), anlık tepe düzeyi.

Düzey / sessiz yazma Windows'un kendi ses kaydırıcısıyla aynı şeydir (geri alınabilir, onay istemez)."""
import ctypes
import uuid
from ctypes import wintypes

_ole = ctypes.windll.ole32
_ole.CoCreateInstance.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p,
                                  ctypes.POINTER(ctypes.c_void_p)]
_ole.CoTaskMemFree.argtypes = [ctypes.c_void_p]
_ole.PropVariantClear.argtypes = [ctypes.c_void_p]

CLSID_ENUM = "bcde0395-e52f-467c-8e3d-c4579291692e"
IID_ENUM = "a95664d2-9614-4f35-a746-de8db63617e6"
IID_VOLUME = "5cdf2c82-841e-4546-9722-0cf74078229a"
IID_METER = "c02216f6-8c67-4b5b-9d00-d008e73e0064"
CLSCTX_ALL = 0x17

FORM_FACTORS = {0: "network", 1: "speakers", 2: "line", 3: "headphones", 4: "microphone", 5: "headset", 6: "handset",
                7: "digital", 8: "spdif", 9: "display", 10: "unknown"}
# WAVEFORMATEXTENSIBLE dwChannelMask
SPEAKER_BITS = {0x1: "FL", 0x2: "FR", 0x4: "FC", 0x8: "LFE", 0x10: "BL", 0x20: "BR", 0x40: "FLC", 0x80: "FRC",
                0x100: "BC", 0x200: "SL", 0x400: "SR"}


class GUID(ctypes.Structure):
    _fields_ = [("b", ctypes.c_byte * 16)]

    @classmethod
    def of(cls, s):
        g = cls()
        ctypes.memmove(g.b, uuid.UUID(s).bytes_le, 16)
        return g


class PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", GUID), ("pid", wintypes.DWORD)]


class PROPVARIANT(ctypes.Structure):
    _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort), ("r3", ctypes.c_ushort),
                ("d0", ctypes.c_uint64), ("d1", ctypes.c_uint64)]


def _pk(fmt, pid):
    k = PROPERTYKEY()
    k.fmtid = GUID.of(fmt)
    k.pid = pid
    return k


PK_NAME = _pk("a45c254e-df1c-4efd-8020-67d146a850e0", 14)          # PKEY_Device_FriendlyName
PK_DESC = _pk("a45c254e-df1c-4efd-8020-67d146a850e0", 2)           # PKEY_Device_DeviceDesc ("Hoparlör")
PK_IFACE = _pk("026e516e-b814-414b-83cd-856d6fef4822", 2)          # PKEY_DeviceInterface_FriendlyName (adaptör)
PK_FORMAT = _pk("f19f064d-082c-4e27-bc73-6882a1bb8e4c", 0)         # PKEY_AudioEngine_DeviceFormat
PK_FORM_FACTOR = _pk("1da5d803-d492-4edd-8c23-e0c0ffee7f0e", 0)
PK_SPEAKERS = _pk("1da5d803-d492-4edd-8c23-e0c0ffee7f0e", 3)       # PKEY_AudioEndpoint_PhysicalSpeakers
PK_CONTAINER = _pk("8c7ed206-3f8a-4827-b3ab-ae9e1faefc6c", 2)      # PKEY_Device_ContainerId
PK_INSTANCE = _pk("78c34fc8-104a-4aca-9ea4-524d52996e57", 256)     # PKEY_Device_InstanceId (uç nokta)


def _method(p, idx, *argtypes):
    vt = ctypes.cast(p, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    fn = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)(vt[idx])
    return lambda *a: fn(p, *a)


def _release(p):
    if p:
        _method(p, 2)()


class _Com:
    """CoInitialize / CoUninitialize (Qt ana iş parçacığında zaten başlatılmışsa dokunmaz)."""

    def __enter__(self):
        hr = _ole.CoInitializeEx(None, 2) & 0xFFFFFFFF
        self.ok = hr in (0, 1)
        return self

    def __exit__(self, *a):
        if self.ok:
            _ole.CoUninitialize()


def _enumerator():
    p = ctypes.c_void_p()
    clsid, iid = GUID.of(CLSID_ENUM), GUID.of(IID_ENUM)
    if _ole.CoCreateInstance(ctypes.byref(clsid), None, CLSCTX_ALL, ctypes.byref(iid), ctypes.byref(p)) != 0:
        return None
    return p.value


def _prop(store, key):
    pv = PROPVARIANT()
    if _method(store, 5, ctypes.POINTER(PROPERTYKEY), ctypes.POINTER(PROPVARIANT))(ctypes.byref(key),
                                                                                    ctypes.byref(pv)) != 0:
        return None
    try:
        if pv.vt == 31 and pv.d0:                                  # VT_LPWSTR
            return ctypes.wstring_at(pv.d0)
        if pv.vt in (19, 3):                                       # VT_UI4 / VT_I4
            return pv.d0 & 0xFFFFFFFF
        if pv.vt == 65 and pv.d1:                                  # VT_BLOB
            return ctypes.string_at(pv.d1, pv.d0 & 0xFFFFFFFF)
        if pv.vt == 72 and pv.d0:                                  # VT_CLSID
            return str(uuid.UUID(bytes_le=ctypes.string_at(pv.d0, 16)))
        return None
    finally:
        _ole.PropVariantClear(ctypes.byref(pv))


def _device_id(dev):
    s = ctypes.c_wchar_p()
    if _method(dev, 5, ctypes.POINTER(ctypes.c_wchar_p))(ctypes.byref(s)) != 0:
        return None
    v = s.value
    _ole.CoTaskMemFree(ctypes.cast(s, ctypes.c_void_p))
    return v


def _activate(dev, iid):
    p = ctypes.c_void_p()
    g = GUID.of(iid)
    if _method(dev, 3, ctypes.POINTER(GUID), wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(
            ctypes.byref(g), CLSCTX_ALL, None, ctypes.byref(p)) != 0:
        return None
    return p.value


def _parse_format(blob):
    if not blob or len(blob) < 16:
        return {}
    tag = int.from_bytes(blob[0:2], "little")
    out = {"channels": int.from_bytes(blob[2:4], "little"), "rate": int.from_bytes(blob[4:8], "little"),
           "bits": int.from_bytes(blob[14:16], "little")}
    if tag == 0xFFFE and len(blob) >= 24:
        valid = int.from_bytes(blob[18:20], "little")
        out["bits"] = valid or out["bits"]
        out["mask"] = int.from_bytes(blob[20:24], "little")
    return out


def layout_name(channels, mask=None):
    """Kanal sayısı / maskesi → "Stereo", "5.1", "7.1"…"""
    if not channels:
        return None
    if mask:
        lfe = 1 if mask & 0x8 else 0
        main = bin(mask).count("1") - lfe
        if main >= 2:
            return {1: "Mono", 2: "Stereo"}.get(main + lfe) if main + lfe <= 2 else f"{main}.{lfe}"
    return {1: "Mono", 2: "Stereo", 4: "Quad", 6: "5.1", 8: "7.1"}.get(channels, f"{channels} ch")


def _volume_info(dev):
    v = _activate(dev, IID_VOLUME)
    if not v:
        return {}
    try:
        f = ctypes.c_float()
        b = wintypes.BOOL()
        lo, hi, step = ctypes.c_float(), ctypes.c_float(), ctypes.c_float()
        out = {}
        if _method(v, 9, ctypes.POINTER(ctypes.c_float))(ctypes.byref(f)) == 0:
            out["volume"] = round(f.value, 4)
        if _method(v, 8, ctypes.POINTER(ctypes.c_float))(ctypes.byref(f)) == 0:
            out["db"] = round(f.value, 2)
        if _method(v, 15, ctypes.POINTER(wintypes.BOOL))(ctypes.byref(b)) == 0:
            out["mute"] = bool(b.value)
        if _method(v, 20, ctypes.POINTER(ctypes.c_float), ctypes.POINTER(ctypes.c_float),
                   ctypes.POINTER(ctypes.c_float))(ctypes.byref(lo), ctypes.byref(hi), ctypes.byref(step)) == 0:
            out["db_min"], out["db_max"], out["db_step"] = round(lo.value, 2), round(hi.value, 2), round(step.value, 3)
        return out
    finally:
        _release(v)


def _default_id(enum, flow):
    dev = ctypes.c_void_p()
    if _method(enum, 4, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))(flow, 0, ctypes.byref(dev)) != 0:
        return None
    try:
        return _device_id(dev.value)
    finally:
        _release(dev.value)


def endpoints():
    """Etkin ses uç noktaları → [{id, name, flow, default, form_factor, channels, rate, bits, layout, speakers,
    container, adapter, volume, db, db_min, db_max, mute}]."""
    out = []
    with _Com():
        enum = _enumerator()
        if not enum:
            return out
        try:
            for flow, fname in ((0, "render"), (1, "capture")):
                default = _default_id(enum, flow)
                coll = ctypes.c_void_p()
                if _method(enum, 3, ctypes.c_int, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p))(
                        flow, 1, ctypes.byref(coll)) != 0:
                    continue
                try:
                    n = wintypes.UINT()
                    _method(coll.value, 3, ctypes.POINTER(wintypes.UINT))(ctypes.byref(n))
                    for i in range(n.value):
                        dev = ctypes.c_void_p()
                        if _method(coll.value, 4, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p))(
                                i, ctypes.byref(dev)) != 0:
                            continue
                        try:
                            out.append(_describe(dev.value, fname, default))
                        except OSError:
                            pass
                        finally:
                            _release(dev.value)
                finally:
                    _release(coll.value)
        finally:
            _release(enum)
    return out


def _describe(dev, flow, default):
    did = _device_id(dev)
    d = {"id": did, "flow": flow, "default": did == default}
    store = ctypes.c_void_p()
    if _method(dev, 4, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p))(0, ctypes.byref(store)) == 0:
        try:
            d["name"] = _prop(store.value, PK_NAME)
            d["desc"] = _prop(store.value, PK_DESC)
            d["adapter"] = _prop(store.value, PK_IFACE)
            ff = _prop(store.value, PK_FORM_FACTOR)
            d["form_factor"] = FORM_FACTORS.get(ff) if ff is not None else None
            d.update(_parse_format(_prop(store.value, PK_FORMAT)))
            d["speakers"] = _prop(store.value, PK_SPEAKERS)
            c = _prop(store.value, PK_CONTAINER)
            d["container"] = c.lower() if c else None
            d["instance"] = _prop(store.value, PK_INSTANCE)
        finally:
            _release(store.value)
    d["layout"] = layout_name(d.get("channels"), d.get("mask") or d.get("speakers"))
    d.update(_volume_info(dev))
    return d


def _with_device(did, fn):
    with _Com():
        enum = _enumerator()
        if not enum:
            return None
        try:
            dev = ctypes.c_void_p()
            if _method(enum, 5, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p))(did, ctypes.byref(dev)) != 0:
                return None
            try:
                return fn(dev.value)
            finally:
                _release(dev.value)
        finally:
            _release(enum)


def set_volume(did, scalar):
    """0–1 arası ana düzey (Windows'un ses kaydırıcısıyla aynı)."""
    scalar = min(1.0, max(0.0, float(scalar)))

    def fn(dev):
        v = _activate(dev, IID_VOLUME)
        if not v:
            return False
        try:
            return _method(v, 7, ctypes.c_float, ctypes.c_void_p)(scalar, None) == 0
        finally:
            _release(v)
    return bool(_with_device(did, fn))


def set_mute(did, mute):
    def fn(dev):
        v = _activate(dev, IID_VOLUME)
        if not v:
            return False
        try:
            return _method(v, 14, wintypes.BOOL, ctypes.c_void_p)(bool(mute), None) == 0
        finally:
            _release(v)
    return bool(_with_device(did, fn))


def peak(did):
    """Anlık tepe düzeyi 0–1 (çıkışta çalan ses; girişte yalnızca bir uygulama kayıt yaparken)."""
    def fn(dev):
        m = _activate(dev, IID_METER)
        if not m:
            return None
        try:
            f = ctypes.c_float()
            return f.value if _method(m, 3, ctypes.POINTER(ctypes.c_float))(ctypes.byref(f)) == 0 else None
        finally:
            _release(m)
    return _with_device(did, fn)


def surround(ep):
    """→ "7.1" / "5.1" / "virtual" / None: gerçek çok kanallı biçim ya da adında sanal surround geçen sürücü."""
    lay = ep.get("layout")
    if lay in ("7.1", "5.1"):
        return lay
    if "surround" in (ep.get("adapter") or ep.get("name") or "").lower():
        return "virtual"
    return None
