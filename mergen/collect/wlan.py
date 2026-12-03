"""Çevredeki Wi-Fi yayınları: erişim noktasının kendi duyurusu (beacon) çözülür — Wi-Fi kuşağı, kanal genişliği, anten
(akış) sayısı, güvenlik, doluluk, dolaşım destekleri (802.11k/v/r) ve WPS'in yazdığı üretici / model adı.

`parse_ies` saf işlevdir (test edilir). Parola okunmaz."""
import ctypes
import re
import subprocess
import time
from ctypes import wintypes

from . import wifi
from .netprobe import clean

AKM = {1: "WPA2-Enterprise", 2: "WPA2", 3: "WPA2-Enterprise (FT)", 4: "WPA2 (FT)", 5: "WPA2-Enterprise", 6: "WPA2",
       8: "WPA3", 9: "WPA3 (FT)", 12: "WPA3-Enterprise", 18: "OWE", 24: "WPA3", 25: "WPA3 (FT)"}
CIPHER = {1: "WEP-40", 2: "TKIP", 4: "CCMP (AES)", 5: "WEP-104", 8: "GCMP-128", 9: "GCMP-256", 10: "CCMP-256"}
# Akış başına en yüksek bağlantı hızı (Mb/s): (kuşak, genişlik MHz)
RATE = {(4, 20): 72, (4, 40): 150, (5, 20): 87, (5, 40): 200, (5, 80): 433, (5, 160): 867,
        (6, 20): 143, (6, 40): 287, (6, 80): 600, (6, 160): 1201,
        (7, 20): 172, (7, 40): 344, (7, 80): 720, (7, 160): 1441, (7, 320): 2882}


def _streams(m):
    """16 bitlik MCS haritası: 2 bit/akış, 3 = yok."""
    return sum(1 for i in range(8) if (m >> (2 * i)) & 3 != 3)


def _u16(b, i):
    return int.from_bytes(b[i:i + 2], "little")


def parse_ies(ie, freq_mhz=None):
    """Duyurudaki bilgi öğeleri → sözlük. Bozuk / kısa veri fırlatmaz."""
    d = {"gen": None, "width": 20, "streams": None, "security": None, "cipher": None, "pmf": None, "stations": None,
         "util": None, "country": None, "k": False, "v": False, "r": False, "mu": False, "wps": False,
         "maker": None, "model": None, "device": None, "max_rate": None}
    gen, p, akms = 0, 0, []
    while p + 2 <= len(ie):
        t, n = ie[p], ie[p + 1]
        b = ie[p + 2:p + 2 + n]
        p += 2 + n
        if len(b) < n:
            break
        ext = b[0] if t == 255 and b else None
        if t == 45 and n >= 7:
            gen = max(gen, 4)
            d["streams"] = max(d["streams"] or 0, sum(1 for x in b[3:7] if x)) or None
        elif t == 61 and n >= 2:
            if b[1] & 3:
                d["width"] = max(d["width"], 40)
        elif t == 191 and n >= 8:
            gen = max(gen, 5)
            d["mu"] = bool(b[2] & 0x08)
            d["streams"] = max(d["streams"] or 0, _streams(_u16(b, 4)))
        elif t == 192 and n >= 3:
            if b[0] == 1:
                d["width"] = 160 if b[2] and abs(b[2] - b[1]) == 8 else 80
            elif b[0] in (2, 3):
                d["width"] = 160
        elif ext == 35 and n >= 22:                         # HE (Wi-Fi 6)
            gen = max(gen, 6)
            d["streams"] = max(d["streams"] or 0, _streams(_u16(b, 18)))
        elif ext == 36 and n >= 7:                          # HE işletim: 6 GHz genişliği
            if b[3] & 0x02 and (freq_mhz or 0) >= 5925:
                q = 7 + (3 if b[2] & 0x40 else 0) + (1 if b[2] & 0x80 else 0)
                if len(b) > q + 1:
                    d["width"] = (20, 40, 80, 160)[b[q + 1] & 3]
        elif ext == 108:                                    # EHT (Wi-Fi 7)
            gen = max(gen, 7)
        elif ext == 106 and n >= 7:                         # EHT işletim: genişlik
            if b[1] & 1:
                d["width"] = {0: 20, 1: 40, 2: 80, 3: 160, 4: 320}.get(b[6] & 7, d["width"])
        elif t == 48 and n >= 8:
            d["cipher"] = CIPHER.get(b[5])
            q = 6
            q += 2 + 4 * _u16(b, q)
            if len(b) >= q + 2:
                cnt = _u16(b, q)
                akms = [b[q + 2 + 4 * i + 3] for i in range(cnt) if len(b) >= q + 6 + 4 * i]
                q += 2 + 4 * cnt
                if len(b) >= q + 2:
                    d["pmf"] = "required" if b[q] & 0x40 else "optional" if b[q] & 0x80 else "off"
        elif t == 11 and n >= 5:
            d["stations"], d["util"] = _u16(b, 0), round(b[2] * 100 / 255)
        elif t == 7 and n >= 2:
            c = b[:2].decode("ascii", "replace")
            d["country"] = c if c.isalpha() else None
        elif t == 70:
            d["k"] = True
        elif t == 54:
            d["r"] = True
        elif t == 127 and n >= 3:
            d["v"] = bool(b[2] & 0x08)
        elif t == 221 and b[:4] == b"\x00\x50\xf2\x04":
            d["wps"] = True
            q = 4
            while q + 4 <= len(b):
                at, ln = int.from_bytes(b[q:q + 2], "big"), int.from_bytes(b[q + 2:q + 4], "big")
                val = clean(b[q + 4:q + 4 + ln].decode("utf-8", "replace"), 64)
                q += 4 + ln
                key = {0x1021: "maker", 0x1023: "model", 0x1011: "device"}.get(at)
                if key and val:
                    d[key] = val
    if akms:
        names = list(dict.fromkeys(AKM.get(a, f"AKM {a}") for a in akms))
        base = {n.split(" ")[0] for n in names}
        d["security"] = "WPA2/WPA3" if {"WPA2", "WPA3"} <= base else names[0]
    d["gen"] = gen or None
    if gen and d["streams"]:
        # EHT haritası çözülmez; akış sayısı HE'den gelir
        d["max_rate"] = RATE.get((gen, d["width"]), 0) * d["streams"] or None
    return d


def gen_name(gen, freq_mhz=None):
    if not gen:
        return None
    if gen == 6 and (freq_mhz or 0) >= 5925:
        return "Wi-Fi 6E (802.11ax)"
    return {4: "Wi-Fi 4 (802.11n)", 5: "Wi-Fi 5 (802.11ac)", 6: "Wi-Fi 6 (802.11ax)", 7: "Wi-Fi 7 (802.11be)"}[gen]


def channel(mhz):
    if not mhz:
        return None
    if mhz == 2484:
        return 14
    if mhz < 2500:
        return (mhz - 2407) // 5
    if mhz < 5925:
        return (mhz - 5000) // 5
    return (mhz - 5950) // 5


class _Handle:
    def __enter__(self):
        if wifi._w is None:
            raise OSError("wlanapi")
        self.h, ver = wintypes.HANDLE(), wintypes.DWORD()
        if wifi._w.WlanOpenHandle(2, None, ctypes.byref(ver), ctypes.byref(self.h)) != 0:
            raise OSError("WlanOpenHandle")
        return self.h

    def __exit__(self, *e):
        wifi._w.WlanCloseHandle(self.h, None)


def interfaces(h):
    lst = ctypes.c_void_p()
    if wifi._w.WlanEnumInterfaces(h, None, ctypes.byref(lst)) != 0:
        return []
    try:
        n = ctypes.c_uint32.from_address(lst.value).value
        return [(wifi.GUID.from_buffer_copy(ctypes.string_at(lst.value + 8 + i * 532, 16)),
                 ctypes.wstring_at(lst.value + 8 + i * 532 + 16),
                 ctypes.c_uint32.from_address(lst.value + 8 + i * 532 + 528).value) for i in range(n)]
    finally:
        wifi._w.WlanFreeMemory(lst)


def nearby(rescan=False):
    """Görünen yayınlar, güçlüden zayıfa. rescan: önce yeni tarama ister (~4 sn)."""
    out = {}
    try:
        with _Handle() as h:
            ifs = interfaces(h)
            if rescan:
                for g, _d, _s in ifs:
                    wifi._w.WlanScan(h, ctypes.byref(g), None, None, None)
                time.sleep(4)
            for g, _desc, _s in ifs:
                lst = ctypes.c_void_p()
                if wifi._w.WlanGetNetworkBssList(h, ctypes.byref(g), None, 3, 0, None, ctypes.byref(lst)) != 0:
                    continue
                try:
                    n = ctypes.c_uint32.from_address(lst.value + 4).value
                    for i in range(n):
                        base = lst.value + 8 + i * 360
                        e = ctypes.string_at(base, 360)
                        off, sz = int.from_bytes(e[352:356], "little"), int.from_bytes(e[356:360], "little")
                        mhz = int.from_bytes(e[92:96], "little") // 1000
                        sl = min(32, int.from_bytes(e[:4], "little"))
                        # e[104:] — yetenek biti: 0x10 gizlilik (parola ister)
                        r = parse_ies(ctypes.string_at(base + off, sz) if sz and sz < 65536 else b"", mhz)
                        mac = ":".join(f"{x:02x}" for x in e[40:46])
                        r.update(id=mac, bssid=mac, ssid=clean(e[4:4 + sl].decode("utf-8", "replace"), 32),
                                 rssi=int.from_bytes(e[56:60], "little", signed=True), mhz=mhz,
                                 channel=channel(mhz), band=wifi.band(mhz * 1000))
                        out[mac] = r
                finally:
                    wifi._w.WlanFreeMemory(lst)
    except OSError:
        return []
    return sorted(out.values(), key=lambda r: -r["rssi"])


def radio_off():
    """Wi-Fi donanım / yazılım düğmesinden kapalı mı? → True / False / None (Wi-Fi yok)."""
    try:
        with _Handle() as h:
            for g, _d, _s in interfaces(h):
                raw = wifi._query(h, g, 4)                  # wlan_intf_opcode_radio_state
                if raw and len(raw) >= 16:
                    n = int.from_bytes(raw[:4], "little")
                    st = [(int.from_bytes(raw[8 + 12 * i:12 + 12 * i], "little"),
                           int.from_bytes(raw[12 + 12 * i:16 + 12 * i], "little")) for i in range(min(n, 8))]
                    if st:
                        return any(2 in x for x in st)
    except OSError:
        pass
    return None


_caps = None


def adapter_gen():
    """Bilgisayarın Wi-Fi kartının en yüksek kuşağı (netsh; dilden bağımsız: 802.11xx adları okunur)."""
    global _caps
    if _caps is None:
        try:
            out = subprocess.run(["netsh", "wlan", "show", "drivers"], capture_output=True, timeout=8,
                                 creationflags=subprocess.CREATE_NO_WINDOW).stdout.decode("utf-8", "replace")
        except (OSError, subprocess.SubprocessError):
            out = ""
        found = set(re.findall(r"802\.11(be|ax|ac|n)\b", out))
        _caps = next((g for k, g in (("be", 7), ("ax", 6), ("ac", 5), ("n", 4)) if k in found), 0)
    return _caps or None


def overlap(rows, me):
    """Bağlı kanalı paylaşan / çakışan başka ağların sayısı → (aynı ya da çakışan yayınlar)."""
    if not me or not me.get("mhz"):
        return []
    out = []
    for r in rows:
        if r["bssid"] == me["bssid"] or r["band"] != me["band"] or (r["ssid"] and r["ssid"] == me["ssid"]):
            continue
        if r["band"] == "2.4 GHz":
            hit = abs((r["channel"] or 0) - (me["channel"] or 0)) < 4
        else:
            hit = _block(r) & _block(me)
        if hit and r["rssi"] >= -82:
            out.append(r)
    return out


def _block(r):
    """Yayının kapladığı 20 MHz kanallar (5 / 6 GHz)."""
    n = max(1, (r.get("width") or 20) // 20)
    ch = r.get("channel") or 0
    base = 1 if r.get("band") == "6 GHz" else 149 if ch >= 149 else 36 if ch < 100 else 100
    i = (ch - base) // 4 // n * n
    return {base + 4 * (i + k) for k in range(n)}
