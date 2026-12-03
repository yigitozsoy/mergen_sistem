"""Ağ verisini gösterilecek satırlara çevirir (arayüz kartları ve komut satırı aynı metni kullanır). Saf işlevler.

Kişisel satırlar (IP, MAC, ağ adı) `s: True`: ekranda gizli başlar, kopyada / --personal'sız CLI'da çıkarılır."""
from ..i18n import is_tr
from . import fmt
from .netinfo import class_gen
from .netprobe import is_cgnat, is_private
from .wifi import quality_text
from .wlan import gen_name


def _L(tr, en):
    return tr if is_tr() else en


def num(v, digits=1):
    s = f"{v:.{digits}f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v)
    return s.replace(".", ",") if is_tr() else s


def row(tr, en, v, s=False):
    r = {"k": "", "l": _L(tr, en), "v": v if v not in ("", []) else None}
    if s:
        r["s"] = s
    return r


def yes(v):
    return None if v is None else _L("Var", "Yes") if v else _L("Yok", "No")


def mbps(bps):
    if not bps:
        return None
    return f"{num(bps / 1e9)} Gb/s" if bps >= 1e9 else f"{num(bps / 1e6)} Mb/s"


def duration(sec):
    if sec is None:
        return None
    d, h, m = sec // 86400, sec % 86400 // 3600, sec % 3600 // 60
    if d:
        return _L(f"{d} gün {h} sa", f"{d} d {h} h")
    if h:
        return _L(f"{h} sa {m} dk", f"{h} h {m} min")
    return _L(f"{m} dk {sec % 60} sn", f"{m} min {sec % 60} s") if m else _L(f"{sec} sn", f"{sec} s")


def signal(dbm, pct=None):
    if dbm is None:
        return f"%{pct}" if pct is not None else None
    q = {"excellent": _L("çok iyi", "excellent"), "good": _L("iyi", "good"), "fair": _L("orta", "fair"),
         "weak": _L("zayıf", "weak")}[quality_text(dbm)]
    return f"{dbm} dBm, {q}" + ("" if pct is None else f" (%{pct})" if is_tr() else f" ({pct}%)")


def adapter_rows(a):
    ms = "lease_from"
    return [
        row("Bağlantı adı", "Name", a["name"]), row("Ağ kartı", "Adapter", a["desc"]),
        row("IPv4 adresi", "IPv4 address", ", ".join(a["ipv4"]), True), row("Alt ağ maskesi", "Subnet mask", a["mask"]),
        row("IPv6 adresi", "IPv6 address", ", ".join(a["ipv6"]), True),
        row("Ağ geçidi (router)", "Gateway", a["gateway"]), row("Ağ geçidi IPv6", "Gateway IPv6", a["gateway6"], True),
        row("DNS sunucuları", "DNS servers", ", ".join(a["dns"])),
        row("IP nasıl alınıyor", "IP assignment", _L("Otomatik (DHCP)", "Automatic (DHCP)") if a["dhcp"] else
            _L("Elle girilmiş", "Manual")),
        row("DHCP sunucusu", "DHCP server", a["dhcp_server"] if a[ms] else None),
        row("IP yenilendi / bitiyor", "Lease renewed / ends", f"{a[ms]}  →  {a['lease_to']}" if a[ms] and a[ms] != a["lease_to"]
            else None),
        row("Bağlantı hızı", "Link speed", (f"↓ {mbps(a['rx_speed'])}  ↑ {mbps(a['speed'])}"
                                             if a["rx_speed"] != a["speed"] and a["rx_speed"] else mbps(a["speed"]))),
        row("Çift yönlü", "Full duplex", yes(a["duplex"]) if not a["wifi"] else None),
        row("MAC adresi", "MAC address", a["mac"], True), row("MTU", "MTU", a["mtu"]),
        row("Öncelik (metrik)", "Metric", a["metric"]), row("DNS soneki", "DNS suffix", a["suffix"]),
        row("Sürücü", "Driver", " ".join(x for x in (a["driver_by"], a["driver"], f"({a['driver_date']})"
                                                     if a["driver_date"] else None) if x)),
        row("Alınan / gönderilen", "Received / sent", f"{fmt.human_bytes(a['rx'], is_tr())} / {fmt.human_bytes(a['tx'], is_tr())}"
            if a["rx"] and a["tx"] else None),
        row("Hatalı paket", "Packet errors", (a["rx_err"] or 0) + (a["tx_err"] or 0) if a["rx"] else None),
    ]


def ap_rows(b):
    """Bir yayının teknik özellikleri."""
    return [
        row("Wi-Fi sürümü", "Wi-Fi version", gen_name(b["gen"], b.get("mhz"))),
        row("Bant / kanal", "Band / channel", f"{num(b['band'])} · {_L('kanal', 'channel')} {b['channel']} · {b['width']} MHz"),
        row("Anten (akış) sayısı", "Streams", f"{b['streams']}×{b['streams']}" if b["streams"] else None),
        row("En yüksek bağlantı hızı", "Top link speed", f"{b['max_rate']} Mb/s" if b["max_rate"] else None),
        row("Güvenlik", "Security", ", ".join(x for x in (b["security"] or _L("Şifresiz", "Open"), b["cipher"]) if x)),
        row("Kopartma saldırısına karşı koruma (802.11w)", "Management frame protection (802.11w)", {"required": _L("Zorunlu", "Required"),
            "optional": _L("İsteğe bağlı", "Optional"), "off": _L("Kapalı", "Off")}.get(b["pmf"])),
        row("WPS", "WPS", _L("Açık", "On") if b["wps"] else _L("Kapalı", "Off")),
        row("Çoklu cihaza aynı anda yayın (MU-MIMO)", "MU-MIMO", yes(b["mu"])),
        row("Noktalar arası geçiş desteği", "Roaming support", ", ".join(n for n, on in (("802.11k", b["k"]), ("802.11v", b["v"]),
                                                                                 ("802.11r", b["r"])) if on)),
        row("Kanal doluluğu", "Channel busy", None if b["util"] is None else f"%{b['util']}" if is_tr() else f"{b['util']}%"),
        row("Yayına bağlı cihaz", "Connected clients", b["stations"]), row("Ülke ayarı", "Country", b["country"]),
        row("Yayın yapan cihaz", "Access point", " ".join(x for x in (b["maker"], b["model"]) if x)),
    ]


def wifi_rows(cur, adapter_gen=None):
    if not cur:
        return []
    ap = cur.get("ap")
    rows = [row("Ağ adı", "Network", cur.get("ssid"), True), row("Yayın adresi (BSSID)", "BSSID", cur.get("bssid"), True),
            row("Sinyal", "Signal", signal(cur.get("rssi_dbm"), cur.get("signal_pct"))),
            row("Şu anki hız", "Current link", f"↓ {cur['rx_mbps']} · ↑ {cur['tx_mbps']} Mb/s" if cur.get("rx_mbps") else None),
            row("Bilgisayarın Wi-Fi sürümü", "PC Wi-Fi version", gen_name(adapter_gen))]
    if ap:
        return rows + ap_rows(ap)
    return rows + [row("Wi-Fi sürümü", "Wi-Fi version", cur.get("phy")), row("Bant", "Band", cur.get("band")),
                   row("Kanal", "Channel", cur.get("channel")), row("Güvenlik", "Security", cur.get("auth"))]


PORT = {21: "FTP", 22: "SSH", 23: "Telnet", 53: "DNS", 80: "HTTP", 443: "HTTPS", 7547: "TR-069", 8080: "HTTP 8080"}


def router_title(r):
    return " ".join(x for x in (r["maker"], r["model"]) if x) or r["ip"]


def router_rows(r):
    src = {"air": _L("kendi yayınından", "from its broadcast"), "model": _L("model adından", "from the model name")}
    _g, cls = class_gen(r["class"] or "")
    wan = r["wan_ip"]
    wan_note = "" if not wan else _L(" (ev içi adres: önünde başka bir modem var)", " (private: another modem in front)") \
        if is_private(wan) else _L(" (operatörün paylaşımlı adresi)", " (shared by the provider)") if is_cgnat(wan) else ""
    return [
        row("IP adresi", "IP address", r["ip"]), row("MAC adresi", "MAC address", r["mac"], True),
        row("Üretici", "Maker", r["maker"]), row("Model", "Model", r["model"]),
        row("Tanım", "Description", r["desc"] if r["desc"] != r["model"] else None),
        row("Wi-Fi sürümü", "Wi-Fi version", f"{gen_name(r['gen'])} ({src[r['gen_src']]})" if r["gen"] else None),
        row("Hız sınıfı", "Speed class", f"{cls} ({_L('toplam', 'total')} {cls.lstrip('NAXCBE')} Mb/s)" if cls else None),
        row("İnternet hattı türü", "Line type", {"dsl": "VDSL / ADSL", "fiber": _L("Fiber", "Fibre"), "cable": _L("Kablo", "Cable"),
                                                "mobile": "LTE / 5G"}.get(r["line"])),
        row("Kablo girişi", "Ethernet port", f"{mbps(r['lan_mbps'] * 1e6)} ({_L('model tablosundan', 'from model table')})"
            if r["lan_mbps"] else None),
        row("Cevap süresi", "Response time", f"{num(r['ping']['avg'])} ms" if r["ping"]["avg"] is not None else None),
        row("İnternet tarafı durumu", "WAN status", {"Connected": _L("Bağlı", "Connected")}.get(r["wan_status"], r["wan_status"])),
        row("İnternet tarafı adresi", "WAN address", wan + wan_note if wan else None, True),
        row("Bu bağlantı ne zamandır açık", "WAN uptime", duration(r["wan_uptime"])),
        row("Bağlantı türü", "WAN type", {"IP_Routed": _L("Yönlendirici (NAT)", "Routed")}.get(r["wan_type"], r["wan_type"])),
        row("Adres dönüştürme (NAT)", "NAT", yes(r["nat"])),
        row("Otomatik port açma (UPnP)", "UPnP", _L("Açık", "On") if r["upnp"] else None),
        row("Açık servisler", "Open services", ", ".join(f"{PORT[p]} ({p})" for p in r["ports"])),
        row("Yönetim sayfası", "Admin page", r["web"]),
        row("Yayınladığı Wi-Fi", "Its Wi-Fi networks", "\n".join(
            f"{b['ssid'] or _L('(gizli ağ)', '(hidden)')} · {num(b['band'])} · {_L('kanal', 'ch')} {b['channel']} · {b['width']} MHz · "
            f"Wi-Fi {b['gen'] or '—'} · {b['rssi']} dBm" for b in r["bss"]), True),
    ]


def path_rows(d):
    out = []
    gw = d.get("gateway")
    for h in d.get("hops", []):
        ip = h["ip"]
        if not ip:
            what = _L("cevap vermiyor (normal olabilir)", "no answer (can be normal)")
        else:
            what = _L("router", "router") if ip == gw else _L("modem / ev içi", "modem / home") if is_private(ip) else \
                _L("operatör (paylaşımlı adres)", "provider (shared)") if is_cgnat(ip) else _L("operatör / internet", "provider / internet")
        r = row(f"{h['hop']}. durak", f"Hop {h['hop']}", what + (f" · {num(h['ms'])} ms" + (f" · {ip}" if is_private(ip) else "") if ip else ""))
        out.append(r)
    return out
