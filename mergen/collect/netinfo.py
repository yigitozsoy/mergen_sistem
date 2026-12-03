"""Ağ bilgileri: bağdaştırıcılar (ipconfig /all karşılığı), modem / router, ağdaki cihazlar, kopma geçmişi.

Salt okunur, yönetici istemez. Modem parolası istenmez; yalnızca cihazların şifresiz verdiği bilgiler okunur
(UPnP tanımı, giriş sayfasındaki model adı, Wi-Fi duyurusu)."""
import concurrent.futures as cf
import datetime
import ipaddress
import re
import socket
import xml.etree.ElementTree as ET

from ..config import log_error
from . import netprobe as P
from . import wifi, wlan, wmi

VIRTUAL = re.compile(r"virtual|hyper-v|vmware|virtualbox|wi-fi direct|loopback|kernel debug|tap-|wintun|wireguard|"
                     r"virtnet|npcap|miniport|bluetooth", re.I)
VPN = re.compile(r"tap-|wintun|wireguard|openvpn|vpn|fortinet|cisco anyconnect|nordlynx|tailscale|zerotier|warp", re.I)


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------------------------------------ bağdaştırıcılar
def adapters():
    """Her ağ bağdaştırıcısı; internete çıkan (varsayılan yolu en öncelikli) `primary`."""
    cfg = {c.get("InterfaceIndex"): c for c in wmi.query("SELECT * FROM Win32_NetworkAdapterConfiguration")}
    net = {a.get("InterfaceIndex"): a for a in wmi.query(
        "SELECT InterfaceIndex,NetConnectionID,NetConnectionStatus,NetEnabled,ConfigManagerErrorCode,PNPDeviceID "
        "FROM Win32_NetworkAdapter WHERE NetConnectionID IS NOT NULL")}
    ns = "root\\StandardCimv2"
    adv = {a.get("InterfaceIndex"): a for a in wmi.query(
        "SELECT InterfaceIndex,Name,InterfaceDescription,TransmitLinkSpeed,ReceiveLinkSpeed,DriverVersionString,DriverDate,"
        "DriverProvider,FullDuplex,HardwareInterface,PermanentAddress,MtuSize,MediaConnectState,InterfaceAdminStatus,"
        "NdisPhysicalMedium,Virtual FROM MSFT_NetAdapter", ns, quiet=True)}
    ipif = {a.get("InterfaceIndex"): a for a in wmi.query(
        "SELECT InterfaceIndex,InterfaceMetric,NlMtu FROM MSFT_NetIPInterface WHERE AddressFamily=2", ns, quiet=True)}
    stat = {a.get("Name"): a for a in wmi.query(
        "SELECT Name,ReceivedBytes,SentBytes,ReceivedPacketErrors,OutboundPacketErrors,ReceivedDiscardedPackets "
        "FROM MSFT_NetAdapterStatisticsSettingData", ns, quiet=True)}
    routes = [r for r in wmi.query("SELECT InterfaceIndex,NextHop,RouteMetric FROM MSFT_NetRoute WHERE "
                                   "DestinationPrefix='0.0.0.0/0'", ns, quiet=True)]
    best = None
    for r in routes:
        m = (_int(r.get("RouteMetric")) or 0) + (_int((ipif.get(r.get("InterfaceIndex")) or {}).get("InterfaceMetric")) or 0)
        if r.get("InterfaceIndex") in cfg and (best is None or m < best[0]):
            best = (m, r.get("InterfaceIndex"), r.get("NextHop"))
    out = []
    for idx in set(net) | set(adv):
        c, n, a = cfg.get(idx) or {}, net.get(idx) or {}, adv.get(idx) or {}
        desc = wmi.clean(a.get("InterfaceDescription") or c.get("Description")) or "—"
        name = a.get("Name") or n.get("NetConnectionID") or desc
        ips = [x for x in c.get("IPAddress") or [] if x]
        v4 = [(x, m) for x, m in zip(ips, c.get("IPSubnet") or []) if ":" not in x]
        gws = [g for g in c.get("DefaultIPGateway") or [] if g]
        sp, rs = _int(a.get("TransmitLinkSpeed")), _int(a.get("ReceiveLinkSpeed"))
        err = _int(n.get("ConfigManagerErrorCode")) or 0
        is_wifi = _int(a.get("NdisPhysicalMedium")) == 9 or bool(re.search(r"wi-?fi|wireless|802\.11", desc, re.I))
        virt = bool(VIRTUAL.search(desc)) or a.get("Virtual") is True
        st = stat.get(name) or {}
        lease = _lease(c.get("SettingID")) if c.get("DHCPEnabled") and v4 else (None, None)
        up = n.get("NetConnectionStatus") == 2 or a.get("MediaConnectState") == 1
        out.append({
            "index": idx, "name": name, "desc": desc, "wifi": is_wifi and not virt, "virtual": virt,
            "vpn": bool(VPN.search(desc)), "connected": bool(up and err == 0),
            "disabled": err == 22,
            "error": err if err not in (0, 22) else 0, "primary": bool(best and best[1] == idx),
            "mac": (c.get("MACAddress") or "").lower() or None,
            "ipv4": [x for x, _m in v4], "mask": v4[0][1] if v4 else None,
            "ipv6": [x for x in ips if ":" in x],
            "gateway": next((g for g in gws if ":" not in g), None), "gateway6": next((g for g in gws if ":" in g), None),
            "dns": [x for x in c.get("DNSServerSearchOrder") or [] if x], "dhcp": bool(c.get("DHCPEnabled")),
            "dhcp_server": c.get("DHCPServer"), "lease_from": lease[0], "lease_to": lease[1], "suffix": c.get("DNSDomain"),
            "speed": sp if up and sp and sp < 2 ** 60 else None, "rx_speed": rs if up and rs and rs < 2 ** 60 else None,
            "duplex": a.get("FullDuplex") if up else None,
            "driver": wmi.clean(a.get("DriverVersionString")), "driver_by": wmi.clean(a.get("DriverProvider")),
            "driver_date": wmi.clean(a.get("DriverDate")),
            "metric": _int((ipif.get(idx) or {}).get("InterfaceMetric")), "mtu": _int((ipif.get(idx) or {}).get("NlMtu")),
            "rx": _int(st.get("ReceivedBytes")), "tx": _int(st.get("SentBytes")),
            "rx_err": _int(st.get("ReceivedPacketErrors")), "tx_err": _int(st.get("OutboundPacketErrors")),
            "pnp": n.get("PNPDeviceID")})
    out.sort(key=lambda x: (not x["primary"], not x["connected"], x["virtual"], x["name"]))
    return out


def _lease(guid):
    """IP kirasının son yenilenmesi / sonu (yerel saat). ipconfig ilk alınma saatini gösterir, o yüzden farklı olabilir."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            rf"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces\{guid}") as k:
            return tuple(datetime.datetime.fromtimestamp(winreg.QueryValueEx(k, n)[0]).isoformat(" ", "minutes")
                         for n in ("LeaseObtainedTime", "LeaseTerminatesTime"))
    except (OSError, ValueError, OverflowError, TypeError):
        return None, None


def primary(ads):
    return next((a for a in ads if a["primary"]), None)


# ------------------------------------------------------------------------------------------------ modem / router
# Model adından bilinen ve cihazın kendisinin bildirmediği bilgiler: (desen, toplam sınıf, kablo girişi Mb/s)
MODELS = [
    (r"deco (e4|m4r? ?v1|e3)", "AC1200", 100), (r"deco m4", "AC1200", 1000), (r"deco m5", "AC1300", 1000),
    (r"deco s4", "AC1200", 1000), (r"deco s7", "AC1900", 1000), (r"deco x20", "AX1800", 1000),
    (r"deco x50", "AX3000", 1000), (r"deco x55", "AX3000", 1000), (r"deco x60", "AX3000", 1000),
    (r"deco x90", "AX6600", 2500), (r"deco be65", "BE9300", 2500),
]


def class_gen(text):
    """"AX1800" gibi sınıf adından (kuşak, sınıf)."""
    m = re.search(r"\b(N|AC|AX|AXE|BE)(\d{3,5})\b", text or "")
    return ({"N": 4, "AC": 5, "AX": 6, "AXE": 6, "BE": 7}[m.group(1)], m.group(0)) if m else (None, None)


def line_type(text):
    t = (text or "").upper()
    if re.search(r"GPON|ONT\b|FIBER|FIBRE", t):
        return "fiber"
    if re.search(r"VDSL|ADSL|XDSL|DSL MODEM", t):
        return "dsl"
    if re.search(r"DOCSIS|CABLE MODEM|EUROPACKET", t):
        return "cable"
    if re.search(r"\bLTE\b|\b5G (ROUTER|CPE)|\b4G\b", t):
        return "mobile"
    return None


def parse_login_page(html):
    """Giriş sayfasından model bilgisi (parolasız): başlık, modelName / modelDesc değişkenleri."""
    def var(n):
        m = re.search(rf"""\b{n}\s*[=:]\s*["']([^"'<>]{{2,80}})["']""", html)
        return P.clean(m.group(1), 80) if m else ""
    m = re.search(r"(?is)<title[^>]*>(.{1,100}?)</title>", html)
    title = P.clean(m.group(1), 80) if m else ""
    maker = next((k for k in ("TP-Link", "Zyxel", "Huawei", "ZTE", "ASUS", "Netgear", "Keenetic", "AirTies", "D-Link",
                              "MikroTik", "FRITZ!Box", "Ubiquiti", "Xiaomi", "Tenda", "Linksys", "Technicolor",
                              "Sagemcom", "Arris", "Cisco", "Fortinet") if k.lower() in html.lower()), "")
    return {"title": title, "model": var("modelName") or var("ModelName") or var("productName"),
            "desc": var("modelDesc") or var("productDesc"), "maker": maker}


PORTS = (21, 22, 23, 53, 80, 443, 7547, 8080)
BOGUS_MAKERS = ("justin maggard", "miniupnp")


def router(ip, gateway=False, ssdp=None, bss=(), full=True):
    """Bir modem / router hakkında şifresiz öğrenilebilen her şey."""
    d = {"ip": ip, "gateway": gateway, "mac": P.arp(ip) if gateway else None, "ping": P.ping(ip, 3, 600),
         "maker": "", "model": "", "desc": "", "class": None, "gen": None, "gen_src": None, "line": None,
         "lan_mbps": None, "wan_ip": None, "wan_uptime": None, "wan_status": None, "wan_type": None, "nat": None,
         "wan_rx": None, "wan_tx": None, "upnp": False, "web": None, "ports": [], "bss": [], "server": ""}
    info = (ssdp or {}).get(ip) or {}
    d["server"] = info.get("server") or ""
    for loc in info.get("locations", []):
        u = P.upnp_describe(loc)
        if not u:
            continue
        igd = "InternetGatewayDevice" in u["type"]
        if u["maker"].lower() not in BOGUS_MAKERS:
            d["maker"] = d["maker"] or u["maker"]
        if igd:
            d["upnp"] = True
            d["model"] = u["model"] or u["name"] or d["model"]
            d["desc"] = d["desc"] or u["desc"]
            _igd(d, u["services"])
        else:
            # medya sunucusu duyurusu: adında model yazar (ör. VX231), üretici alanı yazılımınki olabilir
            d["model"] = d["model"] or u["name"]
            if "tp-link" in (u.get("maker_url") or "").lower():
                d["maker"] = d["maker"] or "TP-Link"
    if full:
        d["ports"] = P.open_ports(ip, PORTS)
        for url in [f"http://{ip}/"] * (80 in d["ports"]) + [f"https://{ip}/"] * (443 in d["ports"]):
            r = P.http(url, 4)
            if not r:
                continue
            d["web"] = url
            w = parse_login_page(r["text"])
            d["maker"] = d["maker"] or w["maker"]
            d["model"] = w["model"] or d["model"] or w["title"]
            d["desc"] = w["desc"] or d["desc"]
            break
    # Wi-Fi duyurusu: aynı cihazın yayınları (MAC'in üst 5 baytı) ya da WPS'teki aynı model adı
    for b in bss:
        same_mac = d["mac"] and _near_mac(b["bssid"], d["mac"])
        same_model = d["model"] and b.get("model") and (d["model"].lower() == b["model"].lower())
        if same_mac or same_model:
            d["bss"].append(b)
    for b in d["bss"]:
        if b.get("model"):
            if d["mac"] and _near_mac(b["bssid"], d["mac"]):
                d["model"] = b["model"]
            d["maker"] = b.get("maker") or d["maker"]
            break
    if d["maker"].upper() == "TP-LINK":
        d["maker"] = "TP-Link"
    text = f"{d['maker']} {d['model']} {d['desc']}"
    gen, cls = class_gen(text)
    for pat, c, lan in MODELS:
        if re.search(pat, d["model"], re.I):
            d["lan_mbps"] = lan
            gen2, cls = class_gen(c)
            gen = gen or gen2
            break
    seen = max((b["gen"] or 0 for b in d["bss"]), default=0)
    d["gen"], d["gen_src"] = (seen, "air") if seen and seen >= (gen or 0) else (gen, "model") if gen else (None, None)
    d["class"], d["line"] = cls, line_type(text)
    return d


def _near_mac(a, b):
    """Aynı kutunun iki MAC'i mi? Yayın MAC'leri kablo MAC'inden birkaç sayı uzaktır (ilk bayt yerel bitli olabilir)."""
    try:
        x, y = (int(m.replace(":", ""), 16) for m in (a, b))
    except ValueError:
        return False
    return abs((x & 0xFCFFFFFFFFFF) - (y & 0xFCFFFFFFFFFF)) <= 16


def _igd(d, services):
    for typ, url in services:
        if "WANIPConnection" in typ or "WANPPPConnection" in typ:
            s = P.upnp_read(url, typ, "GetStatusInfo")
            if not s:
                continue
            d["wan_status"], d["wan_uptime"] = s.get("NewConnectionStatus"), _int(s.get("NewUptime"))
            d["wan_ip"] = P.upnp_read(url, typ, "GetExternalIPAddress").get("NewExternalIPAddress") or None
            d["wan_type"] = "PPPoE" if "PPP" in typ else (P.upnp_read(url, typ, "GetConnectionTypeInfo")
                                                           .get("NewConnectionType") or None)
            n = P.upnp_read(url, typ, "GetNATRSIPStatus").get("NewNATEnabled")
            d["nat"] = None if n is None else n == "1"
        elif "WANCommonInterfaceConfig" in typ:
            d["wan_rx"] = _int(P.upnp_read(url, typ, "GetTotalBytesReceived").get("NewTotalBytesReceived"))
            d["wan_tx"] = _int(P.upnp_read(url, typ, "GetTotalBytesSent").get("NewTotalBytesSent"))


def local_hops(hops):
    """Yol izlemeden evin içindeki duraklar (bilgisayardan sonra, operatörden önce)."""
    out = []
    for h in hops:
        if h["ip"] is None or not P.is_private(h["ip"]):
            break
        out.append(h["ip"])
    return out


def routers(ads=None, hops=None, bss=None):
    ads = ads if ads is not None else adapters()
    a = primary(ads)
    if not a or not a["gateway"]:
        return []
    gw = a["gateway"]
    hops = P.trace() if hops is None else hops
    bss = wlan.nearby() if bss is None else bss
    ips = list(dict.fromkeys([gw] + local_hops(hops)))[:4]
    found = P.ssdp(tuple(["239.255.255.250"] + ips), (a["ipv4"] or [None])[0])
    with cf.ThreadPoolExecutor(4) as ex:
        return list(ex.map(lambda ip: router(ip, ip == gw, found, bss), ips))


# ------------------------------------------------------------------------------------------------ ağdaki cihazlar
def _name(ip):
    try:
        return P.clean(socket.gethostbyaddr(ip)[0], 60)
    except OSError:
        return ""


def devices(ads=None, scan=False):
    """Yerel ağdaki cihazlar. scan=True: alt ağdaki adresler tek tek sorulur (yalnızca istenince, en çok 254)."""
    ads = ads if ads is not None else adapters()
    a = primary(ads)
    if not a or not a["ipv4"]:
        return []
    me = a["ipv4"][0]
    net = ipaddress.ip_network(f"{me}/{a['mask'] or '255.255.255.0'}", strict=False)
    if net.prefixlen < 24:
        net = ipaddress.ip_network(f"{me}/24", strict=False)
    found = {r["ip"]: r["mac"] for r in P.arp_table() if ipaddress.ip_address(r["ip"]) in net}
    if scan:
        with cf.ThreadPoolExecutor(64) as ex:
            ips = [str(x) for x in net.hosts() if str(x) != me]
            for ip, mac in zip(ips, ex.map(P.arp, ips)):
                if mac:
                    found[ip] = mac
    up = P.ssdp(local_ip=me, wait=2.0)
    ips = sorted(found, key=lambda x: ipaddress.ip_address(x))
    with cf.ThreadPoolExecutor(32) as ex:
        names = dict(zip(ips, ex.map(_name, ips)))
        pings = dict(zip(ips, ex.map(lambda i: P.echo(i, 500), ips)))
        desc = dict(zip(ips, ex.map(lambda i: next((x for x in map(P.upnp_describe, (up.get(i) or {})
                                                                  .get("locations", [])[:2]) if x), None), ips)))
    rows = [{"id": me, "ip": me, "mac": a["mac"], "name": socket.gethostname(), "kind": "me", "ms": None,
             "random": False, "detail": a["desc"]}]
    for ip in ips:
        mac, u = found[ip], desc[ip] or {}
        rows.append({"id": ip, "ip": ip, "mac": mac, "name": names[ip] or u.get("name") or "",
                     "kind": "router" if ip == a["gateway"] else "device",
                     "ms": pings[ip]["ms"] if pings[ip]["status"] == 0 else None,
                     # ikinci bit: adres rastgele üretilmiş (telefonların gizlilik özelliği)
                     "random": bool(int(mac[:2], 16) & 2),
                     "detail": " ".join(x for x in (u.get("maker"), u.get("model")) if x)})
    return rows


# ------------------------------------------------------------------------------------------------ kopma geçmişi
NS = "{http://schemas.microsoft.com/win/2004/08/events/event}"
WLAN_LOG = "Microsoft-Windows-WLAN-AutoConfig/Operational"
LOGS = [
    (WLAN_LOG, None, (8001, 8002, 8003)),
    ("System", "Microsoft-Windows-Dhcp-Client", (1001, 1002, 1003)),
    ("System", "Microsoft-Windows-DNS-Client", (1014,)),
    ("System", "Tcpip", (4199,)),
    ("System", "Microsoft-Windows-Kernel-Power", (42, 107)),
]
KIND = {8001: "wifi_on", 8002: "wifi_fail", 8003: "wifi_off", 1001: "dhcp", 1002: "dhcp", 1003: "dhcp", 1014: "dns",
        4199: "ipclash", 42: "sleep", 107: "wake"}


def classify_drop(reason, code, near_sleep=False):
    """Wi-Fi kopma nedeni → kısa anahtar. Kod Windows'un neden kodu (dilden bağımsız), yoksa metne bakılır."""
    r = (reason or "").lower()
    if near_sleep:
        return "sleep"
    if code == 0x00028001 or "driver" in r or "sürücü" in r:
        return "driver"
    if "user" in r or "kullanıcı" in r:
        return "user"
    if "switch" in r or "roam" in r or "preferred" in r or "tercih" in r:
        return "switched"
    if code in (0x00038002, 0x00038014, 0x0004800E) or "password" in r or "parola" in r or "security" in r or "key" in r:
        return "password"
    if "not available" in r or "range" in r or "kullanılamıyor" in r:
        return "range"
    return "other"


def history(days=30, limit=600):
    """Wi-Fi bağlanma / kopma, IP alamama, DNS zaman aşımı, adres çakışması (olay günlüğü), yeniden eskiye."""
    import win32evtlog as E
    from .health import _local_iso
    rows = []
    for log, prov, ids in LOGS:
        cond = " or ".join(f"EventID={i}" for i in ids)
        cond = f"({cond})" + (f" and Provider[@Name='{prov}']" if prov else "")
        q = f"*[System[{cond} and TimeCreated[timediff(@SystemTime) <= {int(days * 86400000)}]]]"
        try:
            h = E.EvtQuery(log, E.EvtQueryReverseDirection, q)
        except Exception as e:
            log_error(f"nethistory/{log}: {e!r}")
            continue
        n = 0
        while n < limit:
            try:
                batch = E.EvtNext(h, 64)
            except Exception:
                break
            if not batch:
                break
            for ev in batch:
                try:
                    x = ET.fromstring(E.EvtRender(ev, E.EvtRenderEventXml))
                except Exception:
                    continue
                s = x.find(NS + "System")
                eid = int(s.find(NS + "EventID").text or 0)
                data = {d.get("Name") or f"p{i}": d.text for i, d in enumerate(x.iter(NS + "Data"))}
                st = s.find(NS + "TimeCreated").get("SystemTime")
                n += 1
                rows.append({"id": f"{log}{n}", "time": _local_iso(st), "kind": KIND[eid],
                             "net": P.clean(data.get("SSID") or data.get("QueryName") or "", 80),
                             "reason": P.clean(data.get("Reason") or data.get("FailureReason") or "", 200),
                             "code": _int(data.get("ReasonCode") or 0), "cause": ""})
    rows.sort(key=lambda r: r["time"], reverse=True)
    return explain(rows)


def _t(iso):
    try:
        return datetime.datetime.fromisoformat(iso)
    except ValueError:
        return None


def explain(rows):
    """Her Wi-Fi kopmasına neden ve kopuk kalma süresi (saniye) ekler; uyku / uyanma satırlarını çıkarır. Saf işlev."""
    power = [_t(r["time"]) for r in rows if r["kind"] in ("sleep", "wake")]
    power = [p for p in power if p]
    out, next_on = [], None
    for r in rows:                                  # yeniden eskiye: sonraki bağlanma önce görülür
        if r["kind"] in ("sleep", "wake"):
            continue
        r = dict(r, gap=None)
        tm = _t(r["time"])
        if r["kind"] == "wifi_on":
            next_on = tm
        elif r["kind"] in ("wifi_off", "wifi_fail"):
            near = bool(tm) and any(abs((tm - p).total_seconds()) <= 20 for p in power)
            r["cause"] = classify_drop(r["reason"], r["code"], near)
            if r["kind"] == "wifi_off" and tm and next_on and next_on >= tm:
                r["gap"] = int((next_on - tm).total_seconds())
        out.append(r)
    return out


def wifi_now():
    """Bağlı Wi-Fi + yayının kendi duyurusu birleştirilmiş."""
    cur = next((x for x in wifi.info() if x["state"] == "connected"), None)
    if not cur:
        return None, []
    rows = wlan.nearby()
    me = next((b for b in rows if b["bssid"] == cur.get("bssid")), None)
    return dict(cur, ap=me), rows
