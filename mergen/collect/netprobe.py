"""Ağ sondaları (yönetici istemez): ping / yol izleme (IcmpSendEcho), ARP, DNS sorgusu, TCP, küçük HTTP, SSDP / UPnP.

Hepsi salt okunur ve kısa zaman aşımlıdır; hata → None / boş. Modeme parola gönderilmez, ayar değiştirilmez.
Ağdan gelen metin (cihaz adı, sayfa başlığı) güvenilmezdir: `clean()` ile sadeleştirilir, XML düzenli ifadeyle okunur,
UPnP adresi yalnızca cevabı veren cihazın kendisiyse izlenir."""
import concurrent.futures as cf
import ctypes
import ipaddress
import random
import re
import socket
import ssl
import struct
import time
from ctypes import wintypes
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from urllib.parse import urljoin, urlsplit

try:
    _ip = ctypes.WinDLL("iphlpapi")
    _ip.IcmpCreateFile.restype = wintypes.HANDLE
    _ip.IcmpCloseHandle.argtypes = [wintypes.HANDLE]
    _ip.IcmpSendEcho.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.WORD, ctypes.c_void_p,
                                 ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD]
    _ip.IcmpSendEcho.restype = wintypes.DWORD
except (OSError, AttributeError):
    _ip = None


class _OPT(ctypes.Structure):
    _fields_ = [("ttl", ctypes.c_ubyte), ("tos", ctypes.c_ubyte), ("flags", ctypes.c_ubyte),
                ("size", ctypes.c_ubyte), ("data", ctypes.c_void_p)]


def clean(s, limit=120):
    """Ağdan gelen metin: denetim karakterleri ve etiket işaretleri atılır (arayüz zengin metin sanmasın)."""
    s = "".join(c if c.isprintable() else " " for c in str(s or ""))
    return " ".join(s.replace("<", " ").replace(">", " ").split())[:limit]


def is_private(ip):
    """Ev / iş yeri içi adres mi (192.168 / 10 / 172.16–31)? 100.64/10 operatörün paylaşımlı adresidir, sayılmaz."""
    try:
        a = ipaddress.IPv4Address(ip)
    except ValueError:
        return False
    return any(a in n for n in _PRIV)


def is_cgnat(ip):
    try:
        return ipaddress.IPv4Address(ip) in _CGN
    except ValueError:
        return False


_PRIV = [ipaddress.ip_network(x) for x in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
_CGN = ipaddress.ip_network("100.64.0.0/10")


# ------------------------------------------------------------------------------------------------ ping / yol
def echo(ip, timeout=1000, ttl=128, size=32, df=False):
    """Tek yankı → {"status", "ip", "ms"} ; status 0 = cevap, 11013 = süre doldu (ara durak), 11009 = paket büyük."""
    if _ip is None:
        return {"status": -1, "ip": None, "ms": None}
    h = _ip.IcmpCreateFile()
    try:
        data = ctypes.create_string_buffer(b"m" * size, size)
        opt = _OPT(ttl, 0, 2 if df else 0, 0, None)
        buf = ctypes.create_string_buffer(size + 256)
        dst = struct.unpack("<I", socket.inet_aton(ip))[0]
        t0 = time.perf_counter()
        n = _ip.IcmpSendEcho(h, dst, data, size, ctypes.byref(opt), buf, len(buf), timeout)
        ms = (time.perf_counter() - t0) * 1000
        if not n:
            return {"status": -1, "ip": None, "ms": None}
        addr, status, rtt = struct.unpack_from("<4sII", buf.raw, 0)
        return {"status": status, "ip": socket.inet_ntoa(addr), "ms": round(ms if ms < rtt + 3 else rtt, 1)}
    except OSError:
        return {"status": -1, "ip": None, "ms": None}
    finally:
        _ip.IcmpCloseHandle(h)


def ping(ip, count=4, timeout=800, gap=0.08):
    """→ {sent, got, loss, min, avg, max, jitter}"""
    times = []
    echo(ip, min(timeout, 600))         # ısınma (ARP, Wi-Fi uykusu); sayılmaz
    for i in range(count):
        r = echo(ip, timeout)
        if r["status"] == 0:
            times.append(r["ms"])
        if i < count - 1:
            time.sleep(gap)
    return stats(times, count)


def stats(times, sent):
    out = {"sent": sent, "got": len(times), "loss": round(100 * (sent - len(times)) / sent) if sent else 0,
           "min": None, "avg": None, "max": None, "jitter": None}
    if times:
        out.update(min=min(times), avg=round(sum(times) / len(times), 1), max=max(times))
        d = [abs(b - a) for a, b in zip(times, times[1:])]
        out["jitter"] = round(sum(d) / len(d), 1) if d else 0.0
    return out


def trace(ip="1.1.1.1", hops=8, timeout=700):
    """Yol izleme, duraklar aynı anda sorulur → [{"hop", "ip", "ms"}] (cevapsız durak ip=None)."""
    def one(ttl):
        for _ in range(2):
            r = echo(ip, timeout, ttl)
            if r["ip"]:
                break
        ok = r["status"] in (0, 11013)
        return {"hop": ttl, "ip": r["ip"] if ok else None, "ms": r["ms"] if ok else None, "end": r["status"] == 0}
    with cf.ThreadPoolExecutor(hops) as ex:
        rows = list(ex.map(one, range(1, hops + 1)))
    out = []
    for r in rows:
        out.append(r)
        if r["end"]:
            break
    while out and out[-1]["ip"] is None:
        out.pop()
    return out


def path_mtu(ip="1.1.1.1"):
    """Parçalanmadan geçen en büyük paket (bayt); ölçülemezse None."""
    if echo(ip, 900, size=1172, df=True)["status"] != 0:
        return None
    lo, hi = 1200, 1500
    while lo < hi:
        mid = (lo + hi + 1) // 2
        ok = any(echo(ip, 700, size=mid - 28, df=True)["status"] == 0 for _ in range(2))
        lo, hi = (mid, hi) if ok else (lo, mid - 1)
    return lo


# ------------------------------------------------------------------------------------------------ ARP
def arp(ip):
    """Aynı ağdaki cihazın MAC adresi (SendARP); yoksa None."""
    if _ip is None:
        return None
    try:
        mac, n = (ctypes.c_ubyte * 8)(), wintypes.ULONG(6)
        dst = struct.unpack("<I", socket.inet_aton(ip))[0]
        if _ip.SendARP(wintypes.DWORD(dst), wintypes.DWORD(0), ctypes.byref(mac), ctypes.byref(n)) != 0 or n.value != 6:
            return None
        return ":".join(f"{b:02x}" for b in mac[:6])
    except OSError:
        return None


def arp_table():
    """Windows'un bildiği komşular → [{"ip", "mac", "ifindex"}] (yayın / çok noktaya yayın adresleri hariç)."""
    if _ip is None:
        return []
    size = wintypes.ULONG(0)
    _ip.GetIpNetTable(None, ctypes.byref(size), False)
    if not size.value:
        return []
    buf = ctypes.create_string_buffer(size.value + 1024)
    size = wintypes.ULONG(len(buf))
    if _ip.GetIpNetTable(buf, ctypes.byref(size), False) != 0:
        return []
    out = []
    for i in range(struct.unpack_from("<I", buf, 0)[0]):
        idx, ln, phys, addr, typ = struct.unpack_from("<II8s4sI", buf, 4 + i * 24)
        mac = phys[:6]
        ip = socket.inet_ntoa(addr)
        if ln == 6 and typ in (3, 4) and not mac[0] & 1 and any(mac):
            out.append({"ip": ip, "mac": ":".join(f"{b:02x}" for b in mac), "ifindex": idx})
    return out


# ------------------------------------------------------------------------------------------------ DNS / TCP / HTTP
def dns_query(server, name, timeout=1.5, qtype=1):
    """Belirli bir sunucuya DNS sorusu → {"ok", "ms", "ips", "error"}."""
    fam = socket.AF_INET6 if ":" in server else socket.AF_INET
    tid = random.randrange(65536)
    q = struct.pack(">HHHHHH", tid, 0x0100, 1, 0, 0, 0)
    q += b"".join(bytes([len(p)]) + p.encode("ascii") for p in name.split(".")) + b"\0" + struct.pack(">HH", qtype, 1)
    t0 = time.perf_counter()
    try:
        with socket.socket(fam, socket.SOCK_DGRAM) as s:
            s.settimeout(timeout)
            s.connect((server, 53))
            s.send(q)
            while True:
                d = s.recv(2048)
                if len(d) >= 12 and struct.unpack_from(">H", d)[0] == tid:
                    break
                if time.perf_counter() - t0 > timeout:
                    raise TimeoutError
    except TimeoutError:
        return {"ok": False, "ms": None, "ips": [], "error": "timeout"}
    except OSError:
        return {"ok": False, "ms": None, "ips": [], "error": "unreachable"}
    ms = round((time.perf_counter() - t0) * 1000, 1)
    rcode, ips = parse_dns(d)
    return {"ok": rcode == 0 and bool(ips), "ms": ms, "ips": ips,
            "error": None if rcode == 0 else {2: "servfail", 3: "nxdomain", 5: "refused"}.get(rcode, f"rcode{rcode}")}


def parse_dns(d):
    """Cevap paketinden (rcode, [A adresleri]). Bozuk pakette fırlatmaz."""
    try:
        _t, flags, qd, an, _ns, _ar = struct.unpack_from(">HHHHHH", d)

        def skip(p):
            while True:
                n = d[p]
                if n == 0:
                    return p + 1
                if n & 0xC0:
                    return p + 2
                p += n + 1
        p = 12
        for _ in range(qd):
            p = skip(p) + 4
        ips = []
        for _ in range(an):
            p = skip(p)
            typ, _c, _ttl, ln = struct.unpack_from(">HHIH", d, p)
            p += 10
            if typ == 1 and ln == 4:
                ips.append(socket.inet_ntoa(d[p:p + 4]))
            p += ln
        return flags & 15, ips
    except (IndexError, struct.error, OSError):
        return -1, []


def tcp(host, port, timeout=1.5):
    """Bağlantı süresi (ms) ya da None."""
    t0 = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout):
            return round((time.perf_counter() - t0) * 1000, 1)
    except OSError:
        return None


_tls = ssl.create_default_context()         # yalnızca yerel modem sayfaları: kendi imzalı sertifikaları olur
_tls.check_hostname = False
_tls.verify_mode = ssl.CERT_NONE


def http(url, timeout=4, limit=150_000, method="GET", body=None, headers=None, verify=False):
    """Yönlendirme izlemeyen küçük HTTP → {"status", "headers", "text"} ya da None. Vekil sunucu kullanılmaz.
    verify=False yalnızca yerel modem sayfaları içindir."""
    u = urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        return None
    try:
        if u.scheme == "https":
            c = HTTPSConnection(u.hostname, u.port, timeout=timeout,
                                context=ssl.create_default_context() if verify else _tls)
        else:
            c = HTTPConnection(u.hostname, u.port, timeout=timeout)
        try:
            c.request(method, (u.path or "/") + (f"?{u.query}" if u.query else ""), body,
                      {"User-Agent": "Mozilla/5.0", "Connection": "close", **(headers or {})})
            r = c.getresponse()
            return {"status": r.status, "headers": {k.lower(): v for k, v in r.getheaders()},
                    "text": r.read(limit).decode("utf-8", "replace")}
        finally:
            c.close()
    except (OSError, HTTPException, ValueError):
        return None


# ------------------------------------------------------------------------------------------------ SSDP / UPnP
def ssdp(targets=("239.255.255.250",), local_ip=None, wait=2.5):
    """UPnP cihaz duyurularını dinler → {ip: {"locations": [...], "server"}}. Adresi cevaplayandan farklı olan atılır."""
    out = {}
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    except OSError:
        return out
    with s:
        try:
            if local_ip:
                s.bind((local_ip, 0))
            for dst in targets:
                for st in ("upnp:rootdevice", "ssdp:all"):
                    s.sendto(("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\n"
                              f"MX: 1\r\nST: {st}\r\n\r\n").encode(), (dst, 1900))
        except OSError:
            pass
        end = time.monotonic() + wait
        while (left := end - time.monotonic()) > 0:
            s.settimeout(left)
            try:
                d, (ip, _p) = s.recvfrom(4096)
            except OSError:
                break
            h = dict(re.findall(r"(?im)^([\w.-]+):[ \t]*([^\r\n]*)", d.decode("latin-1")))
            h = {k.lower(): v.strip() for k, v in h.items()}
            e = out.setdefault(ip, {"locations": [], "server": clean(h.get("server"))})
            loc = h.get("location") or ""
            try:
                same = urlsplit(loc).hostname == ip
            except ValueError:
                same = False
            if same and loc not in e["locations"] and len(e["locations"]) < 4:
                e["locations"].append(loc)
    return out


def _tag(xml, name):
    m = re.search(rf"<{name}>([^<]*)</{name}>", xml)
    return clean(m.group(1)) if m else ""


def upnp_describe(loc):
    """Cihaz tanım dosyası → {"name", "maker", "model", "number", "desc", "services": [(tür, denetim adresi)]}."""
    r = http(loc, 3)
    if not r or r["status"] != 200:
        return None
    x = r["text"]
    sv = []
    for block in re.findall(r"(?s)<service>(.*?)</service>", x)[:40]:
        typ, ctl = _tag(block, "serviceType"), _tag(block, "controlURL")
        url = urljoin(loc, ctl)
        if typ and ctl and urlsplit(url).hostname == urlsplit(loc).hostname:
            sv.append((typ, url))
    return {"name": _tag(x, "friendlyName"), "maker": _tag(x, "manufacturer"), "maker_url": _tag(x, "manufacturerURL"),
            "model": _tag(x, "modelName"), "number": _tag(x, "modelNumber"), "desc": _tag(x, "modelDescription"),
            "type": _tag(x, "deviceType"), "services": sv}


READ_ACTIONS = {"GetStatusInfo", "GetExternalIPAddress", "GetConnectionTypeInfo", "GetCommonLinkProperties",
                "GetTotalBytesReceived", "GetTotalBytesSent", "GetNATRSIPStatus"}


def upnp_read(url, service, action):
    """Yalnızca okuma eylemleri (beyaz liste) → {New…: değer} ya da {}."""
    if action not in READ_ACTIONS:
        raise ValueError(action)
    body = ('<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
            's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
            f'<u:{action} xmlns:u="{service}"/></s:Body></s:Envelope>')
    r = http(url, 3, 20_000, "POST", body.encode(), {"Content-Type": 'text/xml; charset="utf-8"',
                                                     "SOAPAction": f'"{service}#{action}"'})
    if not r or r["status"] != 200:
        return {}
    return {k: clean(v) for k, v in re.findall(r"<(New\w+)>([^<]*)</New", r["text"])}


def upnp_mappings(url, service, limit=64):
    """Router'ın UPnP ile açtığı kapı yönlendirmeleri (GetGenericPortMappingEntry, yalnızca okuma; sıra sonu 713 hatası)
    → [{"external", "protocol", "internal", "client", "enabled", "desc", "remote", "lease"}]."""
    out = []
    for i in range(limit):
        body = ('<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
                's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
                f'<u:GetGenericPortMappingEntry xmlns:u="{service}"><NewPortMappingIndex>{i}</NewPortMappingIndex>'
                '</u:GetGenericPortMappingEntry></s:Body></s:Envelope>')
        r = http(url, 3, 20_000, "POST", body.encode(), {"Content-Type": 'text/xml; charset="utf-8"',
                                                         "SOAPAction": f'"{service}#GetGenericPortMappingEntry"'})
        if not r or r["status"] != 200:
            break
        v = {k: clean(x) for k, x in re.findall(r"<(New\w+)>([^<]*)</New", r["text"])}
        try:
            out.append({"external": int(v.get("NewExternalPort") or 0), "protocol": (v.get("NewProtocol") or "").upper(),
                        "internal": int(v.get("NewInternalPort") or 0), "client": v.get("NewInternalClient") or "",
                        "enabled": v.get("NewEnabled", "1") in ("1", "true"), "desc": v.get("NewPortMappingDescription") or "",
                        "remote": v.get("NewRemoteHost") or "", "lease": int(v.get("NewLeaseDuration") or 0)})
        except ValueError:
            continue
    return out


def open_ports(ip, ports, timeout=0.6):
    with cf.ThreadPoolExecutor(len(ports)) as ex:
        return [p for p, ms in zip(ports, ex.map(lambda p: tcp(ip, p, timeout), ports)) if ms is not None]


def default_proxy():
    """Windows vekil sunucusu (HKCU) → "adres:kapı" ya da None."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Internet Settings") as k:
            if winreg.QueryValueEx(k, "ProxyEnable")[0]:
                return str(winreg.QueryValueEx(k, "ProxyServer")[0]) or None
    except OSError:
        pass
    return None
