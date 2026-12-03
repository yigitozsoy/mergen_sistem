"""Wi-Fi bağlantısı (wlanapi; yönetici istemez): SSID, sinyal (dBm + %), bant / frekans, kanal, standart
(Wi-Fi 4/5/6/6E/7), bağlantı hızı, güvenlik. Konum izni kapalıysa Windows SSID / BSSID'i gizleyebilir → None."""
import ctypes
from ctypes import wintypes

PHY = {1: "FHSS", 2: "DSSS", 3: "IR", 4: "802.11a", 5: "802.11b", 6: "802.11g", 7: "802.11n (Wi-Fi 4)",
       8: "802.11ac (Wi-Fi 5)", 9: "802.11ad", 10: "802.11ax (Wi-Fi 6)", 11: "802.11be (Wi-Fi 7)"}
AUTH = {1: "Open", 2: "Shared", 3: "WPA", 4: "WPA-PSK", 6: "WPA2", 7: "WPA2-PSK", 8: "WPA3", 9: "WPA3-SAE",
        10: "OWE", 11: "WPA3"}

try:
    _w = ctypes.WinDLL("wlanapi")
except OSError:
    _w = None


class GUID(ctypes.Structure):
    _fields_ = [("b", ctypes.c_byte * 16)]


def _query(h, guid, opcode):
    size, data = wintypes.DWORD(), ctypes.c_void_p()
    if _w.WlanQueryInterface(h, ctypes.byref(guid), opcode, None, ctypes.byref(size), ctypes.byref(data), None) != 0:
        return None
    try:
        return ctypes.string_at(data, size.value)
    finally:
        _w.WlanFreeMemory(data)


def _bss(h, guid, ssid_raw, bssid):
    """Bağlı erişim noktasının frekansı (kHz) ve RSSI'si (dBm)."""
    lst = ctypes.c_void_p()
    ssid = ctypes.create_string_buffer(ssid_raw, 36)
    if _w.WlanGetNetworkBssList(h, ctypes.byref(guid), ssid, 1, 1, None, ctypes.byref(lst)) != 0:
        if _w.WlanGetNetworkBssList(h, ctypes.byref(guid), ssid, 1, 0, None, ctypes.byref(lst)) != 0:
            return None, None
    try:
        n = ctypes.c_uint32.from_address(lst.value + 4).value
        for i in range(n):
            base = lst.value + 8 + i * 360
            e = ctypes.string_at(base, 360)
            if e[40:46] == bssid:
                rssi = int.from_bytes(e[56:60], "little", signed=True)
                freq = int.from_bytes(e[92:96], "little")
                return freq, rssi
        return None, None
    finally:
        _w.WlanFreeMemory(lst)


def band(freq_khz):
    if not freq_khz:
        return None
    mhz = freq_khz / 1000
    return "2.4 GHz" if mhz < 3000 else ("5 GHz" if mhz < 5925 else "6 GHz")


def quality_text(dbm):
    if dbm is None:
        return None
    return "excellent" if dbm >= -55 else "good" if dbm >= -67 else "fair" if dbm >= -75 else "weak"


def info():
    """→ [{adapter, state, ssid, bssid, signal_pct, rssi_dbm, freq_mhz, band, channel, phy, rx_mbps, tx_mbps, auth}]"""
    if _w is None:
        return []
    h, ver = wintypes.HANDLE(), wintypes.DWORD()
    if _w.WlanOpenHandle(2, None, ctypes.byref(ver), ctypes.byref(h)) != 0:
        return []
    out = []
    try:
        lst = ctypes.c_void_p()
        if _w.WlanEnumInterfaces(h, None, ctypes.byref(lst)) != 0:
            return []
        try:
            n = ctypes.c_uint32.from_address(lst.value).value
            for i in range(n):
                base = lst.value + 8 + i * 532
                guid = GUID.from_buffer_copy(ctypes.string_at(base, 16))
                desc = ctypes.wstring_at(base + 16)
                state = ctypes.c_uint32.from_address(base + 528).value
                d = {"adapter": desc, "state": "connected" if state == 1 else "disconnected"}
                c = _query(h, guid, 7)                    # wlan_intf_opcode_current_connection
                if c and state == 1 and len(c) >= 604:
                    slen = int.from_bytes(c[520:524], "little")
                    d["profile"] = c[8:520].decode("utf-16-le", "replace").split("\0")[0] or None
                    d["ssid"] = c[524:524 + slen].decode("utf-8", "replace") or None
                    bssid = c[560:566]
                    d["bssid"] = ":".join(f"{b:02x}" for b in bssid) if any(bssid) else None
                    d["phy"] = PHY.get(int.from_bytes(c[568:572], "little"))
                    d["signal_pct"] = int.from_bytes(c[576:580], "little")
                    d["rx_mbps"] = int.from_bytes(c[580:584], "little") // 1000 or None
                    d["tx_mbps"] = int.from_bytes(c[584:588], "little") // 1000 or None
                    d["auth"] = AUTH.get(int.from_bytes(c[596:600], "little"))
                    r = _query(h, guid, 0x10000102)       # wlan_intf_opcode_rssi
                    d["rssi_dbm"] = int.from_bytes(r[:4], "little", signed=True) if r and len(r) >= 4 else None
                    ch = _query(h, guid, 8)               # wlan_intf_opcode_channel_number
                    d["channel"] = int.from_bytes(ch[:4], "little") if ch else None
                    if any(bssid):
                        freq, rssi = _bss(h, guid, c[520:556], bssid)
                        d["freq_mhz"] = freq // 1000 if freq else None
                        d["band"] = band(freq)
                        if d["rssi_dbm"] is None:
                            d["rssi_dbm"] = rssi
                    if d.get("band") is None and d.get("channel"):
                        d["band"] = "2.4 GHz" if d["channel"] <= 14 and "ax" not in (d["phy"] or "") else None
                    if d.get("band") == "6 GHz" and d.get("phy", "").startswith("802.11ax"):
                        d["phy"] = "802.11ax (Wi-Fi 6E)"
                out.append(d)
        finally:
            _w.WlanFreeMemory(lst)
    finally:
        _w.WlanCloseHandle(h, None)
    return out
