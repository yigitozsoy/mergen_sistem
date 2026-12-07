"""Ağ / IP güvenliği (İnternet › Güvenlik, CLI `net security`, MCP `network_security`).

Parolasız ve hiçbir ayarı değiştirmeden okunabilenler:
- Router'ın UPnP ile açtığı kapı yönlendirmeleri (dışarıdan bu bilgisayara / ağdaki cihazlara açık kapılar), dış adres, CGNAT.
- Bu bilgisayarda dinleyen kapılar, güvenlik duvarı profilleri, ağ profili (Ortak / Özel), Uzak Masaüstü, SMBv1.
- Wi-Fi şifrelemesi (açık / WEP / TKIP / WPA2 / WPA3) ve WPS.
- DNS ele geçirme: bilinen adlar (one.one.one.one, dns.google) şu anki DNS'te doğru adrese mi çıkıyor, olmayan ad
  reklam sayfasına mı yönlendiriliyor; hosts dosyası yönlendirmeleri, vekil sunucu.
- Modem arayüzü düz HTTP mi, Telnet açık mı.
- İsteğe bağlı (onaylı) kara liste denetimi: dış IP Spamhaus / SpamCop / DroneBL listelerinde mi (dış IP tersine çevrilip
  o listelerin DNS'ine sorulur).

gather() okur (ağa yalnızca yerel ağda UPnP / router ve şu anki DNS'e 3 soru); verdict() saf işlevdir."""
import ipaddress
import random
import socket
import string
import time
import winreg

from ..i18n import is_tr
from . import netprobe as P
from .troubleshoot import reg, topic
from .troubleshoot import finding as Fd

HKLM = winreg.HKEY_LOCAL_MACHINE

# Dışarıya açılınca tehlikeli kapılar → ad
RISKY = {3389: "Uzak Masaüstü (RDP)", 445: "SMB", 139: "NetBIOS", 135: "RPC", 5900: "VNC", 5800: "VNC", 22: "SSH",
         23: "Telnet", 21: "FTP", 5985: "WinRM", 5986: "WinRM", 3306: "MySQL", 1433: "SQL Server", 5432: "PostgreSQL",
         27017: "MongoDB", 6379: "Redis", 9200: "Elasticsearch", 11211: "Memcached", 2375: "Docker API", 8080: "HTTP vekil / panel"}
KNOWN_DNS = {"1.1.1.1": "Cloudflare", "1.0.0.1": "Cloudflare", "1.1.1.2": "Cloudflare", "1.1.1.3": "Cloudflare",
             "8.8.8.8": "Google", "8.8.4.4": "Google", "9.9.9.9": "Quad9", "149.112.112.112": "Quad9",
             "94.140.14.14": "AdGuard", "94.140.15.15": "AdGuard", "208.67.222.222": "OpenDNS", "208.67.220.220": "OpenDNS",
             "76.76.2.0": "Control D", "185.228.168.9": "CleanBrowsing"}
CANARY = {"one.one.one.one": {"1.1.1.1", "1.0.0.1"}, "dns.google": {"8.8.8.8", "8.8.4.4"}}
REMOTE = {"anydesk": "AnyDesk", "teamviewer": "TeamViewer", "rustdesk": "RustDesk", "ultraviewer": "UltraViewer",
          "screenconnect": "ScreenConnect", "splashtop": "Splashtop", "winvnc": "VNC", "tvnserver": "TightVNC",
          "vncserver": "VNC", "remoting_host": "Chrome Uzak Masaüstü", "atera": "Atera", "supremo": "Supremo"}
ZONES = [("zen.spamhaus.org", "Spamhaus"), ("bl.spamcop.net", "SpamCop"), ("dnsbl.dronebl.org", "DroneBL")]


def _L(tr, en):
    return tr if is_tr() else en


def mask_ip(ip):
    """Dış IP'yi gizle: 85.104.x.x."""
    if not ip:
        return ip
    p = ip.split(".")
    return ".".join(p[:2] + ["x", "x"]) if len(p) == 4 else ip.split(":")[0] + ":…"


# ================================================================================================ okuma
def _profiles():
    from . import wmi
    rows = wmi.query("SELECT Name,InterfaceAlias,NetworkCategory FROM MSFT_NetConnectionProfile", "root\\StandardCimv2",
                     quiet=True)
    return [{"name": r.get("Name"), "alias": r.get("InterfaceAlias"),
             "category": {0: "Public", 1: "Private", 2: "Domain"}.get(r.get("NetworkCategory"))} for r in rows]


def _firewall():
    from . import wmi
    return {f.get("Name"): bool(f.get("Enabled"))
            for f in wmi.query("SELECT Name,Enabled FROM MSFT_NetFirewallProfile", "root\\StandardCimv2", quiet=True)}


def _listening():
    import psutil
    out, seen = [], set()
    try:
        conns = psutil.net_connections("inet")
    except (psutil.Error, OSError):
        return out
    for c in conns:
        if c.status != psutil.CONN_LISTEN or not c.laddr:
            continue
        ip, port = c.laddr.ip, c.laddr.port
        try:
            if ipaddress.ip_address(ip.split("%")[0]).is_loopback:
                continue
        except ValueError:
            pass
        if (port, c.pid) in seen:
            continue
        seen.add((port, c.pid))
        name = exe = None
        try:
            pr = psutil.Process(c.pid)
            name = pr.name()
            exe = pr.exe()
        except (psutil.Error, OSError, TypeError):
            pass
        out.append({"port": port, "ip": ip, "pid": c.pid, "name": name or ("System" if c.pid == 4 else "?"), "exe": exe})
    return sorted(out, key=lambda x: x["port"])


def _smb1():
    """SMBv1 sunucu / istemci etkin mi (sürücü servisleri var ve kapalı değil)."""
    def on(svc):
        st = reg(HKLM, rf"SYSTEM\CurrentControlSet\Services\{svc}", "Start")
        return st is not None and st != 4
    srv = on("srv") and reg(HKLM, r"SYSTEM\CurrentControlSet\Services\LanmanServer\Parameters", "SMB1", 1) != 0
    return {"server": bool(srv), "client": on("mrxsmb10")}


def _upnp(gw, local_ip, extra=()):
    """Gateway'in (ve önündeki modemin) IGD hizmeti → {"found", "wan_ip", "mappings", "upstream"}."""
    out = {"found": False, "wan_ip": None, "mappings": [], "devices": 0, "upstream": []}
    found = P.ssdp(tuple(dict.fromkeys(("239.255.255.250", gw) + tuple(extra))), local_ip, 2.0)
    for ip, info in sorted(found.items(), key=lambda kv: kv[0] != gw):
        done = False
        for loc in info.get("locations", []):
            u = P.upnp_describe(loc)
            if not u:
                continue
            for typ, url in u["services"]:
                if "WANIPConnection" in typ or "WANPPPConnection" in typ:
                    done = True
                    wan = P.upnp_read(url, typ, "GetExternalIPAddress").get("NewExternalIPAddress")
                    if ip == gw:
                        out["found"] = True
                        out["wan_ip"] = out["wan_ip"] or wan
                    else:
                        out["upstream"].append({"ip": ip, "wan_ip": wan})
                    for m in P.upnp_mappings(url, typ):
                        m["router"] = ip
                        out["mappings"].append(m)
                    break
            if done:                             # aynı cihazın öteki tanımları aynı hizmeti yineler
                break
    return out


def _router_web(gw):
    ports = P.open_ports(gw, (23, 80, 443))
    d = {"ports": ports, "http": False, "https": 443 in ports, "redirect": False}
    if 80 in ports:
        r = P.http(f"http://{gw}/", 3, 2000)
        if r:
            d["http"] = True
            loc = (r["headers"].get("location") or "").lower()
            d["redirect"] = r["status"] in (301, 302, 303, 307, 308) and loc.startswith("https")
    return d


def _dns_check(servers):
    out = []
    nx = "".join(random.choices(string.ascii_lowercase, k=14)) + ".com"
    for s in servers[:2]:
        row = {"server": s, "canary": {}, "nx": None}
        for name in CANARY:
            q = P.dns_query(s, name, 2.0)
            row["canary"][name] = q["ips"] if q["ok"] else None
        q = P.dns_query(s, nx, 2.0)
        row["nx"] = q["ips"] if q["ok"] else []
        out.append(row)
    return out


def gather(progress=None):
    from . import netdiag, netinfo, wifi, wlan

    def step(tr, en):
        if progress:
            progress(_L(tr, en))
    step("Bağlantı okunuyor…", "Reading the connection…")
    ads = netinfo.adapters()
    a = netinfo.primary(ads) or {}
    d = {"time": time.time(), "gateway": a.get("gateway"), "ip": (a.get("ipv4") or [None])[0],
         "dns": [x for x in a.get("dns", []) if ":" not in x], "wired": bool(a) and not a.get("wifi"),
         "profiles": [], "firewall": {}, "listen": [], "rdp": None, "smb1": {}, "wifi": None, "upnp": {}, "web": {},
         "dnscheck": [], "hosts": [], "proxy": None, "blacklist": None}
    try:
        d["profiles"], d["firewall"] = _profiles(), _firewall()
    except Exception:
        pass
    step("Dinleyen kapılar okunuyor…", "Reading listening ports…")
    d["listen"] = _listening()
    d["rdp"] = reg(HKLM, r"SYSTEM\CurrentControlSet\Control\Terminal Server", "fDenyTSConnections", 1) == 0
    d["smb1"] = _smb1()
    d["hosts"], d["proxy"] = netdiag.hosts_overrides(), P.default_proxy()
    if a.get("wifi"):
        cur = next((x for x in wifi.info() if x["state"] == "connected"), None)
        if cur:
            ap = next((b for b in wlan.nearby() if b["bssid"] == cur.get("bssid")), None)
            d["wifi"] = {"auth": cur.get("auth"), "security": (ap or {}).get("security"), "cipher": (ap or {}).get("cipher"),
                         "wps": (ap or {}).get("wps"), "pmf": (ap or {}).get("pmf")}
    if d["gateway"]:
        step("Router'ın açtığı kapılar okunuyor (UPnP)…", "Reading ports opened by the router (UPnP)…")
        extra = [x for x in d["dns"] if _private(x) and x != d["gateway"]][:2]
        d["upnp"] = _upnp(d["gateway"], d["ip"], extra)
        d["web"] = _router_web(d["gateway"])
    step("DNS cevapları denetleniyor…", "Checking DNS answers…")
    d["dnscheck"] = _dns_check(d["dns"])
    return d


def blacklist(ip=None):
    """Dış IP kara listelerde mi (onaylı; dış IP cloudflare.com'dan, sorgu listelerin DNS'ine) → {"ip", "lists"}."""
    from . import netdiag
    if ip is None:
        pub = netdiag.public_ip()
        ip = pub and pub.get("ip")
    if not ip or ":" in ip:
        return {"ip": ip, "lists": []}
    rev = ".".join(reversed(ip.split(".")))
    lists = []
    for zone, name in ZONES:
        try:
            codes = sorted(set(socket.gethostbyname_ex(f"{rev}.{zone}")[2]))
        except socket.gaierror:
            codes = []
        except OSError:
            codes = None
        lists.append({"zone": zone, "name": name, "codes": codes})
    return {"ip": ip, "lists": lists}


# ================================================================================================ yorum (saf)
def bl_meaning(zone, codes):
    """→ (durum, açıklama): listed / policy / clean / unknown."""
    if codes is None:
        return "unknown", _L("sorulamadı", "could not query")
    if not codes:
        return "clean", _L("listede değil", "not listed")
    if zone.startswith("zen.spamhaus"):
        if any(c.startswith("127.255.255.") for c in codes):
            return "unknown", _L("Spamhaus genel DNS'ten gelen soruyu reddetti", "Spamhaus refused the query via public DNS")
        last = {int(c.rsplit(".", 1)[1]) for c in codes if c.startswith("127.0.0.")}
        if last & {4, 5, 6, 7}:
            return "listed", _L("virüslü / ele geçirilmiş cihaz listesinde (XBL): bu IP'den kötü amaçlı trafik görülmüş",
                                "on the infected / exploited device list (XBL): malicious traffic seen from this IP")
        if last & {2, 3, 9}:
            return "listed", _L("spam kaynağı listesinde (SBL)", "on the spam source list (SBL)")
        if last & {10, 11}:
            return "policy", _L("ev / dinamik IP listesinde (PBL) — ev bağlantılarında normal",
                                "on the home / dynamic IP list (PBL) — normal for home connections")
        return "listed", ", ".join(codes)
    if zone.startswith("dnsbl.dronebl"):
        return "listed", _L("bot ağı / açık vekil listesinde", "on the botnet / open proxy list")
    return "listed", _L("yakın zamanda spam gönderenler listesinde", "on the recent spam senders list")


def wifi_level(w):
    """→ (sev, ad). Saf."""
    auth = (w.get("auth") or "")
    sec = w.get("security") or ""
    cipher = w.get("cipher") or ""
    if auth == "Open" and "WPA" not in sec:
        return "crit", _L("Şifresiz (açık ağ)", "Unencrypted (open network)")
    if auth == "Shared" or cipher.startswith("WEP"):
        return "crit", "WEP"
    if auth in ("WPA", "WPA-PSK") or cipher == "TKIP":
        return "warn", "WPA / TKIP"
    if "WPA3" in auth or "WPA3" in sec:
        return "ok", "WPA3" if "WPA2" not in sec else "WPA2/WPA3"
    if "WPA2" in auth or "WPA2" in sec:
        return "ok", "WPA2"
    return "info", auth or "?"


def _private(ip):
    try:
        a = ipaddress.ip_address(ip)
        return a.is_private
    except ValueError:
        return False


def verdict(d):
    """gather() (+ isteğe bağlı blacklist()) → konu listesi. Saf."""
    topics = []
    me = d.get("ip")
    up = d.get("upnp") or {}
    maps = [m for m in up.get("mappings", []) if m.get("enabled", True)]
    listen = {x["port"]: x for x in d.get("listen") or []}

    # 1) dışarıya açık kapılar
    fs = []
    gw = d.get("gateway")
    wan = up.get("wan_ip")
    mine = [m for m in maps if m["client"] == me]
    upstream = [m for m in maps if m.get("router") != gw and m["client"] == wan]   # modem → router'ın kendisine
    others = [m for m in maps if m not in mine and m not in upstream]
    for m in mine:
        who = listen.get(m["internal"])
        risky = RISKY.get(m["internal"])
        prog = who["name"] if who else _L("şu an dinleyen yok", "nothing listening now")
        title = _L(f"İnternetten bu bilgisayara açık kapı: {m['external']}/{m['protocol']} → {m['internal']} ({prog})",
                   f"Port open from the internet to this PC: {m['external']}/{m['protocol']} → {m['internal']} ({prog})")
        fs.append(Fd(f"map_{m['external']}", "crit" if risky else "warn", title,
                     _L(f"{m['desc'] or 'Bir program'} router'dan UPnP ile bu kapıyı açtırmış"
                        + (f"; {risky} dışarıya açıksa saldırıların ilk hedefidir." if risky else
                           ". Oyun / P2P programları bunu yapar; tanımıyorsanız kapatın."),
                        f"{m['desc'] or 'A program'} had the router open this port via UPnP"
                        + (f"; exposed {risky} is a prime attack target." if risky else
                           ". Games / P2P apps do this; close it if you don't recognise it.")),
                     _L("Programı kapatınca kapı genelde kendiliğinden kapanır; kalıcı çözüm router ayarlarında UPnP'yi kapatmak.",
                        "Closing the program usually closes the port; the permanent fix is turning UPnP off on the router."),
                     "router_web"))
    if others:
        fs.append(Fd("map_others", "warn" if any(RISKY.get(m["internal"]) for m in others) else "info",
                     _L(f"Ağdaki başka cihazlara {len(others)} kapı açılmış", f"{len(others)} port(s) opened to other devices"),
                     "; ".join(f"{m['external']}/{m['protocol']} → {m['client']}:{m['internal']}"
                               + (f" ({m['desc']})" if m["desc"] else "") for m in others[:6]),
                     _L("Konsol, NAS, kamera gibi cihazlar açar. Tanımadığınız varsa router'da UPnP'yi kapatın.",
                        "Consoles, NAS boxes and cameras do this. If you don't recognise one, turn UPnP off on the router."),
                     "router_web"))
    if upstream:
        fs.append(Fd("map_upstream", "warn" if any(RISKY.get(m["internal"]) for m in upstream) else "info",
                     _L(f"Modem, router'a {len(upstream)} kapı yönlendiriyor", f"The modem forwards {len(upstream)} port(s) to the router"),
                     "; ".join(f"{m['external']}/{m['protocol']}" + (f" ({m['desc']})" if m["desc"] else "") for m in upstream[:6]),
                     _L("Router bu kapıları ağdaki bir cihaza aktarıyorsa o cihaz internetten erişilebilir.",
                        "If the router passes them on, that device is reachable from the internet.")))
    if up.get("found") and not maps:
        fs.append(Fd("upnp_on", "info", _L("Router'da UPnP açık, şu an açılmış kapı yok", "UPnP is on, no ports opened now"),
                     _L("Programlar istediğinde router kendiliğinden kapı açar. Oyun / görüşme için kolaylık; güvenlik için "
                        "kapatılabilir.", "The router opens ports whenever a program asks. Handy for games / calls; can be "
                        "turned off for security.")))
    elif not up.get("found") and d.get("gateway"):
        fs.append(Fd("upnp_off", "ok", _L("Router UPnP ile kapı açmıyor (ya da UPnP kapalı)",
                                          "The router does not open ports via UPnP (or UPnP is off)")))
    if wan and P.is_cgnat(wan):
        fs.append(Fd("cgnat", "ok", _L("Operatör paylaşımlı adres veriyor (CGNAT)", "Provider uses a shared address (CGNAT)"),
                     _L("Dışarıdan doğrudan bu ağa bağlantı kurulamaz; açılan kapılar bile internetten erişilemez.",
                        "Nobody can connect into this network directly; even opened ports are unreachable from the internet.")))
    elif wan and _private(wan) and not upstream:
        fs.append(Fd("double_nat", "ok", _L("Router'ın dış adresi de yerel (çift NAT)", "The router's WAN address is local too (double NAT)"),
                     _L("Önündeki modem router'a kapı yönlendirmedikçe router'ın açtığı kapılar internete kadar uzanmaz.",
                        "Unless the modem in front forwards ports to the router, the router's opened ports don't reach the "
                        "internet.")))
    if not fs:
        fs.append(Fd("exp_ok", "ok", _L("Açık kapı bulunmadı", "No open ports found")))
    topics.append(topic("exposed", _L("Dışarıya açık kapılar", "Ports open to the internet"), fs))

    # 2) bu bilgisayar
    fs = []
    fw = d.get("firewall") or {}
    cats = {p["category"] for p in d.get("profiles") or [] if p.get("category")}
    off = [k for k, v in fw.items() if not v]
    for k in off:
        cur = k in cats
        fs.append(Fd(f"fw_{k.lower()}", "crit" if cur else "warn",
                     _L(f"Güvenlik duvarı kapalı: {_cat(k)} ağlar", f"Firewall off: {_cat(k)} networks"),
                     _L("Şu an bağlı olduğunuz ağ bu türde: ağdaki herkes bilgisayardaki açık hizmetlere ulaşabilir."
                        if cur else "Bu türde bir ağa bağlanınca bilgisayar korumasız kalır.",
                        "You are on this kind of network right now: anyone on it can reach this PC's services."
                        if cur else "The PC is unprotected whenever it joins this kind of network."),
                     "", "firewall"))
    if fw and not off:
        fs.append(Fd("fw_ok", "ok", _L("Güvenlik duvarı tüm ağ türlerinde açık", "Firewall on for all network types")))
    w = d.get("wifi")
    if w and "Private" in cats:
        lvl, _n = wifi_level(w)
        if lvl == "crit":
            fs.append(Fd("open_private", "warn", _L("Şifresiz Wi-Fi 'Özel ağ' olarak işaretli", "Open Wi-Fi is marked 'Private'"),
                         _L("Özel ağda dosya / yazıcı paylaşımı ve cihaz bulma açıktır; şifresiz ağda bunu herkes görür.",
                            "Private networks allow file / printer sharing and discovery; on an open network anyone sees it."),
                         _L("Wi-Fi ayarlarından ağ profilini 'Ortak' yapın.", "Set the network profile to 'Public' in Wi-Fi settings."),
                         "net_profile"))
    if d.get("rdp"):
        public = "Public" in cats
        fs.append(Fd("rdp", "warn" if public else "info", _L("Uzak Masaüstü açık", "Remote Desktop is on"),
                     _L("Bu bilgisayara ağdan Windows parolasıyla bağlanılabilir. Kullanmıyorsanız kapatın; kullanıyorsanız "
                        "güçlü parola şart.", "This PC accepts network logins with the Windows password. Turn it off if unused; "
                        "otherwise use a strong password."), "", "set_rdp"))
    smb = d.get("smb1") or {}
    if smb.get("server") or smb.get("client"):
        fs.append(Fd("smb1", "warn", _L("Eski dosya paylaşımı SMBv1 açık", "Legacy file sharing SMBv1 is on"),
                     _L("WannaCry gibi solucanların yayıldığı 30 yıllık protokol. Çok eski bir NAS / yazıcı gerekmiyorsa kapatın.",
                        "The 30-year-old protocol WannaCry spread through. Turn it off unless a very old NAS / printer needs it."),
                     _L("Windows ayarları › Özellikler'den 'SMB 1.0/CIFS' kaldırılır.",
                        "Remove 'SMB 1.0/CIFS' under Windows settings › Features."), "features"))
    odd = [x for x in d.get("listen") or [] if RISKY.get(x["port"]) and x["port"] not in (135, 139, 445)]
    if odd:
        fs.append(Fd("listen_risky", "info", _L("Ağdan bağlantı bekleyen hizmetler", "Services accepting network connections"),
                     ", ".join(f"{x['port']} {RISKY[x['port']]} ({x['name']})" for x in odd[:6]),
                     _L("Güvenlik duvarı açıkken yerel ağdan bile izin verilmeyebilir; tanımadığınız varsa programını kapatın.",
                        "With the firewall on they may not be reachable even locally; stop any you don't recognise.")))
    tools = sorted({REMOTE[k] for x in d.get("listen") or [] for k in REMOTE if k in (x["name"] or "").lower()})
    if tools:
        fs.append(Fd("remote_tools", "info", _L(f"Uzaktan erişim programı bağlantı bekliyor: {', '.join(tools)}",
                                                f"Remote access software is waiting for connections: {', '.join(tools)}"),
                     _L("Kendiniz kurduysanız sorun yok. Telefonda 'banka / destek' diyen birine bu programın kodunu asla vermeyin; "
                        "kullanmıyorsanız kaldırın.", "Fine if you installed it. Never give its code to a caller claiming to be "
                        "your bank / support; uninstall it if unused."), "", "programs"))
    if not fs:
        fs.append(Fd("pc_ok", "ok", _L("Sorun görünmüyor", "No problems seen")))
    topics.append(topic("pc", _L("Bu bilgisayar", "This PC"), fs))

    # 3) Wi-Fi
    fs = []
    if w:
        lvl, name = wifi_level(w)
        why = {"crit": _L("Aynı ağdaki herkes (ya da yakındaki biri) trafiği okuyabilir; HTTPS olmayan sitelerde parolalar dahil.",
                          "Anyone nearby can read the traffic, including passwords on non-HTTPS sites."),
               "warn": _L("Eski şifreleme; birkaç dakikada kırılabilir.", "Outdated encryption; can be cracked in minutes."),
               "ok": "", "info": ""}[lvl]
        fix = _L("Router ayarlarından WPA2-AES ya da WPA3 seçin.", "Choose WPA2-AES or WPA3 in the router settings.") \
            if lvl in ("crit", "warn") else ""
        fs.append(Fd("wifi_enc", lvl, _L(f"Wi-Fi şifrelemesi: {name}", f"Wi-Fi encryption: {name}"), why, fix,
                     "router_web" if fix else None))
        if w.get("wps"):
            fs.append(Fd("wps", "warn", _L("Router'da WPS açık", "WPS is on at the router"),
                         _L("WPS'in PIN yöntemi kaba kuvvetle kırılabiliyor; Wi-Fi şifresi ne kadar güçlü olsa da.",
                            "WPS PIN mode can be brute-forced regardless of how strong the Wi-Fi password is."),
                         _L("Router'ın arayüzünden ya da uygulamasından WPS'i kapatın (cihaz eklerken şifreyi elle girin). "
                            "Bazı cihazlarda (ör. Deco) kapatılamaz; o zaman yalnızca bilgi.",
                            "Turn WPS off in the router's admin page or app (type the password when adding devices). Some "
                            "(e.g. Deco) can't turn it off; then it's just a note."), "router_web"))
    elif d.get("wired"):
        fs.append(Fd("wired", "ok", _L("Kablolu bağlantı", "Wired connection")))
    if fs:
        topics.append(topic("wifi", "Wi-Fi", fs))

    # 4) DNS
    fs, good = [], []
    for row in d.get("dnscheck") or []:
        s = row["server"]
        label = KNOWN_DNS.get(s) or (_L("router / operatör", "router / provider") if _private(s) else s)
        bad = [n for n, ips in row["canary"].items() if ips and not set(ips) <= CANARY[n]]
        if bad:
            fs.append(Fd(f"hijack_{s}", "crit", _L(f"DNS cevapları değiştiriliyor ({label})", f"DNS answers are altered ({label})"),
                         _L(f"{', '.join(bad)} yanlış adrese çıkıyor. Router'ın ya da bilgisayarın DNS'i ele geçirilmiş olabilir "
                            "(sahte bankacılık sayfalarına yönlendirme).",
                            f"{', '.join(bad)} resolves to the wrong address. The router's or PC's DNS may be hijacked "
                            "(redirects to fake banking pages)."),
                         _L("Router parolasını değiştirin, router'ın DNS ayarını kontrol edin; bilgisayarda Windows ayarları › "
                            "DNS'ten Cloudflare / Quad9 seçin.", "Change the router password and check its DNS setting; on this "
                            "PC choose Cloudflare / Quad9 in Windows settings › DNS."), "dns"))
        elif row["nx"]:
            fs.append(Fd(f"nx_{s}", "warn", _L(f"Olmayan adresler reklam sayfasına yönleniyor ({label})",
                                                f"Non-existent names are redirected ({label})"),
                         _L("Yanlış yazılan adresler hata yerine başka bir sayfaya gidiyor (operatör reklamı ya da istenmeyen yazılım).",
                            "Mistyped addresses go to another page instead of an error (provider ads or unwanted software)."),
                         _L("Windows ayarları › DNS'ten başka bir DNS seçmek düzeltir.", "Choosing another DNS in Windows "
                            "settings › DNS fixes it."), "dns"))
        elif any(row["canary"].values()):
            good.append(s if _private(s) or label == s else f"{label} ({s})")
    if good:
        fs.append(Fd("dns_ok", "ok", _L("DNS doğru cevap veriyor", "DNS answers correctly"), "; ".join(good)))
    redir = [(ip, n) for ip, n in d.get("hosts") or [] if not ip.startswith(("0.", "127.", "::")) and ip != "::1"]
    if redir:
        fs.append(Fd("hosts", "warn", _L("hosts dosyası adresleri başka yere yönlendiriyor", "hosts file redirects names"),
                     ", ".join(f"{n} → {ip}" for ip, n in redir[:6]),
                     _L("Siz ya da bir program (geliştirme aracı, VPN) eklemediyse zararlı yazılım işareti olabilir.",
                        "Unless you or a tool (dev tools, VPN) added it, this can be a sign of malware.")))
    if d.get("proxy"):
        fs.append(Fd("proxy", "info", _L(f"Vekil sunucu ayarlı: {d['proxy']}", f"Proxy set: {d['proxy']}"),
                     _L("Tüm web trafiği bu adresten geçer. Siz ya da şirketiniz ayarlamadıysa kapatın.",
                        "All web traffic goes through it. Turn it off unless you or your company set it."), "", "settings_proxy"))
    if fs:
        topics.append(topic("dns", "DNS", fs))

    # 5) modem arayüzü
    web = d.get("web") or {}
    fs = []
    if web.get("http") and not web.get("redirect"):
        fs.append(Fd("web_http", "info", _L("Modem arayüzü şifresiz (HTTP)", "Router admin page is unencrypted (HTTP)"),
                     _L("Arayüze girerken parola ağda düz metin gider. Wi-Fi şifreniz güçlüyse risk düşük; ortak ağda girmeyin.",
                        "The admin password crosses the network in plain text. Low risk with a strong Wi-Fi password; don't "
                        "log in from shared networks."), "", "router_web"))
    if 23 in (web.get("ports") or []):
        fs.append(Fd("telnet", "warn", _L("Router'da Telnet açık", "Telnet is open on the router"),
                     _L("Şifresiz eski yönetim kapısı; Mirai gibi bot ağları bunu kullanır.",
                        "Unencrypted legacy admin port; botnets like Mirai use it."),
                     _L("Router ayarlarından Telnet'i kapatın; varsayılan yönetici parolasını değiştirin.",
                        "Turn Telnet off in the router settings; change the default admin password."), "router_web"))
    if fs:
        topics.append(topic("router", _L("Modem / router", "Modem / router"), fs))

    # 6) kara liste
    bl = d.get("blacklist")
    if bl:
        fs = []
        for x in bl.get("lists") or []:
            st, text = bl_meaning(x["zone"], x["codes"])
            sev = {"listed": "warn", "policy": "ok", "clean": "ok", "unknown": "info"}[st]
            fs.append(Fd(f"bl_{x['name'].lower()}", sev, f"{x['name']}: {text}"))
        if any(f["sev"] == "warn" for f in fs):
            fs.append(Fd("bl_why", "info", _L("Listede olmak ne demek?", "What does being listed mean?"),
                         _L("Bu IP'den spam ya da bot trafiği görülmüş: ağdaki bir cihaz virüslü olabilir. Operatör aynı IP'yi "
                            "başkalarıyla paylaşıyorsa (CGNAT) sebep siz olmayabilirsiniz.",
                            "Spam or bot traffic was seen from this IP: a device on the network may be infected. If the IP is "
                            "shared (CGNAT), it may not be you."),
                         _L("Teşhis › Güvenlik'ten virüs taraması yapın, modemi yeniden başlatıp IP'yi yenileyin.",
                            "Run a scan in Diagnose › Security; restart the modem to get a new IP."), "scan"))
        topics.append(topic("blacklist", _L("Kara listeler", "Blocklists"), fs))
    return topics


def _cat(k):
    return {"Public": _L("Ortak", "Public"), "Private": _L("Özel", "Private"), "Domain": _L("Etki alanı", "Domain")}.get(k, k)


def text(topics, d=None, personal=False):
    """CLI çıktısı."""
    lines = []
    for x in topics:
        lines.append(f"== {x['title']}")
        for f in x["findings"]:
            mark = {"crit": "✕", "warn": "!", "info": "·", "ok": "✓"}[f["sev"]]
            lines.append(f"  {mark} {f['title']}")
            for s in (f["why"], f["fix"]):
                if s:
                    lines.append(f"      {s}")
    if d and (d.get("upnp") or {}).get("mappings"):
        lines.append("== UPnP")
        for m in d["upnp"]["mappings"]:
            lines.append(f"  {m['external']}/{m['protocol']} → {m['client']}:{m['internal']}  {m['desc']}")
    if d and (d.get("blacklist") or {}).get("ip"):
        ip = d["blacklist"]["ip"]
        lines.append(_L("Dış IP: ", "Public IP: ") + (ip if personal else mask_ip(ip)))
    return "\n".join(lines)


def counts(topics):
    return {s: sum(f["sev"] == s for x in topics for f in x["findings"]) for s in ("crit", "warn")}
