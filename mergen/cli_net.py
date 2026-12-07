"""Ağ komutları (cli.py'nin devamı): net [status | info | wifi | nearby | routers | devices | history | speed | public-ip].

IP / MAC / ağ adı --personal verilmeden yazılmaz. speed, public-ip ve devices --scan ağa istek yolladığı için --yes ister."""
from .i18n import t


def _cli():
    from . import cli
    return cli


def _L(tr, en):
    return _cli()._L(tr, en)


def _text(rows, personal):
    out = []
    for r in rows:
        if r["v"] is None or r["v"] == "" or (r.get("s") and not personal):
            continue
        out.append(f"  {r['l']}: " + str(r["v"]).replace("\n", "\n      "))
    return out


def net(args, as_json):
    c = _cli()
    o, rest = c._opts(args, flags=("yes", "scan", "personal", "blacklist"), values=("days",))
    sub = (rest[0] if rest else "status").lower()
    fn = SUB.get(sub)
    if sub == "test":
        o["kinds"] = rest[1:]
    elif fn is None or len(rest) > 1:
        raise c._Fail("net " + " | ".join(SUB), 2)
    from .collect import wmi
    with wmi.com_thread():
        return fn(o, as_json)


def status(o, as_json):
    from .collect import netdiag
    r = netdiag.diagnose()
    if as_json:
        d = r.pop("data")
        bp = netdiag.best_ping(d)
        r["measured"] = {"gateway_ping": d["gw_ping"], "modem_ping": d["modem_ping"], "internet_ping": bp, "mtu": d["mtu"],
                         "ipv6": d["ipv6"] is not None, "dns_ms": [x["ms"] for x in d["dns"]]}
        if not o.get("personal"):
            for x in r["chain"]:
                if x["key"] in ("ip", "isp"):
                    x["text"] = ""
            r["findings"] = [x for x in r["findings"] if x["id"] != "hosts"]
        return r
    mark = {"ok": "✓", "warn": "!", "bad": "✕", "skip": "·"}
    out = [r["title"]] + [x for x in (r["detail"], r["fix"]) if x] + [""]
    for x in r["chain"]:
        text = "" if x["key"] in ("ip", "isp") and not o.get("personal") and x["state"] != "bad" else x["text"]
        out.append(f" {mark[x['state']]} {t('net_chain_' + x['key'])}" + (f"  ({text})" if text else ""))
    for f in r["findings"]:
        if f["title"] not in r["title"]:
            out += ["", f"- {f['title']}"] + [f"    {x}" for x in (f["why"], f["fix"]) if x]
    return "\n".join(out)


def info(o, as_json):
    from .collect import netinfo, netview
    ads = netinfo.adapters()
    if as_json:
        return [a if o.get("personal") else {k: v for k, v in a.items() if k not in ("ipv4", "ipv6", "mac", "gateway6", "pnp")}
                for a in ads]
    out = []
    for a in ads:
        out.append(f"{a['name']}" + (f"  [{_L('kullanılan', 'in use')}]" if a["primary"] else
                                     "" if a["connected"] else f"  [{_L('bağlı değil', 'not connected')}]"))
        out += _text(netview.adapter_rows(a)[1:], o.get("personal"))
    return "\n".join(out)


def wifi(o, as_json):
    from .collect import netinfo, netview, wlan
    cur, _rows = netinfo.wifi_now()
    if as_json:
        if cur and not o.get("personal"):
            cur = {k: v for k, v in cur.items() if k not in ("ssid", "bssid", "profile")}
            cur["ap"] = cur["ap"] and {k: v for k, v in cur["ap"].items() if k not in ("ssid", "bssid", "id")}
        return {"connection": cur, "adapter_generation": wlan.adapter_gen()}
    if not cur:
        return _L("Wi-Fi'ye bağlı değil.", "Not connected to Wi-Fi.")
    return "\n".join(x.strip() for x in _text(netview.wifi_rows(cur, wlan.adapter_gen()), o.get("personal")))


def nearby(o, as_json):
    from .collect import wlan
    rows = wlan.nearby(rescan=True)
    if not o.get("personal"):
        rows = [{k: v for k, v in r.items() if k not in ("bssid", "id")} for r in rows]
    if as_json:
        return rows
    return _cli()._table(rows, [
        (_L("Ağ", "Network"), lambda r: r["ssid"] or "—", "<"), ("Wi-Fi", "gen", ">"), ("dBm", "rssi", ">"),
        (_L("Bant", "Band"), "band", "<"), (_L("Kanal", "Ch"), "channel", ">"), ("MHz", "width", ">"), ("Mb/s", "max_rate", ">"),
        (_L("Güvenlik", "Security"), "security", "<"), (_L("Cihaz", "Device"), lambda r: " ".join(
            x for x in (r["maker"], r["model"]) if x), "<")])


def routers(o, as_json):
    from .collect import netinfo, netview, wlan
    rs = netinfo.routers(bss=wlan.nearby(rescan=True))
    if as_json:
        return rs if o.get("personal") else [{k: v for k, v in r.items() if k not in ("mac", "wan_ip", "bss")} for r in rs]
    out = []
    for r in rs:
        out.append(("Router: " if r["gateway"] else "Modem: ") + netview.router_title(r))
        out += _text(netview.router_rows(r), o.get("personal"))
    return "\n".join(out) or _L("Bağlantı yok.", "No connection.")


def devices(o, as_json):
    from .collect import netinfo
    if o.get("scan"):
        _cli()._confirm(o.get("yes"), _L("kendi ağındaki en çok 254 adresi tara", "scan up to 254 addresses on your own network"))
    rows = netinfo.devices(scan=bool(o.get("scan")))
    if not o.get("personal"):
        rows = [{k: v for k, v in r.items() if k != "mac"} for r in rows]
    if as_json:
        return rows
    return _cli()._table(rows, [("IP", "ip", "<"), (_L("Ad", "Name"), "name", "<"), (_L("Tür", "Kind"),
                         lambda r: t("net_kind_" + r["kind"]), "<"), ("ms", "ms", ">"), (_L("Ayrıntı", "Detail"), "detail", "<")])


def history(o, as_json):
    from . import netwatch
    from .collect import netinfo, netview
    try:
        days = max(1, min(365, int(o.get("days") or 30)))
    except ValueError:
        raise _cli()._Fail("--days N", 2)
    rows = netinfo.history(days)
    outs = netwatch.outages()
    if not o.get("personal"):
        rows = [dict(r, net="") for r in rows]
    if as_json:
        return {"events": rows, "outages": outs}
    out = [f"{x['start']}  {t('nh_out')}  {t('nc_at_' + (x.get('where') or 'isp'))}" for x in outs[-30:]]
    for r in rows[:80]:
        cause = t("nc_" + r["cause"]) if r["cause"] and r["cause"] != "other" else r["reason"]
        out.append(f"{r['time'].replace('T', ' ')}  {t('nh_' + r['kind'])}  " + "  ".join(
            x for x in (r["net"], netview.duration(r["gap"]), cause) if x))
    return "\n".join(out) or _L("Kayıt yok.", "No records.")


def speed(o, as_json):
    from .collect import netdiag
    _cli()._confirm(o.get("yes"), _L("speed.cloudflare.com ile ~20 sn hız ölçümü (birkaç yüz MB harcayabilir)",
                                    "~20 s speed test with speed.cloudflare.com (may use a few hundred MB)"))
    r = netdiag.speed_test()
    if as_json:
        return r
    return "\n".join([_L(f"İndirme {r['down']} Mb/s, yükleme {r['up']} Mb/s", f"Down {r['down']} Mb/s, up {r['up']} Mb/s")
                      + f", ping {r['idle_ms']} / {r['down_ms']} / {r['up_ms']} ms"] + netdiag.speed_notes(r))


def public_ip(o, as_json):
    from .collect import netdiag
    _cli()._confirm(o.get("yes"), _L("cloudflare.com'a tek istek (dış IP)", "one request to cloudflare.com (public IP)"))
    r = netdiag.public_ip()
    if not r:
        raise _cli()._Fail(t("net_pub_fail"))
    return r if as_json else f"{r['ip']} ({r['country']})"


def test(o, as_json):
    """net test [speed | stability | dns | sites | route | ipv6 | all] --yes"""
    from .collect import nettests
    c = _cli()
    kinds = [k.lower() for k in o.get("kinds") or []] or ["all"]
    if "all" in kinds:
        kinds = list(nettests.KINDS)
    bad = [k for k in kinds if k not in nettests.KINDS]
    if bad:
        raise c._Fail("net test " + " | ".join(nettests.KINDS + ("all",)), 2)
    what = ", ".join(t("nt_" + k) for k in kinds)
    c._confirm(o.get("yes"), what + _L(" (internete sınama paketleri" + ("; hız testi birkaç yüz MB harcar)" if "speed" in kinds
                                                                          else ")"),
                                       " (probe packets to the internet" + ("; the speed test uses a few hundred MB)"
                                                                            if "speed" in kinds else ")")))
    res = {k: nettests.run(k) for k in kinds}
    if as_json:
        return {k: {"result": r, "view": nettests.view(k, r)} for k, r in res.items()}
    return "\n\n".join(f"== {t('nt_' + k)}\n" + nettests.text(k, r) for k, r in res.items())


def security(o, as_json):
    """net security [--blacklist --yes] [--personal]"""
    from .collect import netsec
    c = _cli()
    if o.get("blacklist"):
        c._confirm(o.get("yes"), _L("Dış IP'yi öğrenip Spamhaus / SpamCop / DroneBL kara listelerine sor",
                                     "Look up the public IP on the Spamhaus / SpamCop / DroneBL blocklists"))
    d = netsec.gather()
    if o.get("blacklist"):
        d["blacklist"] = netsec.blacklist()
    topics = netsec.verdict(d)
    if as_json:
        if not o.get("personal") and d.get("blacklist"):
            d["blacklist"]["ip"] = netsec.mask_ip(d["blacklist"]["ip"])
        if not o.get("personal"):
            d["upnp"].pop("wan_ip", None) if isinstance(d.get("upnp"), dict) else None
        return {"topics": topics, "counts": netsec.counts(topics), "data": d}
    return netsec.text(topics, d, o.get("personal"))


SUB = {"status": status, "info": info, "wifi": wifi, "nearby": nearby, "routers": routers, "devices": devices,
       "history": history, "speed": speed, "public-ip": public_ip, "test": test, "security": security}
HANDLERS = {"net": net}
COMMANDS = {"net": ("net [status | info | wifi | nearby | routers | devices [--scan --yes] | history [--days N] | speed --yes | "
                    "public-ip --yes | test [speed|stability|dns|sites|route|ipv6|all] --yes | security [--blacklist --yes]] [--personal]",
                    "internet neden kopuk, IP / Wi-Fi bilgileri, modem ve router, kopma geçmişi, hız",
                    "why the internet is down, IP / Wi-Fi details, modem and router, drop history, speed")}
