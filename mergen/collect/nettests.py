"""İnternet testleri (İnternet › Testler, CLI `net test`, MCP `network_test`): hız, bağlantı kararlılığı, DNS hızı,
site / servis erişimi, rota + MTU, IPv6.

Her test yalnızca kullanıcı başlatınca çalışır ve internete küçük sınama paketleri yollar (hız testi hariç; o
birkaç yüz MB harcayabilir). Kişisel veri gönderilmez, hiçbir ayar değişmez. Ölçüm işlevleri (`run_*`) ağa çıkar;
`grade_*`, `*_verdict`, `view()` saf işlevlerdir (test edilir). Son sonuçlar `cache/nettests.json`, hız geçmişi
`cache/net-speed.json` (son 30)."""
import concurrent.futures as cf
import os
import socket
import ssl
import statistics
import time

from ..config import CACHE_DIR, read_json, write_json
from ..i18n import is_tr
from . import netprobe as P

KINDS = ("speed", "stability", "dns", "sites", "route", "ipv6")
LAST_FILE = os.path.join(CACHE_DIR, "nettests.json")
SPEED_FILE = os.path.join(CACHE_DIR, "net-speed.json")

# WinUtil dns.json adlarıyla aynı (Windows ayarları › DNS'te tek tıkla seçilebilsin)
DNS_PUBLIC = [("Cloudflare", "1.1.1.1"), ("Google", "8.8.8.8"), ("Quad9", "9.9.9.9"),
              ("AdGuard_Ads_Trackers", "94.140.14.14"), ("Open_DNS", "208.67.222.222")]
DNS_NAMES = ("google.com", "youtube.com", "wikipedia.org", "microsoft.com", "whatsapp.net", "github.com",
             "instagram.com", "amazon.com")
# (ad, adres) — sık kullanılan servisler; erişim engeli / DNS sorunu / yavaşlık burada görünür
SITES = [("Google", "www.google.com"), ("YouTube", "www.youtube.com"), ("Wikipedia", "www.wikipedia.org"),
         ("GitHub", "github.com"), ("Microsoft", "www.microsoft.com"), ("Windows Update", "update.microsoft.com"),
         ("Steam", "store.steampowered.com"), ("Discord", "discord.com"), ("WhatsApp", "web.whatsapp.com"),
         ("Instagram", "www.instagram.com"), ("X", "x.com"), ("Zoom", "zoom.us"), ("Teams", "teams.microsoft.com"),
         ("Netflix", "www.netflix.com"), ("Spotify", "open.spotify.com"), ("Cloudflare", "www.cloudflare.com")]
IPV6_TARGETS = ("2606:4700:4700::1111", "2001:4860:4860::8888")


def _L(tr, en):
    return tr if is_tr() else en


def _ms(v):
    return "—" if v is None else (f"{v:.0f} ms" if v >= 10 else f"{v:.1f} ms".replace(".", "," if is_tr() else "."))


def _mbps(v):
    if v is None:
        return "—"
    s = f"{v:.0f}" if v >= 100 else f"{v:.1f}"
    return (s.replace(".", ",") if is_tr() else s) + " Mb/s"


# ================================================================================================ hız
def grade_bloat(idle, loaded):
    """Hat doluyken eklenen gecikme → not (A+…F). Saf. (Waveform / DSLReports ölçeği)"""
    if idle is None or loaded is None:
        return None
    add = max(0.0, loaded - idle)
    for lim, g in ((5, "A+"), (30, "A"), (60, "B"), (200, "C"), (400, "D")):
        if add < lim:
            return g
    return "F"


def speed_uses(r):
    """Bu hız neye yeter → [(metin, uygun mu)]. Saf."""
    d, u, idle = r.get("down") or 0, r.get("up") or 0, r.get("idle_ms")
    g = r.get("grade")
    good_lat = g in ("A+", "A", "B")
    return [
        (_L("Web, e-posta, müzik", "Web, e-mail, music"), d >= 2),
        (_L("HD video (1080p)", "HD video (1080p)"), d >= 8),
        (_L("4K video", "4K video"), d >= 25),
        (_L("Görüntülü görüşme (HD)", "HD video calls"), d >= 4 and u >= 3 and g not in ("D", "F")),
        (_L("Online oyun", "Online gaming"), idle is not None and idle <= 60 and good_lat),
        (_L("Evde aynı anda birkaç 4K yayın", "Several 4K streams at once"), d >= 100),
        (_L("Büyük dosya / yedek yükleme", "Uploading large files / backups"), u >= 20),
    ]


def download_time(mbps, gb=10):
    """`gb` GB indirmenin yaklaşık süresi (sn) — 10 GB'lık oyun güncellemesi gibi. Saf."""
    return None if not mbps else round(gb * 8000 / mbps)


def run_speed(progress=None, seconds=8):
    from . import netdiag
    r = netdiag.speed_test(seconds, progress)
    r["grade"] = grade_bloat(r.get("idle_ms"), max(r.get("down_ms") or 0, r.get("up_ms") or 0) or None)
    if r.get("down") or r.get("up"):
        hist = read_json(SPEED_FILE) or []
        hist.append({"time": time.time(), "down": r["down"], "up": r["up"], "idle_ms": r["idle_ms"], "grade": r["grade"]})
        write_json(SPEED_FILE, hist[-30:])
    return r


def speed_history():
    return read_json(SPEED_FILE) or []


# ================================================================================================ kararlılık
def _gateway():
    from . import netinfo
    a = netinfo.primary(netinfo.adapters())
    return a.get("gateway") if a else None


def run_stability(progress=None, seconds=30, interval=0.5, gateway="auto"):
    """Router'a ve internete (1.1.1.1, 8.8.8.8) aynı anda ping; kayıp ve titreşim nerede başlıyor?"""
    gw = _gateway() if gateway == "auto" else gateway
    targets = ([("router", gw)] if gw else []) + [("cloudflare", "1.1.1.1"), ("google", "8.8.8.8")]
    times = {k: [] for k, _ in targets}
    sent = 0
    end = time.monotonic() + seconds
    with cf.ThreadPoolExecutor(len(targets)) as ex:
        for _k, ip in targets:               # ısınma
            P.echo(ip, 600)
        while time.monotonic() < end:
            t0 = time.monotonic()
            res = list(ex.map(lambda kv: P.echo(kv[1], 1000), targets))
            sent += 1
            for (k, _ip), r in zip(targets, res):
                if r["status"] == 0:
                    times[k].append(r["ms"])
            if progress:
                left = max(0, end - time.monotonic())
                progress(_L(f"Ölçülüyor… {left:.0f} sn", f"Measuring… {left:.0f} s"))
            time.sleep(max(0.0, interval - (time.monotonic() - t0)))
    out = {"seconds": seconds, "gateway": gw, "targets": {}}
    for k, _ip in targets:
        s = P.stats(times[k], sent)
        s["spikes"] = sum(1 for x in times[k] if s["avg"] is not None and x > s["avg"] + 100)
        out["targets"][k] = s
    return out


def stability_verdict(r):
    """→ {"where": local/isp/none/down, "quality", "uses": [(metin, uygun)], "notes": [...]}. Saf."""
    tg = r.get("targets") or {}
    gw = tg.get("router")
    net = [v for k, v in tg.items() if k != "router"]
    best = min(net, key=lambda s: (s["loss"], s["avg"] if s["avg"] is not None else 1e9)) if net else None
    notes = []
    if not best or not best["got"]:
        return {"where": "down", "quality": "bad", "uses": [],
                "notes": [_L("İnternete hiç ping cevabı gelmedi; İnternet › Durum sınamasına bakın.",
                             "No ping replies from the internet; run the Internet › Status check.")]}
    gw_silent = gw is not None and gw["got"] == 0
    if gw_silent:
        notes.append(_L("Router ping'e cevap vermiyor (bazı modemler kapatır); yerel ağ ayrı ölçülemedi.",
                        "The router does not answer pings (some block it); the local link could not be measured."))
    where = "none"
    if gw and not gw_silent and (gw["loss"] >= 3 or (gw["jitter"] or 0) > 20):
        where = "local"
        notes.append(_L(f"Kayıp / dalgalanma daha router'a giderken başlıyor (kayıp %{gw['loss']}, titreşim "
                        f"{_ms(gw['jitter'])}): sorun Wi-Fi'de ya da kabloda. Router'a yaklaşın, 5 GHz'e geçin ya da kablo deneyin.",
                        f"Loss / jitter starts on the way to the router (loss {gw['loss']}%, jitter {_ms(gw['jitter'])}): "
                        "the problem is Wi-Fi or the cable. Move closer, use 5 GHz or try a cable."))
    elif best["loss"] >= 2 or (best["jitter"] or 0) > 30:
        where = "isp"
        notes.append(_L(f"Router'a kadar temiz, sonrasında kayıp %{best['loss']} / titreşim {_ms(best['jitter'])}: "
                        "sorun hatta ya da operatörde. Sürüyorsa bu sonucu operatöre gösterin.",
                        f"Clean up to the router, then loss {best['loss']}% / jitter {_ms(best['jitter'])}: the line or "
                        "provider. If it persists, show this result to your provider."))
    j, loss, avg = best["jitter"] or 0, best["loss"], best["avg"] or 0
    quality = "good" if loss == 0 and j < 5 and avg < 40 else "ok" if loss < 1 and j < 15 else \
        "fair" if loss < 3 and j < 30 else "bad"
    uses = [(_L("Online oyun", "Online gaming"), loss < 1 and j < 15 and avg < 60),
            (_L("Görüntülü görüşme", "Video calls"), loss < 2 and j < 30 and avg < 150),
            (_L("Video izleme", "Streaming"), loss < 5),
            (_L("Web / e-posta", "Web / e-mail"), loss < 10)]
    if best["spikes"]:
        notes.append(_L(f"{best['spikes']} kez ani gecikme sıçraması (+100 ms üstü) oldu: oyunda takılma olarak hissedilir.",
                        f"{best['spikes']} latency spikes (+100 ms): felt as stutter in games."))
    return {"where": where, "quality": quality, "uses": uses, "notes": notes}


# ================================================================================================ DNS hızı
def current_dns():
    from . import netinfo
    a = netinfo.primary(netinfo.adapters())
    return [x for x in (a or {}).get("dns", []) if ":" not in x][:2] if a else []


def run_dns(progress=None, rounds=2):
    """Şu anki DNS + bilinen genel DNS'ler: her sunucuya her addan `rounds` soru → medyan süre, başarı."""
    servers = [(_L("Şu anki", "Current") + f" ({ip})", ip, True) for ip in current_dns()]
    servers += [(n, ip, False) for n, ip in DNS_PUBLIC if ip not in {s[1] for s in servers}]

    def bench(srv):
        name, ip, cur = srv
        ms, ok = [], 0
        for _ in range(rounds):
            for n in DNS_NAMES:
                q = P.dns_query(ip, n, 1.5)
                if q["ok"]:
                    ok += 1
                    ms.append(q["ms"])
        total = rounds * len(DNS_NAMES)
        return {"name": name, "ip": ip, "current": cur, "median": round(statistics.median(ms), 1) if ms else None,
                "ok": round(100 * ok / total)}
    if progress:
        progress(_L("DNS sunucuları sınanıyor…", "Testing DNS servers…"))
    with cf.ThreadPoolExecutor(len(servers) or 1) as ex:
        rows = list(ex.map(bench, servers))
    return {"servers": rank_dns(rows)}


def rank_dns(rows):
    """Başarılı ve hızlı olan önce. Saf."""
    return sorted(rows, key=lambda r: (r["ok"] < 90, r["median"] if r["median"] is not None else 1e9))


def dns_verdict(r):
    rows = r.get("servers") or []
    ok = [x for x in rows if x["ok"] >= 90 and x["median"] is not None]
    cur = [x for x in rows if x["current"]]
    notes, suggest = [], None
    if not ok:
        return {"suggest": None, "notes": [_L("Hiçbir DNS sunucusu cevap vermedi.", "No DNS server answered.")]}
    best = ok[0]
    c = next((x for x in cur if x["ok"] >= 90 and x["median"] is not None), None)
    if cur and not c:
        notes.append(_L("Şu anki DNS sorulara düzgün cevap vermiyor: siteler açılmıyorsa sebep bu olabilir.",
                        "The current DNS fails to answer reliably: this may be why sites don't open."))
        suggest = best
    elif c and c is not best and c["median"] - best["median"] > 15:
        notes.append(_L(f"{best['name'].replace('_', ' ')} şu anki DNS'ten {c['median'] - best['median']:.0f} ms daha hızlı. "
                        "Her sitenin ilk açılışı bu kadar hızlanır.",
                        f"{best['name'].replace('_', ' ')} is {c['median'] - best['median']:.0f} ms faster than your current DNS; "
                        "each site's first load gets that much faster."))
        suggest = best
    else:
        notes.append(_L("Şu anki DNS yeterince hızlı; değiştirmek fark etmez.",
                        "Your current DNS is fast enough; switching makes no real difference."))
    return {"suggest": suggest if suggest and not suggest["current"] else None, "notes": notes}


# ================================================================================================ site / servis erişimi
def _probe_site(host, timeout=5.0):
    r = {"host": host, "dns_ms": None, "ip": None, "alt_ip": None, "tcp_ms": None, "tls_ms": None, "http": None,
         "error": None}
    t0 = time.perf_counter()
    try:
        ip = socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_STREAM)[0][4][0]
        r["dns_ms"], r["ip"] = round((time.perf_counter() - t0) * 1000, 1), ip
    except OSError:
        r["error"] = "dns"
    if r["ip"] is None or not _public(r["ip"]):      # ikinci görüş: 1.1.1.1 ne diyor?
        q = P.dns_query("1.1.1.1", host, 2.0)
        r["alt_ip"] = q["ips"][0] if q["ok"] else None
        if r["ip"] is None:
            return r
    sock = None
    try:
        t1 = time.perf_counter()
        sock = socket.create_connection((r["ip"], 443), timeout)
        r["tcp_ms"] = round((time.perf_counter() - t1) * 1000, 1)
    except OSError:
        r["error"] = "tcp"
        return r
    try:
        t2 = time.perf_counter()
        ctx = ssl.create_default_context()
        with ctx.wrap_socket(sock, server_hostname=host) as s:
            sock = None
            r["tls_ms"] = round((time.perf_counter() - t2) * 1000, 1)
            s.settimeout(timeout)
            s.sendall(f"HEAD / HTTP/1.1\r\nHost: {host}\r\nUser-Agent: Mozilla/5.0\r\nConnection: close\r\n\r\n".encode())
            line = s.recv(256).split(b"\r\n", 1)[0].decode("latin-1", "replace")
            parts = line.split()
            r["http"] = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else None
            if r["http"] is None:
                r["error"] = "http"
    except ssl.SSLCertVerificationError:
        r["error"] = "cert"
    except (ssl.SSLError, ConnectionResetError, ConnectionAbortedError):
        r["error"] = "reset"
    except OSError:
        r["error"] = "http"
    finally:
        if sock is not None:
            sock.close()
    r["total_ms"] = round(sum(x or 0 for x in (r["dns_ms"], r["tcp_ms"], r["tls_ms"])), 1)
    return r


def _public(ip):
    try:
        import ipaddress
        a = ipaddress.ip_address(ip)
        return not (a.is_private or a.is_loopback or a.is_unspecified or a.is_link_local)
    except ValueError:
        return False


def site_state(r):
    """→ ok / slow / dns_fail / dns_block / tcp_fail / reset / cert / http_fail. Saf."""
    if r.get("ip") is None:
        return "dns_block" if r.get("alt_ip") else "dns_fail"
    if not _public(r["ip"]):
        return "dns_block"
    e = r.get("error")
    if e == "tcp":
        return "tcp_fail"
    if e in ("reset", "cert"):
        return e
    if e == "http":
        return "http_fail"
    return "slow" if (r.get("total_ms") or 0) > 1500 else "ok"


SITE_TEXT = {
    "ok": ("açılıyor", "reachable"), "slow": ("yavaş", "slow"),
    "dns_fail": ("adres çözülemedi (DNS)", "name not resolved (DNS)"),
    "dns_block": ("DNS engeli olabilir — başka DNS'te açılıyor", "possible DNS block — resolves on another DNS"),
    "tcp_fail": ("bağlantı kurulamadı (engel ya da sunucu kapalı)", "cannot connect (blocked or down)"),
    "reset": ("bağlantı kesildi (erişim engeli olabilir)", "connection reset (possible block)"),
    "cert": ("sertifika tutmuyor (araya giren var: engel sayfası, antivirüs ya da vekil)",
             "certificate mismatch (something intercepts: block page, antivirus or proxy)"),
    "http_fail": ("bağlandı ama cevap yok", "connected but no answer"),
}


def run_sites(progress=None):
    if progress:
        progress(_L("Siteler deneniyor…", "Trying sites…"))
    with cf.ThreadPoolExecutor(8) as ex:
        res = list(ex.map(lambda s: _probe_site(s[1]), SITES))
    for (name, _h), r in zip(SITES, res):
        r["name"] = name
        r["state"] = site_state(r)
    return {"sites": res}


def sites_verdict(r):
    rows = r.get("sites") or []
    bad = [x for x in rows if x["state"] not in ("ok", "slow")]
    notes = []
    if not rows:
        return {"notes": []}
    if len(bad) == len(rows):
        notes.append(_L("Hiçbir site açılmıyor: sorun genel bağlantıda — İnternet › Durum'a bakın.",
                        "No site opens: the connection itself is down — see Internet › Status."))
    elif any(x["state"] == "dns_block" for x in bad):
        notes.append(_L("Bazı siteler şu anki DNS'te açılmıyor ama başka DNS'te çözülüyor: DNS engeli ya da bozuk DNS. "
                        "Windows ayarları › DNS'ten başka bir DNS seçmek çözer.",
                        "Some sites fail on the current DNS but resolve elsewhere: DNS block or broken DNS. "
                        "Choosing another DNS in Windows settings › DNS fixes it."))
    if any(x["state"] in ("reset", "tcp_fail") for x in bad) and len(bad) < len(rows):
        notes.append(_L("Bağlantısı kesilen siteler operatör düzeyinde engellenmiş olabilir; DNS değiştirmek bunu çözmez.",
                        "Sites whose connection is reset may be blocked by the provider; changing DNS won't help."))
    if any(x["state"] == "cert" for x in bad):
        notes.append(_L("Sertifika tutmayan sitelerde araya bir şey giriyor (engel sayfası, antivirüsün web koruması ya da "
                        "şirket vekili). Bu sitelere parola girmeyin.",
                        "Something intercepts the certificate (block page, antivirus web shield or corporate proxy). "
                        "Don't type passwords there."))
    if not bad:
        notes.append(_L("Denenen tüm siteler açılıyor.", "All tested sites are reachable."))
    return {"notes": notes}


# ================================================================================================ rota + MTU
def run_route(progress=None, target="1.1.1.1"):
    if progress:
        progress(_L("Rota izleniyor…", "Tracing route…"))
    hops = P.trace(target, 20, 900)
    if progress:
        progress(_L("Paket boyutu (MTU) ölçülüyor…", "Measuring packet size (MTU)…"))
    return {"target": target, "hops": hops, "mtu": P.path_mtu(target)}


def route_verdict(r):
    hops, mtu = r.get("hops") or [], r.get("mtu")
    notes = []
    priv = [h for h in hops if h["ip"] and P.is_private(h["ip"])]
    if len(priv) >= 2:
        notes.append(_L(f"Yolda {len(priv)} yerel ağ cihazı var (modem + router, çift NAT). Genelde sorun değil; oyun / "
                        "port yönlendirme sorun çıkarırsa modemi köprü kipine alın.",
                        f"{len(priv)} local routers on the path (double NAT). Usually fine; if games / port forwarding "
                        "fail, put the modem in bridge mode."))
    if any(h["ip"] and P.is_cgnat(h["ip"]) for h in hops):
        notes.append(_L("Yolda operatörün paylaşımlı adres aralığı (100.64/10) var: dış IP'niz başkalarıyla ortak olabilir "
                        "(CGNAT). Öyleyse dışarıdan bu bilgisayara bağlantı (port yönlendirme, kendi sunucunuz) çalışmaz; "
                        "gerekirse operatörden gerçek / sabit IP isteyin. Modem / router sekmesindeki dış adres kesin olanı gösterir.",
                        "The provider's shared range (100.64/10) is on the path: your public IP may be shared (CGNAT). If "
                        "so, incoming connections (port forwarding, own servers) won't work; ask for a real / static IP. "
                        "The WAN address on the Modem / router tab tells for sure."))
    prev = None
    for h in hops:
        if h["ms"] is None:
            continue
        if prev is not None and h["ms"] - prev > 60:
            notes.append(_L(f"{h['hop']}. durakta gecikme {_ms(prev)} → {_ms(h['ms'])} sıçrıyor (uzak bağlantı / yurt "
                            "dışı çıkışı ya da yoğun bir düğüm).",
                            f"Latency jumps {_ms(prev)} → {_ms(h['ms'])} at hop {h['hop']} (long link or a busy node)."))
            break
        prev = h["ms"]
    if mtu:
        if mtu >= 1500:
            notes.append(_L("Paket boyutu 1500: tam, sorun yok.", "Packet size 1500: full size, fine."))
        elif mtu >= 1480:
            notes.append(_L(f"Paket boyutu {mtu}: fiber / ADSL (PPPoE) hatlarda normal.",
                            f"Packet size {mtu}: normal on PPPoE (fiber / DSL) lines."))
        else:
            notes.append(_L(f"Paket boyutu {mtu}: düşük. VPN / tünel varsa normal; yoksa bazı sitelerin yarım açılmasına "
                            "yol açabilir.", f"Packet size {mtu}: low. Normal with a VPN / tunnel; otherwise some sites "
                            "may half-load."))
    return {"notes": notes}


# ================================================================================================ IPv6
def run_ipv6(progress=None):
    if progress:
        progress(_L("IPv6 deneniyor…", "Testing IPv6…"))
    local = []
    try:
        for fam, _t, _p, _c, sa in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET6):
            ip = sa[0].split("%")[0]
            if not ip.startswith(("fe80", "::1")) and ip not in local:
                local.append(ip)
    except OSError:
        pass
    reach = {}
    for ip in IPV6_TARGETS:
        try:
            t0 = time.perf_counter()
            with socket.create_connection((ip, 443), 2):
                reach[ip] = round((time.perf_counter() - t0) * 1000, 1)
        except OSError:
            reach[ip] = None
    return {"global": [x for x in local if not x.startswith(("fd", "fc"))], "reach": reach}


def ipv6_verdict(r):
    ok = [v for v in (r.get("reach") or {}).values() if v is not None]
    if ok:
        return {"state": "ok", "notes": [_L(f"IPv6 çalışıyor ({_ms(min(ok))}). Yeni nesil adresleme; oyun ve görüşmelerde "
                                             "bazen daha doğrudan bağlantı sağlar.",
                                             f"IPv6 works ({_ms(min(ok))}). Next-generation addressing; sometimes gives more "
                                             "direct connections for games and calls.")]}
    if r.get("global"):
        return {"state": "broken", "notes": [_L("Bilgisayarın IPv6 adresi var ama internete IPv6 ile çıkılamıyor. Bazı "
                                                 "siteler bu yüzden geç açılabilir; router'da IPv6'yı kapatıp açmak ya da "
                                                 "operatöre sormak gerekir.",
                                                 "The PC has an IPv6 address but cannot reach the internet over IPv6; some "
                                                 "sites may load slowly. Toggle IPv6 on the router or ask your provider.")]}
    return {"state": "none", "notes": [_L("Bu bağlantıda IPv6 yok. Sorun değil: her şey IPv4 ile çalışır.",
                                          "No IPv6 on this connection. That's fine: everything works over IPv4.")]}


# ================================================================================================ ortak
RUN = {"speed": run_speed, "stability": run_stability, "dns": run_dns, "sites": run_sites, "route": run_route,
       "ipv6": run_ipv6}


def run(kind, progress=None):
    """Testi çalıştırır, sonucu `cache/nettests.json`'a yazar → sonuç sözlüğü."""
    r = RUN[kind](progress)
    last = read_json(LAST_FILE) or {}
    last[kind] = {"time": time.time(), "result": r}
    write_json(LAST_FILE, last)
    return r


def last():
    return read_json(LAST_FILE) or {}


def view(kind, r):
    """Arayüz ve CLI için ortak görünüm (saf) → {"metrics": [(ad, değer)], "rows": [(ad, değer, not, iyi mi)],
    "notes": [...], "suggest_dns": WinUtil adı | None}."""
    out = {"metrics": [], "rows": [], "notes": [], "suggest_dns": None}
    if kind == "speed":
        if not r.get("down") and not r.get("up"):
            out["notes"] = [_L("Hız ölçülemedi (sunucuya ulaşılamadı).", "Speed could not be measured (server unreachable).")]
            return out
        loaded = max(r.get("down_ms") or 0, r.get("up_ms") or 0) or None
        out["metrics"] = [(_L("İndirme", "Download"), _mbps(r.get("down"))), (_L("Yükleme", "Upload"), _mbps(r.get("up"))),
                          (_L("Gecikme", "Latency"), _ms(r.get("idle_ms"))),
                          (_L("Yük altında", "Under load"), _ms(loaded)),
                          (_L("Yük notu", "Load grade"), r.get("grade") or "—")]
        out["rows"] = [(n, "", "", ok) for n, ok in speed_uses(r)]
        sec = download_time(r.get("down"))
        if sec:
            out["notes"].append(_L(f"10 GB'lık bir oyun güncellemesi yaklaşık {_dur(sec)} sürer.",
                                   f"A 10 GB game update takes about {_dur(sec)}."))
        from . import netdiag
        out["notes"] += netdiag.speed_notes(r)
    elif kind == "stability":
        v = stability_verdict(r)
        names = {"router": "Router", "cloudflare": "Cloudflare (1.1.1.1)", "google": "Google (8.8.8.8)"}
        best = [s for k, s in (r.get("targets") or {}).items() if k != "router" and s["got"]]
        if best:
            b = min(best, key=lambda s: (s["loss"], s["avg"]))
            out["metrics"] = [(_L("Gecikme", "Latency"), _ms(b["avg"])), (_L("Titreşim", "Jitter"), _ms(b["jitter"])),
                              (_L("Kayıp", "Loss"), f"%{b['loss']}" if is_tr() else f"{b['loss']}%"),
                              (_L("Kalite", "Quality"), {"good": _L("Çok iyi", "Excellent"), "ok": _L("İyi", "Good"),
                                                         "fair": _L("Orta", "Fair"), "bad": _L("Kötü", "Poor")}[v["quality"]])]
        for k, s in (r.get("targets") or {}).items():
            out["rows"].append((names.get(k, k), f"{_ms(s['avg'])} · ± {_ms(s['jitter'])}" if s["got"] else "—",
                                (_L("kayıp %", "loss ") + str(s["loss"]) + ("" if is_tr() else "%")) if s["got"] else
                                _L("cevap yok", "no reply"), s["got"] > 0 and s["loss"] < 2))
        out["rows"] += [(n, "", "", ok) for n, ok in v["uses"]]
        out["notes"] = v["notes"]
    elif kind == "dns":
        v = dns_verdict(r)
        for x in r.get("servers") or []:
            out["rows"].append((x["name"].replace("_", " ") + ("" if x["current"] else f" ({x['ip']})"),
                                _ms(x["median"]), (_L("başarı %", "success ") + str(x["ok"]) + ("" if is_tr() else "%")),
                                x["ok"] >= 90))
        out["notes"] = v["notes"]
        out["suggest_dns"] = v["suggest"]["name"] if v.get("suggest") else None
    elif kind == "sites":
        for x in r.get("sites") or []:
            out["rows"].append((x["name"], _ms(x.get("total_ms")) if x["state"] in ("ok", "slow") else "—",
                                _L(*SITE_TEXT[x["state"]]), x["state"] == "ok"))
        out["notes"] = sites_verdict(r)["notes"]
        ok = sum(1 for x in r.get("sites") or [] if x["state"] in ("ok", "slow"))
        out["metrics"] = [(_L("Açılan", "Reachable"), f"{ok} / {len(r.get('sites') or [])}")]
    elif kind == "route":
        for h in r.get("hops") or []:
            label = _L("yerel ağ", "local") if h["ip"] and P.is_private(h["ip"]) else \
                "CGNAT" if h["ip"] and P.is_cgnat(h["ip"]) else ""
            out["rows"].append((f"{h['hop']}.", _ms(h["ms"]) if h["ip"] else "*", label, h["ip"] is not None))
        out["metrics"] = [(_L("Durak", "Hops"), str(len(r.get("hops") or []))), ("MTU", str(r.get("mtu") or "—"))]
        out["notes"] = route_verdict(r)["notes"]
    elif kind == "ipv6":
        v = ipv6_verdict(r)
        out["metrics"] = [("IPv6", {"ok": _L("Çalışıyor", "Works"), "broken": _L("Bozuk", "Broken"),
                                    "none": _L("Yok", "None")}[v["state"]])]
        out["notes"] = v["notes"]
    return out


def _dur(sec):
    if sec < 90:
        return _L(f"{sec} sn", f"{sec} s")
    m = round(sec / 60)
    return _L(f"{m} dk", f"{m} min") if m < 90 else _L(f"{m / 60:.1f} sa", f"{m / 60:.1f} h")


def text(kind, r):
    """CLI çıktısı."""
    v = view(kind, r)
    lines = ["  ".join(f"{a}: {b}" for a, b in v["metrics"])] if v["metrics"] else []
    w = max((len(a) for a, *_ in v["rows"]), default=0)
    for name, val, note, ok in v["rows"]:
        mark = "✓" if ok else "✕"
        lines.append(f"  {mark} {name.ljust(w)}  {val}  {note}".rstrip())
    lines += v["notes"]
    return "\n".join(lines)
