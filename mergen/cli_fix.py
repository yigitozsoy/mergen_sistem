"""Sorun çözme komutları (cli.py'nin devamı): fix, backup, access, connections, changes, who-locks, errcode, hw-test.

Hepsi salt okunur; hw-test disk / işlemciye yük bindirdiği için --yes ister."""
from .i18n import t


def _cli():
    from . import cli
    return cli


def _L(tr, en):
    return _cli()._L(tr, en)


def _topics(rows, as_json):
    if as_json:
        return rows
    from .cli_doctor import SEV
    out = []
    for x in rows:
        out.append(f"{x['title']}")
        for f in x["findings"]:
            out.append(f"  [{_L(*SEV[f['sev']])}] {f['title']}")
            out += ["        " + s.replace("\n", "\n        ") for s in (f["why"], f["fix"]) if s]
    return "\n".join(out)


def fix(args, as_json):
    c = _cli()
    _o, rest = c._opts(args)
    from .collect import troubleshoot, wmi
    key = rest[0].lower() if rest else None
    if key and key not in troubleshoot.KEYS:
        raise c._Fail("fix [" + " | ".join(troubleshoot.KEYS) + "]", 2)
    with wmi.com_thread():
        return _topics(troubleshoot.topics(key), as_json)


def backup(args, as_json):
    _cli()._opts(args)
    from .collect import protect, wmi
    with wmi.com_thread():
        return _topics(protect.backup(), as_json)


def access(args, as_json):
    _cli()._opts(args)
    from .collect import protect, wmi
    with wmi.com_thread():
        return _topics(protect.access(), as_json)


def connections(args, as_json):
    c = _cli()
    o, rest = c._opts(args, flags=("internet", "listening"))
    from .collect import conns, wmi
    with wmi.com_thread():
        rows = conns.collect()
    if o.get("internet"):
        rows = [r for r in rows if r["kind"] == "out" and r["scope"] == "net"]
    if o.get("listening"):
        rows = [r for r in rows if r["kind"] == "listen"]
    if rest:
        q = " ".join(rest).casefold()
        rows = [r for r in rows if q in f"{r['name']} {r['host']} {r['port']}".casefold()]
    if as_json:
        return rows
    return c._table(rows, [(_L("Program", "Program"), "name", "<"), ("PID", "pid", ">"), (_L("Durum", "State"), lambda r: t("fx_" + r["kind"]), "<"),
                           (_L("Nereye", "Where"), lambda r: t("fx_scope_" + r["scope"]), "<"), (_L("Karşı taraf", "Remote"), lambda r: r["host"] or r["remote"], "<"),
                           ("Port", "port", ">"), ("", "proto", "<"), (_L("İmza", "Signature"), "sig", "<")])


def changes(args, as_json):
    c = _cli()
    o, _rest = c._opts(args, values=("days",))
    from .collect import changes as ch
    from .collect import wmi
    try:
        days = max(1, min(180, int(o.get("days") or 30)))
    except ValueError:
        raise c._Fail("--days N", 2)
    with wmi.com_thread():
        rows = ch.collect(days)
    if as_json:
        return rows
    return "\n".join(f"{r['time'][:16].replace('T', ' ')}  {t('fx_what_' + r['what'])}  {t('fx_area_' + r['area'])}  {r['name']}  {r['detail']}".rstrip()
                     for r in rows) or _L("Değişiklik yok.", "No changes.")


def who_locks(args, as_json):
    c = _cli()
    _o, rest = c._opts(args)
    if not rest:
        raise c._Fail(_L("who-locks <dosya | klasör>", "who-locks <file | folder>"), 2)
    from .collect import locks
    try:
        r = locks.find(" ".join(rest))
    except FileNotFoundError as e:
        raise c._Fail(_L("bulunamadı: ", "not found: ") + str(e))
    if as_json:
        return r
    return "\n".join(f"{x['name']} (PID {x['pid']})  {t('fx_how_' + x['how'])}  {x['exe']}" for x in r["rows"]) or t("fx_lock_none")


def errcode(args, as_json):
    c = _cli()
    if not args:
        raise c._Fail(_L("errcode <kod>", "errcode <code>"), 2)
    from .collect import errcodes
    rows = errcodes.explain(" ".join(args))
    if as_json:
        return rows
    return "\n".join(x for r in rows for x in (f"{r['code']}: {r['text']}", r["fix"] and "  " + r["fix"], r["raw"] and "  (" + r["raw"] + ")") if x) \
        or t("fx_code_none")


def hw_test(args, as_json):
    c = _cli()
    o, rest = c._opts(args, flags=("yes",))
    kind = rest[0].lower() if rest else ""
    if kind not in ("disk", "cpu") or len(rest) > 1:
        raise c._Fail("hw-test disk | cpu --yes", 2)
    c._confirm(o.get("yes"), _L("geçici klasöre 512 MB yaz, oku, sil", "write, read and delete 512 MB in the temp folder") if kind == "disk" else
               _L("işlemciyi 30 sn tam yükle", "load the CPU fully for 30 s"))
    from .collect import hwtest
    if kind == "disk":
        r = hwtest.disk_speed()
        r["verdict"] = hwtest.disk_verdict(r)
        return r if as_json else f"{r['drive']} {r['read']:.0f} / {r['write']:.0f} MB/s, 4K {r['iops4k']:.0f}/s. {r['verdict']}"
    from .pages.fix import cpu_temp
    r = hwtest.cpu_stress(30, temp=cpu_temp)
    r["verdict"] = hwtest.cpu_verdict(r)
    return r if as_json else f"{r['seconds']:.0f} s, -{r['drop']:.0f}%, {r['max_temp']} °C. {r['verdict']}"


HANDLERS = {"fix": fix, "backup": backup, "access": access, "connections": connections, "changes": changes, "who-locks": who_locks,
            "errcode": errcode, "hw-test": hw_test}
COMMANDS = {
    "fix": ("fix [printer | sound | mic | camera | bluetooth | usb | update | sleep | boot]", "ne çalışmıyor, neden, ne yapmalı",
            "what is broken, why and what to do"),
    "backup": ("backup", "dosya yedeği, geri yükleme, disk şifreleme durumu", "file backup, restore and disk encryption state"),
    "access": ("access", "hesaplar, uzaktan erişim, kamera / mikrofon kullanımı", "accounts, remote access, camera / microphone use"),
    "connections": ("connections [--internet] [--listening] [süzgeç]", "hangi program nereye bağlı, hangi kapılar açık",
                    "which program connects where, which ports listen"),
    "changes": ("changes [--days N]", "son günlerde ne değişti (program, sürücü, servis, güncelleme)", "what changed recently"),
    "who-locks": ("who-locks <dosya | klasör>", "dosyayı hangi program kilitliyor", "which program locks a file"),
    "errcode": ("errcode <kod>", "hata kodu ne demek", "explain an error code"),
    "hw-test": ("hw-test disk | cpu --yes", "disk hızı / işlemci yük denemesi", "disk speed / CPU load test"),
}
