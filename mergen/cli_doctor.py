"""IT aracı komutları (cli.py'nin devamı): check-up, güvenlik, şüpheli süreçler, kaynak tüketenler, yükseltme
danışmanı, winget paketleri / kurulum / güncelleme, Defender taraması, temizlik, sağlık özeti.

Sistemi değiştirenler (install, updates apply, defender-scan, cleanup run) --yes olmadan yalnızca ne yapacağını yazar."""
from .i18n import t


def _cli():
    from . import cli
    return cli


def _L(tr, en):
    return _cli()._L(tr, en)


def _wmi():
    from .collect import wmi
    return wmi.com_thread()


SEV = {"crit": ("KRİTİK", "CRIT"), "warn": ("UYARI", "WARN"), "info": ("BİLGİ", "INFO"), "ok": ("TAMAM", "OK")}


def _pct(v):
    s = f"{v:.0f}" if v >= 10 or v == 0 else f"{v:.1f}"
    return _L(f"%{s.replace('.', ',')}", f"{s}%")


# ------------------------------------------------------------------------------------------------ check-up
def checkup(args, as_json):
    c = _cli()
    o, _rest = c._opts(args, flags=("quick", "all"))
    from .collect import doctor
    with _wmi():
        d = doctor.checkup(full=not o.get("quick"))
    d.pop("sample", None)
    if not o.get("all"):
        d["findings"] = [f for f in d["findings"] if f["sev"] != "ok"]
    if as_json:
        return d
    lines = [_L(f"Puan {d['score']}/100", f"Score {d['score']}/100")]
    for f in d["findings"]:
        tag = _L(*SEV[f["sev"]])
        line = f"[{tag}] {f['title']}"
        if f["detail"]:
            line += f"\n        {f['detail']}"
        if f.get("cli"):
            line += f"\n        → mergen --cli {f['cli']}"
        lines.append(line)
    if len(lines) == 1:
        lines.append(_L("Sorun bulunmadı.", "No problems found."))
    return "\n".join(lines)


# ------------------------------------------------------------------------------------------------ güvenlik
def security(args, as_json):
    from .collect import security as sec
    with _wmi():
        d = sec.defender()
    if as_json:
        return d
    lines = []
    df = d.get("defender")
    if df:
        lines.append(_L("Defender: ", "Defender: ") + (_L("gerçek zamanlı koruma açık", "real-time protection on")
                                                       if df["realtime"] else _L("gerçek zamanlı koruma KAPALI",
                                                                                 "real-time protection OFF")))
        lines.append(_L(f"  tanımlar {df.get('sig_version')} ({df.get('sig_age')} gün), son hızlı tarama "
                        f"{df.get('quick_age')} gün önce",
                        f"  definitions {df.get('sig_version')} ({df.get('sig_age')} days), last quick scan "
                        f"{df.get('quick_age')} days ago"))
    for p in d.get("products", []):
        lines.append(f"AV: {p['name']} — " + (_L("açık", "on") if p["enabled"] else _L("kapalı", "off")))
    if d.get("firewall"):
        lines.append(_L("Güvenlik duvarı: ", "Firewall: ") + ", ".join(
            f"{k} {_L('açık', 'on') if v else _L('KAPALI', 'OFF')}" for k, v in d["firewall"].items()))
    if d.get("uac") is not None:
        lines.append("UAC: " + (_L("açık", "on") if d["uac"] else _L("KAPALI", "OFF")))
    if d.get("threats"):
        lines.append(_L("Defender tehdit geçmişi:", "Defender threat history:"))
        lines += [f"  {x['time'][:10]}  {x['name']}  {x['path']}" for x in d["threats"][:20]]
    else:
        lines.append(_L("Defender tehdit geçmişi boş (ya da okunamadı).", "No Defender threat history (or unreadable)."))
    return "\n".join(lines)


def suspicious(args, as_json):
    c = _cli()
    o, _rest = c._opts(args, flags=("all",))
    from .collect import security as sec
    with _wmi():
        rows = sec.scan(min_score=1 if o.get("all") else 2)
    if as_json:
        return rows
    if not rows:
        return _L("Şüpheli süreç bulunmadı.", "No suspicious processes found.")
    out = []
    for r in rows:
        lvl = {"high": _L("ŞÜPHELİ", "SUSPICIOUS"), "medium": _L("DİKKAT", "ATTENTION"), "low": _L("küçük", "minor")}
        out.append(f"[{lvl.get(r['level'], '?')} {r['score']}] {r['name']} (PID {r['pid']})  {r['exe']}")
        out += [f"    - {x}" for x in r["reasons"]]
        if r["remote"]:
            out.append("    " + _L("bağlantılar: ", "connections: ") + ", ".join(r["remote"]))
    return "\n".join(out)


def hogs(args, as_json):
    c = _cli()
    o, _rest = c._opts(args, flags=("all", "background"), values=("secs", "top"))
    from .collect import doctor
    from .collect import security as sec
    secs = max(1.0, min(30.0, float(o.get("secs") or 3)))
    top = int(o.get("top") or 15)
    s = sec.hogs(secs)
    procs = [p for p in s["procs"] if p["name"].casefold() not in doctor.IGNORE_HOGS]
    rows = [dict(p, n=1, pids=[p["pid"]]) for p in procs] if o.get("all") else sec.group_by_name(procs)
    if o.get("background"):
        rows = [r for r in rows if not r["window"]]
    rows.sort(key=lambda r: -(r["cpu"] + r["gpu"] + r["io"] / 5e6))
    rows = rows[:top]
    if as_json:
        return {"seconds": s["t"], "rows": rows}
    return _L(f"{s['t']:.0f} sn ölçüm\n", f"{s['t']:.0f} s sample\n") + c._table(rows, [
        (_L("Ad", "Name"), lambda r: r["name"] + (f" ×{r['n']}" if r["n"] > 1 else ""), "<"),
        (_L("Tür", "Kind"), lambda r: _L("uygulama", "app") if r["window"] else _L("arka plan", "background"), "<"),
        ("CPU", lambda r: _pct(r["cpu"]), ">"),
        ("GPU", lambda r: _pct(r["gpu"]) if r["gpu"] >= 0.5 else "", ">"),
        (_L("Bellek", "Memory"), lambda r: c._bytes(r["mem"]), ">"),
        ("Disk", lambda r: c._bytes(r["io"]) + "/s" if r["io"] >= 1024 else "", ">"),
        ("PID", lambda r: ",".join(map(str, r["pids"][:3])), "<"),
    ])


def defender_scan(args, as_json):
    c = _cli()
    o, rest = c._opts(args, flags=("yes",))
    from .collect import security as sec
    kind = (rest[0] if rest else "quick").lower()
    path = " ".join(rest[1:]) if len(rest) > 1 else None
    if kind not in ("quick", "full", "file"):
        raise c._Fail("defender-scan quick|full|file <yol> --yes", 2)
    cmd = sec.defender_cmd(kind, path)
    if not cmd:
        raise c._Fail(_L("Defender (MpCmdRun) bulunamadı ya da dosya yok.", "Defender (MpCmdRun) or the file not found."))
    import subprocess
    c._confirm(o.get("yes"), subprocess.list2cmdline(cmd))
    if kind == "full":
        sec.defender_scan(kind, path, console=True)
        return _L("Tam tarama ayrı bir konsolda başlatıldı.", "Full scan started in a separate console.")
    code, out = sec.defender_scan(kind, path, console=False)
    if as_json:
        return {"exit": code, "output": out}
    return out.strip() + "\n" + _L(f"(çıkış kodu {code}; 2 = tehdit bulundu)", f"(exit code {code}; 2 = threat found)")


# ------------------------------------------------------------------------------------------------ yükseltme
def upgrade_advice(args, as_json):
    from .collect import upgrade
    with _wmi():
        a = upgrade.advise()
    if as_json:
        return a
    out = []
    for s in a["sections"]:
        out.append(f"## {s['title']}")
        out += [f"  {x}" for x in s["current"]]
        for r in s["recs"]:
            out.append(f"  → {r['title']}" + (f"\n    {_L('Ne alınmalı', 'What to buy')}: {r['spec']}" if r["spec"]
                                              else ""))
            out.append(f"    {r['detail']}")
    return "\n".join(out)


# ------------------------------------------------------------------------------------------------ winget
def bundles(args, as_json):
    c = _cli()
    o, _rest = c._opts(args, flags=("installed",))
    from .collect import bundles as b
    data = b.bundles()
    inst = b.installed() if o.get("installed") else None
    if inst is not None:
        for g in data:
            for a in g["apps"]:
                a["installed"] = a["id"].lower() in inst
    if as_json:
        return data
    out = []
    for g in data:
        out.append(f"{g['key']}  — {g['name']}")
        for a in g["apps"]:
            mark = (" ✓" if a.get("installed") else "") if inst is not None else ""
            out.append(f"    {a['id']:<42} {a['name']} — {a['desc']}{mark}")
    out.append(_L("\nKurmak için: install <paket anahtarı | winget kimliği …> --yes",
                  "\nTo install: install <bundle key | winget id …> --yes"))
    return "\n".join(out)


def install(args, as_json):
    c = _cli()
    o, rest = c._opts(args, flags=("yes", "console", "include-installed"))
    from .collect import bundles as b
    if not rest:
        raise c._Fail("install <paket | winget kimliği …> [--console] --yes", 2)
    ids = []
    for name in rest:
        found = b.find(name)
        if not found:
            if b.ID_RE.fullmatch(name) and "." in name:
                found = [name]                  # listede olmayan geçerli bir winget kimliği
            else:
                raise c._Fail(_L(f"bilinmeyen paket / kimlik: {name} (bundles ile listele)",
                                 f"unknown bundle / id: {name} (see bundles)"), 2)
        ids += found
    ids = list(dict.fromkeys(ids))
    skipped = []
    if not o.get("include-installed"):
        inst = b.installed()
        if inst is None:
            raise c._Fail(_L("winget bulunamadı (Microsoft Store › Uygulama Yükleyicisi).",
                             "winget not found (Microsoft Store › App Installer)."))
        skipped = [i for i in ids if i.lower() in inst]
        ids = [i for i in ids if i.lower() not in inst]
    if not ids:
        return _L("Hepsi zaten kurulu: ", "All already installed: ") + ", ".join(skipped)
    c._confirm(o.get("yes"), "winget install " + ", ".join(ids) +
               (_L(f" (kurulu, atlanacak: {', '.join(skipped)})", f" (installed, skipped: {', '.join(skipped)})")
                if skipped else ""))
    if o.get("console"):
        b.run_install(ids)
        return _L("Kurulum ayrı bir konsolda başladı: ", "Install started in a separate console: ") + ", ".join(ids)
    from .winutil import actions
    log = []
    res = actions.run_winget("install", ids, log.append)
    if as_json:
        return {"results": [{"id": i, "exit": code} for i, code in res], "skipped": skipped, "log": log[-60:]}
    out = [f"{i}: " + (_L("kuruldu", "installed") if code == 0 else _L(f"hata {code}", f"error {code}"))
           for i, code in res]
    if skipped:
        out.append(_L("zaten kurulu: ", "already installed: ") + ", ".join(skipped))
    return "\n".join(out)


def updates(args, as_json):
    c = _cli()
    o, rest = c._opts(args, flags=("yes", "all"))
    from .collect import updates as up
    rows, err = up.list_upgrades()
    if err == "missing":
        raise c._Fail(_L("winget bulunamadı.", "winget not found."))
    if not rest or rest[0] != "apply":
        if as_json:
            return rows
        if not rows:
            return _L("Tüm programlar güncel.", "All programs are up to date.")
        return c._table(rows, [(_L("Ad", "Name"), "name", "<"), ("Id", "id", "<"),
                               (_L("Sürüm", "Version"), "version", "<"), (_L("Yeni", "New"), "available", "<")])
    want = rest[1:]
    known = {r["id"].lower(): r["id"] for r in rows}
    if o.get("all"):
        ids = [r["id"] for r in rows]
    else:
        bad = [w for w in want if w.lower() not in known]
        if bad or not want:
            raise c._Fail(_L("güncellemesi olmayan / bilinmeyen kimlik: ", "no update for / unknown id: ") +
                          ", ".join(bad or ["?"]), 2)
        ids = [known[w.lower()] for w in want]
    if not ids:
        return _L("Güncellenecek program yok.", "Nothing to update.")
    c._confirm(o.get("yes"), "winget upgrade " + ", ".join(ids))
    from .winutil import actions
    res = actions.run_winget("upgrade", ids)
    if as_json:
        return [{"id": i, "exit": code} for i, code in res]
    return "\n".join(f"{i}: " + (_L("güncellendi", "updated") if code == 0 else _L(f"hata {code}", f"error {code}"))
                     for i, code in res)


# ------------------------------------------------------------------------------------------------ temizlik / sağlık
def cleanup(args, as_json):
    c = _cli()
    o, rest = c._opts(args, flags=("yes",))
    from .collect import cleanup as cl
    rows = cl.scan()
    if not rest or rest[0] != "run":
        if as_json:
            return [{k: v for k, v in r.items() if k != "file_list"} for r in rows]
        return c._table(sorted(rows, key=lambda r: -r["size"]), [
            (_L("Anahtar", "Key"), "key", "<"), (_L("Kategori", "Category"), lambda r: t("cl_" + r["key"]), "<"),
            (_L("Boyut", "Size"), lambda r: c._bytes(r["size"]), ">"), (_L("Dosya", "Files"), "files", ">"),
            (_L("Not", "Note"), lambda r: (_L("yönetici — uygulamadan", "admin — use the app") if r["admin"] else "") +
             (_L("kullanımda", "in use") if r["busy"] else ""), "<")]) + _L(
            "\n\nTemizlemek için: cleanup run <anahtar …> --yes (anahtar vermezsen yönetici istemeyen hepsi)",
            "\n\nTo clean: cleanup run <key …> --yes (no key = every non-admin category)")
    keys = [k.lower() for k in rest[1:]]
    pick = [r for r in rows if not r["admin"] and not r["busy"] and r["size"] and (not keys or r["key"] in keys)]
    bad = [k for k in keys if k not in {r["key"] for r in rows}]
    if bad:
        raise c._Fail(_L("bilinmeyen kategori: ", "unknown category: ") + ", ".join(bad), 2)
    adm = [r["key"] for r in rows if r["admin"] and r["key"] in keys]
    if not pick:
        return _L("Temizlenecek bir şey yok", "Nothing to clean") + (
            _L(f" (yönetici kategorileri yalnızca uygulamadan: {', '.join(adm)})",
               f" (admin categories only from the app: {', '.join(adm)})") if adm else "")
    total = sum(r["size"] for r in pick)
    c._confirm(o.get("yes"), _L("sil: ", "delete: ") + ", ".join(f"{t('cl_' + r['key'])} ({c._bytes(r['size'])})"
                                                                for r in pick) + f" = {c._bytes(total)}")
    freed = 0
    for r in pick:
        if r["key"] == "recycle":
            if cl.empty_recycle_bin():
                freed += r["size"]
            continue
        f, _n = cl.delete_files(r["file_list"], r.get("age") or 0)
        freed += f
    return _L(f"{c._bytes(freed)} boşaltıldı (kilitli dosyalar atlandı).", f"Freed {c._bytes(freed)} (locked files skipped).")


def health(args, as_json):
    c = _cli()
    o, _rest = c._opts(args, values=("days",))
    from .collect import health as h
    days = int(o.get("days") or 30)
    rows = h.events(days=days)
    s = h.summary(rows, days)
    trends = [x for x in h.trends() if x["alert"]]
    serious = [r for r in rows if r["kind"] in h.SERIOUS][:15]
    if as_json:
        return {"days": days, "summary": s, "serious": serious, "alerts": trends}
    out = [_L(f"Son {days} gün: ", f"Last {days} days: ") +
           (", ".join(f"{t('hk_' + k)} {n}" for k, n in sorted(s.items(), key=lambda kv: -kv[1])) or "—")]
    for r in serious:
        out.append(f"  {r['time'][:16].replace('T', ' ')}  {t('hk_' + r['kind'])}  {r.get('title') or ''}")
    for x in trends:
        out.append(_L("Uyarı: ", "Alert: ") + f"{x['name']} {x['last']}")
    return "\n".join(out)


# ------------------------------------------------------------------------------------------------ güvenlik karnesi
def harden(args, as_json):
    """harden | harden fix <id> --yes | harden undo <id> --yes"""
    c = _cli()
    o, rest = c._opts(args, flags=("yes",))
    from .collect import harden as hd
    with _wmi():
        res = hd.run_all()
    if rest and rest[0] in ("fix", "undo"):
        if len(rest) < 2:
            raise c._Fail("harden fix|undo <id> --yes", 2)
        fid = rest[1]
        it = next((i for i in res["items"] if i["id"] == fid), None)
        if fid not in hd.FIXES or it is None:
            raise c._Fail(_L("mergen bunu düzeltemez (karnede 'Aç' diye görünenler Windows Güvenliği'nden açılır): ",
                             "mergen cannot fix this (items marked 'Open' are changed in Windows Security): ") + fid, 2)
        if rest[0] == "fix":
            if it["sev"] == "ok":
                return _L("Zaten açık: ", "Already on: ") + it["title"]
            steps = hd.plan_fix(fid, res["data"])
            c._confirm(o.get("yes"), it["title"] + "\n" + hd.describe(steps))
            r = hd.apply_fix(fid, res["data"])
        else:
            if not hd.can_undo(fid):
                raise c._Fail(_L("Bu ayar için kayıtlı geri alma yok.", "Nothing saved to undo for this setting."))
            c._confirm(o.get("yes"), _L("geri al: ", "undo: ") + it["title"] + "\n" + hd.describe(hd.plan_undo(fid)))
            r = hd.undo_fix(fid)
        if as_json:
            return r
        if not r["ok"]:
            errs = [x.get("error") for x in r["results"] if not x.get("ok")]
            raise c._Fail(_L("Uygulanamadı: ", "Failed: ") + "; ".join(str(e) for e in errs if e))
        return _L("Tamam.", "Done.") + (" " + _L("Yeniden başlatınca etkinleşir.", "Takes effect after a restart.")
                                        if r.get("reboot") else "")
    if as_json:
        return {k: v for k, v in res.items() if k != "data"}
    mark = {"ok": "✓", "info": "·", "warn": "!", "crit": "✕"}
    out = [_L(f"Güvenlik karnesi: {res['score']}/100 ({hd.grade(res['score'])})",
              f"Security scorecard: {res['score']}/100 ({hd.grade(res['score'])})")]
    for g in hd.GROUPS:
        items = [i for i in res["items"] if i["group"] == g]
        if not items:
            continue
        out.append(f"## {hd.group_title(g)}")
        for i in items:
            a = i.get("action") or {}
            how = (f"  → mergen harden fix {i['id']} --yes" if a.get("kind") == "fix" else
                   f"  → {a['uri']}" if a.get("kind") == "uri" else "")
            out.append(f"  {mark[i['sev']]} {i['title']}: {i['state']}{how}")
    return "\n".join(out)


HANDLERS = {"checkup": checkup, "security": security, "harden": harden, "suspicious": suspicious, "hogs": hogs,
            "defender-scan": defender_scan, "upgrade-advice": upgrade_advice, "bundles": bundles, "install": install,
            "updates": updates, "cleanup": cleanup, "health": health}

COMMANDS = {
    "checkup": ("checkup [--quick] [--all]", "bilgisayar check-up'ı: bulgular + öneriler (puanlı)",
                "PC check-up: findings + recommendations (scored)"),
    "security": ("security", "Defender / antivirüs / güvenlik duvarı / UAC durumu, tehdit geçmişi",
                 "Defender / antivirus / firewall / UAC status, threat history"),
    "harden": ("harden | harden fix|undo <id> --yes", "güvenlik karnesi: Windows koruma ayarları (düzelt / geri al)",
               "security scorecard: Windows protection settings (fix / undo)"),
    "suspicious": ("suspicious [--all]", "şüpheli süreçler ve gizli madenci belirtileri",
                   "suspicious processes and hidden-miner signs"),
    "hogs": ("hogs [--secs N] [--top N] [--all] [--background]", "en çok işlemci / ekran kartı / bellek / disk kullananlar",
             "top CPU / GPU / memory / disk users"),
    "defender-scan": ("defender-scan quick|full|file <yol> --yes", "Microsoft Defender taraması",
                      "Microsoft Defender scan"),
    "upgrade-advice": ("upgrade-advice", "hangi disk / bellek alınabilir (yuva, PCIe nesli, tür, hız)",
                       "which disk / memory to buy (slots, PCIe gen, type, speed)"),
    "bundles": ("bundles [--installed]", "hızlı kurulum paketleri (winget)", "quick-install bundles (winget)"),
    "install": ("install <paket | winget kimliği …> [--console] --yes", "programları winget ile kurar",
                "installs programs with winget"),
    "updates": ("updates | updates apply <kimlik …> | --all --yes", "winget program güncellemeleri",
                "winget program updates"),
    "cleanup": ("cleanup | cleanup run [anahtar …] --yes", "temizlenebilir dosyalar / temizlik",
                "cleanable files / clean-up"),
    "health": ("health [--days N]", "mavi ekran / kapanma / donanım hatası özeti",
               "blue screen / shutdown / hardware error summary"),
}

