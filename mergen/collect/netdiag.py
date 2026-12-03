"""İnternet sorunu tespiti: bilgisayardan web sitesine giden zincirin her halkası sınanır, ilk kopan halka "neden"dir.

`gather()` ölçer (~5 sn), `verdict()` saf işlevdir: ölçümden zincir + bulgular üretir (test edilir). Ölçüm internete
yalnızca küçük sınama paketleri yollar (1.1.1.1 ve 8.8.8.8'e ping / bağlantı, Windows'un da kullandığı Microsoft
bağlantı sınama sayfası, DNS sorusu); kişisel veri gönderilmez, hiçbir ayar değişmez."""
import concurrent.futures as cf
import email.utils
import os
import re
import time

from ..config import CACHE_DIR, log_error, read_json, write_json
from ..i18n import is_tr
from . import netinfo as N
from . import netprobe as P
from . import wifi, wlan, wmi

TARGETS = ("1.1.1.1", "8.8.8.8")
TEST_HOST = "www.msftconnecttest.com"
TEST_URL = f"http://{TEST_HOST}/connecttest.txt"
PATH_CACHE = os.path.join(CACHE_DIR, "netpath.json")
SERVICES = {"Dhcp": "DHCP", "Dnscache": "DNS", "WlanSvc": "Wi-Fi", "nsi": "NSI"}
LINKS = ("pc", "link", "ip", "router", "modem", "isp", "internet", "dns", "web")
SEV = {"crit": 0, "warn": 1, "info": 2, "ok": 3}


def _L(tr, en):
    return tr if is_tr() else en


# ------------------------------------------------------------------------------------------------ ölçüm
def blank():
    return {"time": time.time(), "adapters": [], "primary": None, "wifi": None, "ap": None, "crowd": 0,
            "radio_off": None, "adapter_gen": None, "gateway": None, "gw_mac": None, "gw_ping": None, "hops": [],
            "modem": None, "modem_ping": None, "isp": None, "net_ping": {}, "net_tcp": {}, "dns": [],
            "dns_public": None, "web": None, "https": None, "proxy": None, "proxy_ok": None, "mtu": None,
            "ipv6": None, "services": {}, "clock": None, "hosts": []}


def gather(progress=None):
    def step(tr, en):
        if progress:
            progress(_L(tr, en))
    step("Ağ kartlarına bakılıyor…", "Checking adapters…")
    d = blank()
    d["adapters"] = N.adapters()
    a = d["primary"] = N.primary(d["adapters"])
    d["radio_off"], d["proxy"], d["hosts"] = wlan.radio_off(), P.default_proxy(), hosts_overrides()
    for s in wmi.query("SELECT Name,State FROM Win32_Service WHERE " + " OR ".join(f"Name='{n}'" for n in SERVICES)):
        if s.get("Name") in SERVICES:
            d["services"][SERVICES[s["Name"]]] = s.get("State")
    try:
        cur, rows = N.wifi_now()
        if cur:
            d["wifi"], d["ap"] = {k: v for k, v in cur.items() if k != "ap"}, cur["ap"]
            d["crowd"] = len(wlan.overlap(rows, cur["ap"]))
        d["adapter_gen"] = wlan.adapter_gen()
    except Exception as e:
        log_error(f"netdiag wifi: {e!r}")
    if not a:
        return d
    gw = d["gateway"] = a["gateway"]
    step("Router, modem ve internet sınanıyor…", "Testing router, modem and internet…")
    with cf.ThreadPoolExecutor(24) as ex:
        f_arp = ex.submit(P.arp, gw) if gw else None
        f_tr = ex.submit(P.trace)
        f_tcp = {t: ex.submit(P.tcp, t, 443, 2) for t in TARGETS}
        f_web = ex.submit(P.http, TEST_URL, 5, 4000)
        f_ssl = ex.submit(P.http, "https://www.microsoft.com/robots.txt", 6, 2000, "GET", None, None, True)
        f_v6 = ex.submit(P.tcp, "2606:4700:4700::1111", 443, 2)
        d["gw_mac"] = f_arp.result() if f_arp else None
        d["hops"] = f_tr.result()
        d["net_tcp"] = {t: f.result() for t, f in f_tcp.items()}
        d["ipv6"] = f_v6.result()
        web, ssl_ = f_web.result(), f_ssl.result()
    # Ping ve DNS ayrı, sakin aşamalarda: hepsi aynı anda gidince ilk paketler düşüyor, sahte %5 kayıp ve
    # sahte "DNS bozuk" çıkıyordu
    with cf.ThreadPoolExecutor(3) as ex:
        f_gw = ex.submit(P.ping, gw, 20, 800, 0.1) if gw else None
        f_net = {t: ex.submit(P.ping, t, 20, 1000, 0.1) for t in TARGETS}
        d["gw_ping"] = f_gw.result() if f_gw else None
        d["net_ping"] = {t: f.result() for t, f in f_net.items()}
    with cf.ThreadPoolExecutor(5) as ex:
        f_dns = {s: ex.submit(_ask, s) for s in a["dns"][:4]}
        f_pub = ex.submit(_ask, "1.1.1.1")
        d["dns"] = [dict(f.result(), server=s) for s, f in f_dns.items()]
        d["dns_public"] = f_pub.result()
    if web:
        d["web"] = {"status": web["status"], "ok": web["text"].startswith("Microsoft Connect Test"),
                    "location": P.clean(web["headers"].get("location"), 200)}
        d["clock"] = clock_skew(web["headers"].get("date")) if d["web"]["ok"] else None
    d["https"] = ssl_["status"] if ssl_ else None
    if d["proxy"]:
        m = re.search(r"(?:https?=)?([\w.-]+):(\d+)", d["proxy"])
        d["proxy_ok"] = P.tcp(m.group(1), int(m.group(2)), 1.5) is not None if m else None
    _modem(d)
    if internet_up(d):
        step("Paket boyutu ölçülüyor…", "Measuring packet size…")
        d["mtu"] = P.path_mtu()
    return d


def _ask(server):
    """DNS sorusu, cevap gelmezse Windows gibi yeniden dener."""
    r = None
    for wait in (1, 2, 2):
        r = P.dns_query(server, TEST_HOST, wait)
        if r["ok"] or r["error"] == "unreachable":
            break
    return r


def _modem(d):
    """Router'ın arkasındaki ikinci ev cihazı (modem) ve operatörün ilk durağı. İnternet varken öğrenilen modem adresi
    router'ın MAC'iyle hatırlanır: internet kopunca da modeme sorulabilsin."""
    local = [x for x in N.local_hops(d["hops"]) if x != d["gateway"]]
    d["isp"] = next((h["ip"] for h in d["hops"] if h["ip"] and not P.is_private(h["ip"])), None)
    mem = read_json(PATH_CACHE) or {}
    key = d["gw_mac"]
    if d["isp"] and key:
        ent = {"modem": local[0] if local else None}
        if mem.get(key) != ent:
            mem[key] = ent
            try:
                write_json(PATH_CACHE, mem)
            except OSError:
                pass
    d["modem"] = local[0] if local else (None if d["isp"] else (mem.get(key) or {}).get("modem"))
    if d["modem"]:
        d["modem_ping"] = P.ping(d["modem"], 6, 800)


def clock_skew(date):
    """Bilgisayar saati − sunucu saati (sn)."""
    try:
        return round(time.time() - email.utils.parsedate_to_datetime(date).timestamp())
    except (TypeError, ValueError):
        return None


def hosts_overrides(path=None):
    """hosts dosyasındaki etkin satırlar (localhost dışı) → [(ip, ad)]."""
    path = path or os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), r"System32\drivers\etc\hosts")
    out = []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for ln in f:
                p = ln.split("#")[0].split()
                if len(p) >= 2 and p[1].lower() not in ("localhost", "localhost.localdomain"):
                    out.append((p[0], p[1]))
    except OSError:
        pass
    return out


# ------------------------------------------------------------------------------------------------ karar (saf)
def internet_up(d):
    """Dış dünyaya herhangi bir yoldan ulaşılıyor mu (ping'i kapatan ağlar için TCP de sayılır)?"""
    return any(p.get("got") for p in d["net_ping"].values()) or any(v is not None for v in d["net_tcp"].values())


def F(fid, sev, link, title, why="", fix="", action=None):
    return {"id": fid, "sev": sev, "link": link, "title": title, "why": why, "fix": fix, "action": action}


def best_ping(d):
    ps = [p for p in d["net_ping"].values() if p.get("got")]
    return min(ps, key=lambda p: (p["loss"], p["avg"])) if ps else None


def ms(v):
    s = f"{v:.0f}" if v >= 10 else f"{v:.1f}"
    return (s.replace(".", ",") if is_tr() else s) + " ms"


def pc(v):
    return _L(f"%{v:.0f}", f"{v:.0f}%")


def verdict(d):
    """→ {"state": ok / slow / down, "title", "detail", "broken", "chain": [{key, state, text}], "findings"}"""
    out = []
    chain = {k: {"key": k, "state": "skip", "text": ""} for k in LINKS}

    def mark(k, state, text=""):
        chain[k].update(state=state, text=text)
    a = d["primary"]
    up = internet_up(d) if a else False
    down = _pc(d, a, up, mark, out)
    if down is None:
        down = _link(d, a, mark, out)
    if down is None:
        down = _router(d, a, up, mark, out)
    if down is None:
        down = _modem_isp(d, up, mark, out)
    if down is None:
        down = _dns(d, up, mark, out)
    if down is None:
        down = _web(d, mark, out)
    _extras(d, up, out)
    out.sort(key=lambda f: SEV[f["sev"]])
    warn = [f for f in out if f["sev"] == "warn"]
    if down:
        main = next((f for f in out if f["sev"] == "crit" and f["link"] == down), None)
        res = {"state": "down", "title": main["title"] if main else _L("İnternet yok", "No internet"),
               "detail": main["why"] if main else "", "fix": main["fix"] if main else ""}
    elif warn:
        res = {"state": "slow", "title": _L("İnternet çalışıyor ama sorun var: ", "Internet works, but: ") + warn[0]["title"],
               "detail": warn[0]["why"], "fix": warn[0]["fix"]}
    else:
        bp = best_ping(d)
        res = {"state": "ok", "title": _L("İnternet çalışıyor", "Internet is working"), "fix": "",
               "detail": _L(f"Cevap süresi {ms(bp['avg'])}, kaybolan veri {pc(bp['loss'])}.",
                            f"Response time {ms(bp['avg'])}, data lost {pc(bp['loss'])}.") if bp else ""}
    return dict(res, broken=down, chain=[chain[k] for k in LINKS], findings=out)


def _pc(d, a, up, mark, out):
    phys = [x for x in d["adapters"] if not x["virtual"]]
    broken = [x for x in phys if x["error"]]
    off = [x for x in phys if x["disabled"]]
    mark("pc", "warn" if broken else "ok", _L("sürücü hatası", "driver error") if broken else "")
    if broken:
        out.append(F("driver", "warn" if a else "crit", "pc", _L("Ağ kartının sürücüsü hatalı", "Network driver error"),
                     _L(f"{broken[0]['desc']} çalışmıyor (hata kodu {broken[0]['error']}).",
                        f"{broken[0]['desc']} is not working (code {broken[0]['error']})."),
                     _L("Aygıtlar sekmesinden sürücüsünü yeniden kurun.", "Reinstall its driver from the Devices tab."),
                     "devices"))
    names = [n for n in ("DHCP", "DNS", "NSI") if d["services"].get(n) not in (None, "Running")]
    if any(x["wifi"] for x in phys) and d["services"].get("Wi-Fi") not in (None, "Running"):
        names.append("Wi-Fi")
    if names:
        out.append(F("service", "warn" if up else "crit", "pc",
                     _L("Windows'un ağ servisi durmuş: ", "A Windows network service is stopped: ") + ", ".join(names),
                     _L("Bu servis çalışmadan internet düzgün çalışmaz.", "Networking fails without it."),
                     _L("Bilgisayarı yeniden başlatın. Düzelmezse Programlar › Servisler'den başlatın.",
                        "Restart the PC; if it persists, start it in Programs › Services."), "services"))
    if a:
        return None
    if not phys:
        mark("pc", "bad", _L("ağ kartı yok", "no adapter"))
        out.append(F("no_adapter", "crit", "pc", _L("Ağ kartı bulunamadı", "No network adapter found"),
                     _L("Windows ne Wi-Fi ne de kablolu ağ kartı görüyor.", "Windows sees no Wi-Fi or Ethernet card."),
                     _L("Ağ kartının sürücüsünü kurun.", "Install the network card's driver."), "devices"))
        return "pc"
    if len(off) + len(broken) >= len(phys):
        mark("pc", "bad", _L("ağ kartı kapalı", "adapter off"))
        if off:
            out.append(F("disabled", "crit", "pc", _L("Ağ kartı kapatılmış: ", "Network adapter is off: ") + off[0]["name"],
                         _L("Kart Windows ayarlarından kapatılmış.", "It was turned off in Windows."),
                         _L("Ağ ayarlarını açıp kartı etkinleştirin.", "Open network settings and enable it."), "settings"))
        return "pc"
    return None


def _no_ip(x):
    if not x["dhcp"]:
        return F("static", "crit", "ip", _L("Elle girilmiş IP ayarı bu ağa uymuyor", "Manual IP settings do not fit"),
                 _L("Adres otomatik alınmıyor, elle yazılmış.", "The address is typed in by hand."),
                 _L("Ağ ayarlarında IP atamasını 'Otomatik (DHCP)' yapın.", "Set IP assignment to Automatic (DHCP)."),
                 "settings")
    return F("no_ip", "crit", "ip", _L("Router IP adresi vermedi", "The router gave no IP address"),
             _L("Ağa bağlısınız ama router bilgisayara adres vermedi. Adres olmadan internete çıkılamaz.",
                "Connected, but without an address from the router."),
             _L("'IP'yi yenile'ye basın. Olmazsa router'ı yeniden başlatın.", "Renew the IP; if it fails restart the router."),
             "renew")


def _link(d, a, mark, out):
    phys = [x for x in d["adapters"] if not x["virtual"]]
    if not a:
        linked = [x for x in phys if x["connected"]]
        if linked:
            mark("link", "ok", linked[0]["name"])
            mark("ip", "bad", _L("adres yok", "no address"))
            out.append(_no_ip(linked[0]))
            return "ip"
        mark("link", "bad", _L("bağlı değil", "not connected"))
        if d["radio_off"] and any(x["wifi"] for x in phys):
            out.append(F("radio", "crit", "link", _L("Wi-Fi kapalı", "Wi-Fi is off"),
                         _L("Uçak modu açık ya da Wi-Fi kapatılmış.", "Airplane mode or the Wi-Fi switch is off."),
                         _L("Görev çubuğundan ya da klavyedeki tuştan Wi-Fi'yi açın.", "Turn Wi-Fi on."), "settings_wifi"))
        else:
            out.append(F("no_link", "crit", "link", _L("Hiçbir ağa bağlı değilsiniz", "Not connected to any network"),
                         _L("Wi-Fi bağlı değil, kablo da takılı görünmüyor.", "No Wi-Fi connection and no cable detected."),
                         _L("Wi-Fi ağınızı seçin. Kablo kullanıyorsanız iki ucunu da çıkarıp takın.",
                            "Pick your Wi-Fi network, or reseat the cable at both ends."), "settings_wifi"))
        return "link"
    w = d["wifi"] if a["wifi"] else None
    (_wifi_quality(d, w, mark, out) if w else _cable_quality(a, mark, out))
    good = [i for i in a["ipv4"] if not i.startswith("169.254.")]
    if not good:
        mark("ip", "bad", _L("adres yok", "no address"))
        out.append(_no_ip(a))
        return "ip"
    mark("ip", "ok", good[0])
    return None


def _cable_quality(a, mark, out):
    sp = a["speed"]
    mark("link", "ok", (f"{sp / 1e9:g} Gb/s" if sp >= 1e9 else f"{sp / 1e6:g} Mb/s") if sp else a["name"])
    if sp and not a["virtual"] and sp <= 100e6 and re.search(r"gbe|gigabit|2\.5g", a["desc"], re.I):
        mark("link", "warn", "100 Mb/s")
        out.append(F("cable100", "warn", "link", _L("Kablo bağlantısı 100 Mb/s'de kalmış", "Cable is stuck at 100 Mb/s"),
                     _L("Ağ kartınız daha hızlı. Kablo eski ya da hasarlı olabilir, karşı cihazın girişi de yavaş olabilir.",
                        "Your card is faster; the cable or the other port is the limit."),
                     _L("Cat5e ya da daha iyi bir kablo deneyin.", "Try a Cat5e or better cable.")))


def _wifi_quality(d, w, mark, out):
    rssi, ap = w.get("rssi_dbm"), d["ap"] or {}
    q = wifi.quality_text(rssi)
    names = {"excellent": _L("çok iyi", "excellent"), "good": _L("iyi", "good"), "fair": _L("orta", "fair"),
             "weak": _L("zayıf", "weak")}
    mark("link", "warn" if q == "weak" else "ok",
         ((w.get("band") or "Wi-Fi").replace(".", "," if is_tr() else ".")) + (f", {names[q]}" if q else ""))
    if q == "weak":
        out.append(F("weak", "warn", "link", _L(f"Wi-Fi sinyali zayıf ({rssi} dBm)", f"Weak Wi-Fi signal ({rssi} dBm)"),
                     _L("Bu kadar zayıf sinyalde bağlantı yavaşlar ve kopar.", "Connections slow down and drop at this level."),
                     _L("Router'a yaklaşın ya da araya bir Wi-Fi dağıtıcı koyun.", "Move closer or add a mesh point.")))
    elif w.get("band") == "2.4 GHz":
        out.append(F("band24", "info", "link", _L("2,4 GHz Wi-Fi'ye bağlısınız", "You are on 2.4 GHz Wi-Fi"),
                     _L("Uzağa ulaşır ama yavaştır ve komşuların ağlarıyla karışır.", "Long range, but slow and crowded."),
                     _L("Router'a yakınsanız 5 GHz ağına geçin.", "Switch to 5 GHz if you are close.")))
    if d["crowd"] >= 4:
        out.append(F("crowd", "info", "link", _L(f"Kanalınızı {d['crowd']} komşu ağ da kullanıyor",
                                                 f"{d['crowd']} neighbour networks share your channel"),
                     _L("Aynı kanaldaki ağlar sırayla konuşur; akşamları yavaşlatabilir.", "Networks on a channel take turns."),
                     _L("Router ayarından daha boş bir kanal seçin.", "Pick a quieter channel on the router.")))
    if (ap.get("util") or 0) >= 70:
        out.append(F("busy", "warn", "link", _L(f"Wi-Fi kanalı {pc(ap['util'])} dolu", f"Wi-Fi channel is {pc(ap['util'])} busy"),
                     _L("Bunu router'ın kendisi bildiriyor.", "Reported by the router itself."),
                     _L("5 GHz'e geçin ya da router'da kanalı değiştirin.", "Use 5 GHz or change the channel.")))
    g = d["adapter_gen"]
    if g and ap.get("gen") and g > ap["gen"]:
        lim = _L(f" Bağlantı en çok {ap['max_rate']} Mb/s olur.", f" Link tops out at {ap['max_rate']} Mb/s.") \
            if ap.get("max_rate") else ""
        out.append(F("gen", "info", "link", _L(f"Router Wi-Fi {ap['gen']}, bilgisayarınız Wi-Fi {g}",
                                               f"Router is Wi-Fi {ap['gen']}, your PC is Wi-Fi {g}"),
                     _L("Hızı router sınırlıyor; arıza değil.", "The router limits speed; not a fault.") + lim,
                     _L("Daha hızlısı için daha yeni bir router gerekir.", "A newer router would be faster.")))
    sec = ap.get("security") or w.get("auth") or ""
    if sec.startswith(("Open", "Shared", "WEP")) or (ap.get("cipher") or "").startswith("WEP"):
        out.append(F("open", "warn", "link", _L("Wi-Fi şifresiz ya da şifresi çok eski türde", "Wi-Fi is open or uses WEP"),
                     _L("Yakındaki biri trafiğinizi izleyebilir.", "Anyone nearby can watch your traffic."),
                     _L("Router'da WPA2 ya da WPA3 seçin.", "Choose WPA2 or WPA3 on the router.")))


def _router(d, a, up, mark, out):
    gp = d["gw_ping"] or {}
    if not (d["gw_mac"] or gp.get("got") or up):
        mark("router", "bad", _L("cevap yok", "no answer"))
        out.append(F("router_dead", "crit", "router", _L("Router cevap vermiyor", "The router does not answer"),
                     _L(f"Bağlı görünüyorsunuz ama router'a ({a['gateway']}) ulaşılamıyor. Donmuş olabilir.",
                        f"You appear connected but {a['gateway']} is unreachable; it may be frozen."),
                     _L("Router'ı fişten çekip 30 saniye sonra takın, sonra yeniden bağlanın.",
                        "Unplug the router for 30 seconds, then reconnect."), "reconnect" if a["wifi"] else None))
        return "router"
    txt = ms(gp["avg"]) if gp.get("got") else (a["gateway"] or "")
    mark("router", "ok", txt)
    if gp.get("got") and gp["loss"] >= 10:
        mark("router", "warn", _L(f"{pc(gp['loss'])} kayıp", f"{pc(gp['loss'])} loss"))
        out.append(F("lan_loss", "warn", "router", _L(f"Evin içinde veri kayboluyor ({pc(gp['loss'])})",
                                                      f"Data is lost inside your home ({pc(gp['loss'])})"),
                     _L("Kayıp daha router'a giderken oluyor. Operatörle ilgisi yok.",
                        "It is lost before the router; not your provider's fault."),
                     _L("Router'a yaklaşın, 5 GHz'e geçin ya da kabloyla deneyin.", "Move closer, use 5 GHz or a cable.")))
    elif gp.get("got") and (gp["avg"] > 30 or gp["max"] > 250):
        mark("router", "warn", txt)
        out.append(F("lan_slow", "info", "router", _L("Router geç cevap veriyor", "The router answers slowly"),
                     _L(f"Ortalama {ms(gp['avg'])}, en kötü {ms(gp['max'])}. Normali 1–10 ms.",
                        f"Average {ms(gp['avg'])}, worst {ms(gp['max'])}; 1–10 ms is normal."),
                     _L("Wi-Fi kalabalık ya da sinyal zayıf olabilir. Kabloyla karşılaştırın.",
                        "Wi-Fi may be crowded or weak; compare with a cable.")))
    return None


def _modem_isp(d, up, mark, out):
    mp = d["modem_ping"] or {}
    if d["modem"]:
        if not up and not mp.get("got") and not d["isp"]:
            mark("modem", "bad", _L("cevap yok", "no answer"))
            out.append(F("modem_dead", "crit", "modem", _L("Modeme ulaşılamıyor", "The modem is unreachable"),
                         _L(f"Router çalışıyor ama arkasındaki modem ({d['modem']}) cevap vermiyor.",
                            f"The router works but the modem behind it ({d['modem']}) does not answer."),
                         _L("Modemin ışıklarına bakın. Modem ile router arasındaki kabloyu çıkarıp takın, modemi yeniden başlatın.",
                            "Check the modem's lights and the cable to it, then restart it.")))
            return "modem"
        mark("modem", "ok", ms(mp["avg"]) if mp.get("got") else d["modem"])
        if mp.get("got") and mp["loss"] >= 20 and (d["gw_ping"] or {}).get("loss", 0) < 10:
            mark("modem", "warn", _L(f"{pc(mp['loss'])} kayıp", f"{pc(mp['loss'])} loss"))
            out.append(F("modem_loss", "warn", "modem", _L("Router ile modem arasında veri kayboluyor",
                                                           "Data is lost between router and modem"),
                         _L("Router'a kadar sorun yok; kayıp modeme giderken başlıyor.", "It is fine up to the router."),
                         _L("İkisinin arasındaki kabloyu değiştirin.", "Replace the cable between them.")))
    elif up:
        mark("modem", "ok", _L("router'la aynı kutu", "same box as router"))
    if up:
        mark("isp", "ok", d["isp"] or "")
        bp = best_ping(d)
        mark("internet", "ok", ms(bp["avg"]) if bp else "")
        _internet_quality(d, bp, mark, out)
        return None
    if d["isp"]:
        mark("isp", "ok", d["isp"])
        mark("internet", "bad", _L("ulaşılamıyor", "unreachable"))
        out.append(F("isp_core", "crit", "internet", _L("Sorun operatörde", "The problem is at your provider"),
                     _L("Evinizdeki her şey çalışıyor ve operatöre kadar ulaşılıyor; ama ondan ötesi kapalı.",
                        "Your home works and the provider's first device answers, but nothing beyond it."),
                     _L("Operatörü arayın ya da bekleyin. Bu arada telefondan internet paylaşabilirsiniz.",
                        "Call your provider or wait; use your phone's hotspot meanwhile.")))
        return "internet"
    mark("isp", "bad", _L("hat kopuk", "line down"))
    out.append(F("line_down", "crit", "isp", _L("İnternet hattı kopuk", "The internet line is down"),
                 _L("Modem / router cevap veriyor ama ondan sonrası yok. Sorun hatta, modemin operatöre girişinde ya da operatörde.",
                    "Your modem / router answers but nothing beyond it: the line, its login or the provider."),
                 _L("1) Modemin DSL / internet ışığına bakın; yanmıyorsa hat kablosunu çıkarıp takın. "
                    "2) Modemi 30 saniye kapatıp açın. 3) Işık yanıyor ama internet yoksa operatörü arayın.",
                    "1) Check the DSL / Internet light and cable. 2) Power-cycle the modem. 3) If lit, call the provider."),
                 "modem"))
    return "isp"


def _internet_quality(d, bp, mark, out):
    gp = d["gw_ping"] or {}
    if bp and bp["loss"] >= 10 and (gp.get("loss") or 0) < 10:
        mark("internet", "warn", _L(f"{pc(bp['loss'])} kayıp", f"{pc(bp['loss'])} loss"))
        out.append(F("wan_loss", "warn", "internet", _L(f"İnternet hattında veri kayboluyor ({pc(bp['loss'])})",
                                                        f"Data is lost on the internet line ({pc(bp['loss'])})"),
                     _L("Evin içi temiz. Kayıp modemden sonra, yani hatta ya da operatörde.",
                        "Your home is clean; the loss is on the line or at the provider."),
                     _L("Modemi yeniden başlatın. Sürerse operatöre 'paket kaybı var' deyin.",
                        "Restart the modem; if it persists report packet loss to your provider.")))
    elif bp and bp["avg"] > 100 and (gp.get("avg") or 0) < 30:
        mark("internet", "warn", ms(bp["avg"]))
        out.append(F("wan_slow", "warn", "internet", _L(f"İnternet geç cevap veriyor ({ms(bp['avg'])})",
                                                        f"Slow response time ({ms(bp['avg'])})"),
                     _L("Evin içi hızlı, gecikme dışarıda. Biri indirme yapıyor ya da operatör yoğun olabilir.",
                        "The delay is outside your home: a busy line or provider."),
                     _L("Süren indirmeleri durdurup yeniden ölçün.", "Stop downloads and measure again.")))
    elif bp and (bp["jitter"] or 0) > 30:
        out.append(F("jitter", "info", "internet", _L(f"Cevap süresi oynak (±{ms(bp['jitter'])})",
                                                      f"Unstable response time (±{ms(bp['jitter'])})"),
                     _L("Oyunda ve görüntülü görüşmede takılma yapar.", "Causes stutter in games and calls."),
                     _L("Kabloyla deneyin: düzelirse sebep Wi-Fi, düzelmezse hattır.", "Try a cable: if fixed, it was Wi-Fi.")))


def _dns(d, up, mark, out):
    if not d["dns"]:
        mark("dns", "bad", _L("ayar yok", "not set"))
        out.append(F("dns_none", "crit", "dns", _L("DNS adresi yok", "No DNS server set"),
                     _L("DNS, site adlarını adrese çeviren rehberdir. O olmadan siteler açılmaz.",
                        "DNS is the phone book of the internet; sites do not open without it."),
                     _L("Windows ayarları › DNS'ten bir sağlayıcı seçin.", "Choose a provider in Windows tweaks › DNS."), "dns"))
        return "dns"
    good, bad = [x for x in d["dns"] if x["ok"]], [x for x in d["dns"] if not x["ok"]]
    if not good:
        mark("dns", "bad", _L("cevap yok", "no answer"))
        srv = ", ".join(x["server"] for x in d["dns"])
        out.append(F("dns_dead", "crit", "dns", _L("İnternet var ama DNS çalışmıyor", "Internet works but DNS does not"),
                     _L("DNS, site adlarını adrese çeviren rehberdir; o yüzden siteler açılmıyor. ",
                        "DNS is the phone book of the internet. ") +
                     (_L(f"Ayarlı sunucu bozuk ({srv}), başka bir DNS (1.1.1.1) çalışıyor.",
                         f"Your server fails ({srv}) while 1.1.1.1 works.") if (d["dns_public"] or {}).get("ok") else
                      _L("Hiçbir DNS sunucusu cevap vermiyor; ağ engelliyor olabilir.", "No DNS server answers.")),
                     _L("Windows ayarları › DNS'ten Cloudflare ya da Google seçin, modemi yeniden başlatın.",
                        "Pick Cloudflare or Google in Windows tweaks › DNS and restart the modem."), "dns"))
        return "dns"
    mark("dns", "warn" if bad else "ok", ms(min(x["ms"] for x in good)))
    if bad:
        out.append(F("dns_part", "info", "dns", _L("DNS sunucularından biri cevap vermiyor: ", "One DNS server does not answer: ")
                     + ", ".join(x["server"] for x in bad),
                     _L("Diğeri çalışıyor, ama siteler bazen geç açılabilir.", "Sites may sometimes open slowly."),
                     _L("Windows ayarları › DNS'ten başka bir sağlayıcı seçin.", "Choose another DNS provider."), "dns"))
    elif good[0]["ms"] > 120:
        out.append(F("dns_slow", "info", "dns", _L(f"DNS yavaş ({ms(good[0]['ms'])})", f"DNS is slow ({ms(good[0]['ms'])})"),
                     _L("Her yeni site açılırken bu kadar beklersiniz.", "Every new site waits this long."),
                     _L("Windows ayarları › DNS'ten başka bir sağlayıcı seçin.", "Choose a faster DNS provider."), "dns"))
    return None


def _web(d, mark, out):
    w = d["web"]
    if (w and w["ok"]) or (d["https"] and not w):
        mark("web", "ok")
        return None
    if w and (300 <= w["status"] < 400 or w["status"] in (200, 511)):
        mark("web", "bad", _L("giriş sayfası", "sign-in page"))
        out.append(F("portal", "crit", "web", _L("Ağ önce giriş yapmanızı istiyor", "The network wants you to sign in"),
                     _L("Okul, otel ya da kafe ağı sizi kendi sayfasına yönlendiriyor. Operatörün uyarı sayfası da olabilir.",
                        "The network redirects you to its own page.") + (f" ({w['location']})" if w["location"] else ""),
                     _L("Tarayıcıda açılan giriş sayfasını doldurun.", "Complete the sign-in page in your browser."), "portal"))
        return "web"
    if d["https"]:
        mark("web", "ok")
        return None
    mark("web", "bad", _L("açılmıyor", "fails"))
    out.append(F("web_blocked", "crit", "web", _L("İnternet var ama siteler açılmıyor", "Internet works but sites fail"),
                 _L("Bağlantı ve DNS çalışıyor, web engelleniyor. Genelde sebep VPN, antivirüs ya da güvenlik duvarıdır.",
                    "Something blocks the web: usually a VPN, antivirus or firewall."),
                 _L("VPN'i ve antivirüsün web korumasını kapatıp deneyin.", "Turn off VPN / web protection and retry.")))
    return "web"


def _extras(d, up, out):
    if d["proxy"] and d["proxy_ok"] is False:
        out.append(F("proxy", "warn", "web", _L("Vekil sunucu (proxy) ayarlı ama çalışmıyor", "A proxy is set but unreachable"),
                     _L(f"Tarayıcı siteleri {d['proxy']} üzerinden açmaya çalışıyor, orası kapalı.",
                        f"Browsers go through {d['proxy']}, which is down."),
                     _L("Ayarlar › Ağ › Proxy'den kapatın.", "Turn it off in Settings › Network › Proxy."), "settings_proxy"))
    elif d["proxy"]:
        out.append(F("proxy_on", "info", "web", _L(f"Vekil sunucu (proxy) açık: {d['proxy']}", f"Proxy in use: {d['proxy']}"),
                     _L("Siteler bu sunucu üzerinden açılıyor.", "Sites are opened through it.")))
    if d["clock"] is not None and abs(d["clock"]) > 300:
        out.append(F("clock", "warn", "web", _L(f"Bilgisayarın saati {abs(d['clock']) // 60} dakika yanlış",
                                                f"Clock is off by {abs(d['clock']) // 60} min"),
                     _L("Saat yanlışsa güvenli siteler 'sertifika hatası' verir.", "Secure sites fail with a wrong clock."),
                     _L("Ayarlar › Saat'ten 'Şimdi eşitle'ye basın.", "Sync the clock in Settings."), "settings_time"))
    vpn = [x for x in d["adapters"] if x["vpn"] and x["connected"]]
    if vpn:
        out.append(F("vpn", "info", "internet", _L("VPN bağlı: ", "VPN connected: ") + vpn[0]["desc"],
                     _L("Yavaşlık ya da açılmayan siteler VPN'den olabilir.", "Slowness or blocked sites may come from it."),
                     _L("Sorun varsa VPN'i kapatıp yeniden sınayın.", "If there is a problem, test without it.")))
    if d["mtu"] and d["mtu"] < 1400:
        out.append(F("mtu", "info", "internet", _L(f"Paket boyutu küçük (MTU {d['mtu']})", f"Small packet size (MTU {d['mtu']})"),
                     _L("VPN'den ya da hattan olabilir. Bazı siteler yarım yüklenebilir.", "Some sites may half-load.")))
    if any(h["ip"] and P.is_cgnat(h["ip"]) for h in d["hops"]):
        out.append(F("cgnat", "info", "isp", _L("Operatör, dış adresinizi başkalarıyla paylaştırıyor olabilir (CGNAT)",
                                                "Your provider may share your public address (CGNAT)"),
                     _L("Yol üzerinde paylaşımlı adres var. Gezinmeyi etkilemez; dışarıdan evdeki kameraya ya da oyun sunucusuna "
                        "bağlanmak çalışmayabilir.", "Browsing is fine; connecting into your home may not work."),
                     _L("Gerekiyorsa operatörden sabit IP isteyin.", "Ask for a static IP if needed.")))
    if d["modem"] and up:
        out.append(F("double_nat", "info", "modem", _L("Modem ve router arka arkaya bağlı (çift NAT)",
                                                       "Modem and router are stacked (double NAT)"),
                     _L("İkisi de adres dağıtıyor. Gezinmeyi etkilemez; bazı oyunlar 'NAT katı' der.",
                        "Browsing is fine; games may report strict NAT."),
                     _L("Oyunda sorun olursa router'ı 'erişim noktası' kipine alın.", "Use access-point mode if it bothers you.")))
    if d["hosts"]:
        n = [h for _ip, h in d["hosts"]]
        out.append(F("hosts", "info", "dns", _L(f"hosts dosyasında {len(n)} elle yönlendirme var", f"hosts file has {len(n)} overrides"),
                     ", ".join(n[:4]) + ("…" if len(n) > 4 else "") +
                     (_L(" Bu kadar çok satırı genelde bir program ya da engelleme listesi ekler.", " Likely added by a program or block list.")
                      if len(n) > 50 else ""), _L("Yalnızca bu siteler açılmıyorsa sebebi budur.", "Only matters if those sites fail.")))


def diagnose(progress=None):
    d = gather(progress)
    return {"data": d, **verdict(d)}


# ------------------------------------------------------------------------------------------------ dış adres / hız
def public_ip():
    """Dış IP ve ülke (yalnızca istenince; cloudflare.com'a tek istek)."""
    r = P.http("https://www.cloudflare.com/cdn-cgi/trace", 6, 4000, verify=True)
    if not r or r["status"] != 200:
        return None
    kv = dict(ln.split("=", 1) for ln in r["text"].splitlines() if "=" in ln)
    return {"ip": P.clean(kv.get("ip"), 45), "country": P.clean(kv.get("loc"), 4), "pop": P.clean(kv.get("colo"), 6)}


def speed_test(seconds=8, progress=None):
    """İndirme / yükleme hızı (Mb/s) ve hat doluyken gecikme; speed.cloudflare.com, 4 bağlantı. ~2 × seconds sürer."""
    import ssl
    import threading
    from http.client import HTTPException, HTTPSConnection
    ctx = ssl.create_default_context()
    host = "speed.cloudflare.com"
    res = {"idle_ms": P.ping("1.1.1.1", 8, 1000)["avg"], "down": None, "up": None, "down_ms": None, "up_ms": None,
           "bytes": 0}
    chunk = b"\0" * 65536

    def run(kind):
        total, lock = [0], threading.Lock()
        start = time.monotonic()
        stop = start + seconds

        def add(n):
            with lock:
                total[0] += n

        def worker():
            while time.monotonic() < stop:
                c = HTTPSConnection(host, timeout=6, context=ctx)
                try:
                    if kind == "down":
                        c.request("GET", "/__down?bytes=25000000", headers={"User-Agent": "Mozilla/5.0"})
                        r = c.getresponse()
                        if r.status != 200:
                            return
                        while time.monotonic() < stop and (b := r.read(65536)):
                            add(len(b))
                    else:
                        size = 160 * len(chunk)
                        c.putrequest("POST", "/__up")
                        c.putheader("User-Agent", "Mozilla/5.0")
                        c.putheader("Content-Type", "application/octet-stream")
                        c.putheader("Content-Length", str(size))
                        c.endheaders()
                        sent = 0
                        while sent < size and time.monotonic() < stop:
                            c.send(chunk)
                            sent += len(chunk)
                            add(len(chunk))
                        if sent >= size:
                            c.getresponse().read()
                except (OSError, HTTPException):
                    time.sleep(0.2)
                finally:
                    c.close()
        ws = [threading.Thread(target=worker, daemon=True) for _ in range(4)]
        for w in ws:
            w.start()
        marks, lat = [], []
        while time.monotonic() < stop:
            r = P.echo("1.1.1.1", 1500)
            now = time.monotonic()
            if r["status"] == 0 and now - start > 1.5:
                lat.append(r["ms"])
            with lock:
                marks.append((now, total[0]))
            if progress:
                progress(kind, marks[-1][1] * 8 / 1e6 / max(0.1, now - start))
            time.sleep(0.25)
        for w in ws:
            w.join(2)
        res["bytes"] += total[0]
        base = next((m for m in marks if m[0] - start >= 2), None)      # ilk 2 sn ısınma, sayılmaz
        if base and marks[-1][0] > base[0] and marks[-1][1] > base[1]:
            res[kind] = round((marks[-1][1] - base[1]) * 8 / 1e6 / (marks[-1][0] - base[0]), 1)
        if lat:
            res[kind + "_ms"] = round(sum(lat) / len(lat), 1)
    run("down")
    run("up")
    return res


def speed_notes(r, routers=(), wifi_cur=None):
    """Hız sonucunu sade dille yorumlar. Saf işlev."""
    out = []
    worst = max(r.get("down_ms") or 0, r.get("up_ms") or 0)
    if r.get("idle_ms") and worst - r["idle_ms"] > 60:
        out.append(_L(f"Hat doluyken cevap süresi {ms(r['idle_ms'])} → {ms(worst)} oluyor: evde biri indirme yaparken oyun ve "
                      "görüşme takılır. Router'da QoS (öncelik) açmak yardım eder.",
                      f"Response time rises {ms(r['idle_ms'])} → {ms(worst)} under load; enable QoS on the router."))
    lim = [x["lan_mbps"] for x in routers if x.get("lan_mbps")]
    if lim and min(lim) <= 100 and (r.get("down") or 0) >= 80:
        out.append(_L("Router'ın kablo girişi 100 Mb/s. İnternet paketiniz daha hızlı olsa bile bunu geçemezsiniz.",
                      "The router's port is 100 Mb/s; that is your ceiling."))
    rx = (wifi_cur or {}).get("rx_mbps")
    if rx and (r.get("down") or 0) > rx * 0.45:
        out.append(_L(f"Hızı Wi-Fi sınırlıyor olabilir: {rx} Mb/s'lik bağlantı gerçekte yaklaşık {rx // 2} Mb/s verir.",
                      f"Wi-Fi may be the limit: a {rx} Mb/s link really gives about {rx // 2} Mb/s."))
    return out
