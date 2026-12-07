"""Komut satırı: mergen'in topladığı her şeyi yazıyla okumak ve onaylı birkaç ayarı değiştirmek için
(Claude / betikler / MCP sunucusu aynı run() işlevini kullanır).

    python -X utf8 -m mergen.cli help
    python -X utf8 -m mergen.cli summary
    python -X utf8 -m mergen.cli procs --sort cpu --top 10
    python -X utf8 -m mergen.cli devices --problems
    python -X utf8 -m mergen.cli clevo keyboard --brightness 50 --color #ffffff --yes

Veri toplama arayüzsüzdür: mergen penceresi açık olmasa da çalışır. Sistemi değiştiren her komut --yes olmadan
yalnızca ne yapacağını yazar (çıkış kodu 3); --yes ile uygular. Kişisel bilgiler (seri no, MAC, IP…) varsayılan
olarak çıkarılır (--personal ile gösterilir). Hiçbir veri ağa gönderilmez.

    run(argv) -> (kod, metin)     0 tamam · 1 hata · 2 bilinmeyen komut / kullanım · 3 onay gerekli (--yes)
"""
import json
import os
import sys
import threading
import time

from . import __version__
from .i18n import is_tr, t

NEEDS_YES = 3


class _Fail(Exception):
    def __init__(self, msg, code=1):
        super().__init__(msg)
        self.code = code


def _L(tr, en):
    return tr if is_tr() else en


# komut -> (kullanım, tr açıklama, en açıklama)
COMMANDS = {
    "summary": ("summary", "kısa özet: model, işlemci, bellek, ekran kartı, Windows, sıcaklıklar, diskler",
                "short summary: model, CPU, memory, GPU, Windows, temperatures, disks"),
    "system": ("system [bölüm …] [--personal]", "Sistem sekmesinin raporu (bölümler: " + ", ".join(
        ["general", "cpu", "board", "memory", "gpu", "display", "storage", "network", "audio", "usb", "bluetooth",
         "battery"]) + ")", "System tab report (sections as listed)"),
    "sensors": ("sensors [--all]", "sıcaklık, fan, güç, yük (yardımcı + üretici EC)",
                "temperatures, fans, power, load (helper + vendor EC)"),
    "perf": ("perf", "anlık işlemci / bellek / disk / ağ kullanımı", "current CPU / memory / disk / network use"),
    "procs": ("procs [--sort cpu|mem|io] [--top N] [ad]", "süreçler (Görev yöneticisi)", "processes (Task manager)"),
    "kill": ("kill <pid> [--tree] --yes", "süreci sonlandırır", "ends a process"),
    "programs": ("programs [ad]", "kurulu programlar ve Store uygulamaları", "installed programs and Store apps"),
    "startup": ("startup", "başlangıçta çalışanlar", "startup items"),
    "services": ("services [--running] [ad]", "Windows servisleri", "Windows services"),
    "devices": ("devices [--problems] [--hidden] [ad]", "aygıtlar ve sürücüler (Aygıt Yöneticisi)",
                "devices and drivers (Device Manager)"),
    "driver": ("driver <ad | aygıt kimliği>", "bir aygıtın sürücü ayrıntısı ve sürücü bulma bağlantıları",
               "driver details and driver download links for a device"),
    "power": ("power | power plan <ad|guid> --yes | power mode <efficiency|balanced|performance> --yes",
              "Windows güç planı / güç modu", "Windows power plan / power mode"),
    "brightness": ("brightness [0-100] [--yes]", "ekran parlaklığı", "display brightness"),
    "clevo": ("clevo | clevo power-mode <quiet|power_saving|entertainment|performance> --yes | "
              "clevo keyboard [--brightness 0-100] [--color #rrggbb] --yes",
              "Clevo EC: fan, sıcaklık, BIOS güç modu, klavye ışığı", "Clevo EC: fans, temps, BIOS power mode, "
              "keyboard light"),
    "tweaks": ("tweaks list [grup] | show <ad> | apply <ad …> [--restore-point] --yes | undo <ad …> --yes | "
               "undo-list | presets | preset <ad> --yes | status | actions | action <kimlik> --yes | "
               "dns [<sağlayıcı>|undo] --yes | features | feature <kimlik> [--disable] --yes",
               "Windows ayarları (Chris Titus Tech WinUtil'den)", "Windows tweaks (from Chris Titus Tech WinUtil)"),
    "open": ("open [sayfa]", "mergen penceresini açar / o sekmeye geçer", "opens mergen / switches to a tab"),
    "version": ("version", "sürüm", "version"),
    "help": ("help", "bu liste", "this list"),
}
PAGES = ("home", "system", "desk", "device", "devices", "sensors", "performance", "processes", "doctor", "fix", "network",
         "health", "programs", "cleanup", "tweaks")

# Akış çıktısı (watch): varsayılan stdout; uygulama içi konsol kendi iş parçacığında stream / cancel verir.
_local = threading.local()


def emit(line):
    fn = getattr(_local, "stream", None)
    if fn is not None:
        fn(line)
    else:
        print(line, flush=True)


def cancel_event():
    ev = getattr(_local, "cancel", None)
    return ev if ev is not None else threading.Event()


# ------------------------------------------------------------------------------------------------ yardımcılar
def _opts(args, flags=(), values=()):
    """--bayrak ve --ad değer / --ad=değer ayrıştırır → (sözlük, kalan konumsal)."""
    out, rest = {}, []
    it = iter(range(len(args)))
    i = 0
    while i < len(args):
        a = args[i]
        if a.startswith("--"):
            k, eq, v = a[2:].partition("=")
            if k in flags and not eq:
                out[k] = True
            elif k in values:
                if not eq:
                    i += 1
                    if i >= len(args):
                        raise _Fail(_L(f"--{k} için değer eksik", f"missing value for --{k}"), 2)
                    v = args[i]
                out[k] = v
            else:
                raise _Fail(_L(f"bilinmeyen seçenek: {a}", f"unknown option: {a}"), 2)
        else:
            rest.append(a)
        i += 1
    del it
    return out, rest


def _table(rows, cols):
    """rows: [dict], cols: [(başlık, anahtar | işlev, hiza '<' / '>')] → düz metin tablo."""
    if not rows:
        return _L("(boş)", "(empty)")
    cells = []
    for r in rows:
        line = []
        for _, k, _a in cols:
            v = k(r) if callable(k) else r.get(k)
            line.append("" if v is None else str(v))
        cells.append(line)
    widths = [min(60, max(len(h), *(len(c[i]) for c in cells))) for i, (h, _, _) in enumerate(cols)]
    out = ["  ".join(h.ljust(w) for (h, _, _), w in zip(cols, widths)).rstrip()]
    for c in cells:
        parts = []
        for (h, _, a), w, v in zip(cols, widths, c):
            v = v if len(v) <= w else v[:w - 1] + "…"
            parts.append(v.rjust(w) if a == ">" else v.ljust(w))
        out.append("  ".join(parts).rstrip())
    return "\n".join(out)


def _bytes(n):
    from .collect.fmt import human_bytes
    return human_bytes(n, is_tr()) if n else "0"


def _match(q, *fields):
    q = (q or "").casefold()
    return not q or any(q in str(f or "").casefold() for f in fields)


def _confirm(yes, plan):
    """--yes yoksa ne yapılacağını söyleyip durur."""
    if not yes:
        raise _Fail(_L("Yapılacak: ", "Would do: ") + plan + "\n" +
                    _L("Uygulamak için komutu --yes ile yeniden çalıştır.", "Re-run with --yes to apply."), NEEDS_YES)


# ------------------------------------------------------------------------------------------------ okuma komutları
def _system(args, as_json):
    from .collect import report, system
    o, rest = _opts(args, flags=("personal",))
    bad = [s for s in rest if s not in system.SECTIONS]
    if bad:
        raise _Fail(_L("bilinmeyen bölüm: ", "unknown section: ") + ", ".join(bad) + "\n" + ", ".join(system.SECTIONS), 2)
    data = system.collect()
    if rest:
        data["sections"] = [s for s in data["sections"] if s["id"] in rest]
    if as_json:
        return json.loads(report.to_json(data, t, strip=not o.get("personal")))
    return report.to_text(data, t, strip=not o.get("personal")).split("\n", 3)[3]


def _sensor_data(groups=None):
    """Yardımcının anlık okuması + üretici EC'si (yardımcı yoksa yalnızca EC)."""
    from . import helper_client, vendors
    hw = []
    v = None
    try:
        v = vendors.detect_any()
        if v is not None:
            s = v.sensors()
            if s:
                hw.append(s)
    except Exception:
        pass
    info = None
    try:
        from .sensor_service import groups as default_groups
        msg = helper_client.snapshot(groups or [g for g in default_groups() if g != "network"])
        if msg:
            hw += msg.get("hardware", [])
            info = msg.get("info")
    except Exception as e:
        from .config import log_error
        log_error(f"cli sensors: {e!r}")
    return hw, info


def _sensors(args, as_json):
    from .sensor_service import UNITS
    o, _ = _opts(args, flags=("all",))
    hw, info = _sensor_data()
    keep = None if o.get("all") else {"Temperature", "Fan", "Power", "Control"}
    out_hw = []
    for h in hw:
        ss = [s for s in h.get("sensors", []) if s.get("value") is not None and (keep is None or s["type"] in keep)]
        if h["type"] == "Cpu" and not (info or {}).get("pawnio_installed"):
            ss = [s for s in ss if s["type"] not in ("Power", "Voltage", "Current")]    # PawnIO yokken 0 döner
        if not o.get("all"):
            ss = [s for s in ss if not (s["type"] == "Power" and not s["value"])]
        if ss:
            out_hw.append({"name": h["name"], "type": h["type"],
                           "sensors": [{"name": s["name"], "type": s["type"], "value": round(s["value"], 2),
                                        "unit": UNITS.get(s["type"], "")} for s in ss]})
    if as_json:
        return {"hardware": out_hw, "helper": info}
    if not out_hw:
        return _L("Sensör okunamadı (yardımcı yok ve üretici modülü desteklenmiyor).",
                  "No sensors could be read (no helper and no supported vendor module).")
    lines = []
    for h in out_hw:
        lines.append(h["name"])
        w = max(len(s["name"]) for s in h["sensors"])
        order = ["Temperature", "Fan", "Control", "Power", "Clock", "Load", "Voltage"]
        for s in sorted(h["sensors"], key=lambda s: (order.index(s["type"]) if s["type"] in order else 99, s["name"])):
            v = s["value"]
            txt = f"{v:.0f}" if s["type"] in ("Fan", "Temperature", "Control") else f"{v:g}"
            unit = "%" if s["type"] == "Control" else s["unit"]
            lines.append(f"  {s['name'].ljust(w)}  {txt} {unit}".rstrip())
    if info and not info.get("admin"):
        lines.append("")
        lines.append(_L("Not: yardımcı yönetici olmadan çalışıyor (diskler / anakart eksik olabilir).",
                        "Note: the helper runs without admin rights (disks / motherboard may be missing)."))
    return "\n".join(lines)


def _perf(args, as_json):
    import psutil
    psutil.cpu_percent(None)
    d0, n0, t0 = psutil.disk_io_counters(), psutil.net_io_counters(), time.time()
    time.sleep(1.0)
    cpu = psutil.cpu_percent(None)
    per = psutil.cpu_percent(None, percpu=True)
    d1, n1, dt = psutil.disk_io_counters(), psutil.net_io_counters(), time.time() - t0
    vm = psutil.virtual_memory()
    freq = psutil.cpu_freq()
    data = {
        "cpu_percent": cpu, "cpu_per_core": per, "cpu_mhz": round(freq.current) if freq else None,
        "mem_used": vm.total - vm.available, "mem_total": vm.total, "mem_percent": vm.percent,
        "disk_read_bps": round((d1.read_bytes - d0.read_bytes) / dt) if d0 and d1 else None,
        "disk_write_bps": round((d1.write_bytes - d0.write_bytes) / dt) if d0 and d1 else None,
        "net_recv_bps": round((n1.bytes_recv - n0.bytes_recv) / dt), "net_sent_bps": round((n1.bytes_sent - n0.bytes_sent) / dt),
        "uptime_s": round(time.time() - psutil.boot_time()),
        "disks": [{"mount": p.mountpoint, "total": u.total, "free": u.free, "percent": u.percent}
                  for p in psutil.disk_partitions() if "cdrom" not in p.opts and p.fstype
                  for u in [_safe_usage(p.mountpoint)] if u],
    }
    if as_json:
        return data
    up = data["uptime_s"]
    lines = [
        f"{_L('İşlemci', 'CPU')}: %{cpu:.0f}" + (f" · {data['cpu_mhz']} MHz" if data["cpu_mhz"] else ""),
        f"  {_L('çekirdekler', 'cores')}: " + " ".join(f"{x:.0f}" for x in per),
        f"{_L('Bellek', 'Memory')}: {_bytes(data['mem_used'])} / {_bytes(vm.total)} (%{vm.percent:.0f})",
        f"{_L('Disk', 'Disk')}: {_L('okuma', 'read')} {_bytes(data['disk_read_bps'])}/s · "
        f"{_L('yazma', 'write')} {_bytes(data['disk_write_bps'])}/s",
        f"{_L('Ağ', 'Network')}: {_L('alınan', 'recv')} {_bytes(data['net_recv_bps'])}/s · "
        f"{_L('gönderilen', 'sent')} {_bytes(data['net_sent_bps'])}/s",
        f"{_L('Çalışma süresi', 'Uptime')}: {up // 86400}g {up % 86400 // 3600}s {up % 3600 // 60}dk",
    ]
    for dsk in data["disks"]:
        lines.append(f"{dsk['mount']}  {_bytes(dsk['free'])} {_L('boş', 'free')} / {_bytes(dsk['total'])} "
                     f"(%{dsk['percent']:.0f} {_L('dolu', 'used')})")
    return "\n".join(lines)


def _safe_usage(p):
    import psutil
    try:
        return psutil.disk_usage(p)
    except OSError:
        return None


def _procs(args, as_json):
    import psutil
    from .collect import ntproc
    o, rest = _opts(args, values=("sort", "top"))
    sort = o.get("sort", "cpu")
    if sort not in ("cpu", "mem", "io"):
        raise _Fail("--sort cpu|mem|io", 2)
    top = int(o.get("top", 25))
    a = {p["pid"]: p for p in ntproc.snapshot()}
    t0 = time.time()
    time.sleep(0.5)
    b = ntproc.snapshot()
    dt = time.time() - t0
    ncpu = psutil.cpu_count() or 1
    rows = []
    for p in b:
        if p["pid"] == 0:
            continue
        q = a.get(p["pid"])
        cpu = max(0.0, (p["cpu_s"] - q["cpu_s"]) / dt / ncpu * 100) if q else 0.0
        io = ((p["io_read"] + p["io_write"]) - (q["io_read"] + q["io_write"])) / dt if q else 0
        rows.append({"pid": p["pid"], "name": p["name"], "cpu": round(cpu, 1), "mem": p["ws_private"],
                     "io_bps": round(io), "threads": p["threads"], "ppid": p["ppid"]})
    q = " ".join(rest)
    rows = [r for r in rows if _match(q, r["name"], r["pid"])]
    key = {"cpu": "cpu", "mem": "mem", "io": "io_bps"}[sort]
    rows.sort(key=lambda r: r[key], reverse=True)
    rows = rows[:top]
    for r in rows:
        try:
            r["exe"] = psutil.Process(r["pid"]).exe()
        except (psutil.Error, OSError):
            r["exe"] = None
    if as_json:
        return rows
    return _table(rows, [("PID", "pid", ">"), (_L("Ad", "Name"), "name", "<"), ("CPU %", "cpu", ">"),
                         (_L("Bellek", "Memory"), lambda r: _bytes(r["mem"]), ">"),
                         ("Disk/s", lambda r: _bytes(r["io_bps"]), ">"), ("exe", "exe", "<")])


def _kill(args, as_json):
    import psutil
    o, rest = _opts(args, flags=("tree", "yes"))
    if len(rest) != 1 or not rest[0].isdigit():
        raise _Fail(_L("kullanım: ", "usage: ") + COMMANDS["kill"][0], 2)
    pid = int(rest[0])
    try:
        p = psutil.Process(pid)
        name = p.name()
        kids = p.children(recursive=True) if o.get("tree") else []
    except psutil.Error as e:
        raise _Fail(f"PID {pid}: {e}")
    if pid in (0, 4) or name.lower() in ("csrss.exe", "wininit.exe", "smss.exe", "lsass.exe", "services.exe",
                                         "winlogon.exe"):
        raise _Fail(_L(f"{name} kritik bir Windows sürecidir; sonlandırılmaz.",
                       f"{name} is a critical Windows process; it won't be ended."))
    _confirm(o.get("yes"), f"{name} (PID {pid})" + (f" + {len(kids)} " + _L("alt süreç", "child processes")
                                                     if kids else "") + _L(" sonlandırılacak", " will be ended"))
    done = []
    for c in kids + [p]:
        try:
            c.terminate()
            done.append(c.pid)
        except psutil.Error:
            pass
    psutil.wait_procs([psutil.Process(x) for x in done if psutil.pid_exists(x)], timeout=3)
    return {"ended": done} if as_json else _L("Sonlandırıldı: ", "Ended: ") + ", ".join(map(str, done))


def _programs(args, as_json):
    from .collect import programs
    q = " ".join(args)
    rows = [r for r in programs.collect() if _match(q, r.get("name"), r.get("publisher"))]
    rows.sort(key=lambda r: (r.get("name") or "").casefold())
    if as_json:
        return [{k: r.get(k) for k in ("name", "publisher", "version", "date", "size", "location", "kind", "uninstall")}
                for r in rows]
    return _table(rows, [(_L("Ad", "Name"), "name", "<"), (_L("Yayımcı", "Publisher"), "publisher", "<"),
                         (_L("Sürüm", "Version"), "version", "<"), (_L("Tarih", "Date"), "date", "<"),
                         (_L("Boyut", "Size"), lambda r: _bytes(r.get("size")) if r.get("size") else "", ">"),
                         (_L("Klasör", "Folder"), "location", "<")])


def _startup(args, as_json):
    from .collect import services, startup
    rows = startup.collect(services.collect())
    if as_json:
        return [{k: r.get(k) for k in ("name", "source", "command", "exe", "enabled", "publisher")} for r in rows]
    return _table(rows, [(_L("Ad", "Name"), "name", "<"),
                         (_L("Durum", "State"), lambda r: _L("açık", "on") if r.get("enabled") else _L("kapalı", "off"), "<"),
                         (_L("Kaynak", "Source"), "source", "<"), (_L("Komut", "Command"), "command", "<")])


def _services(args, as_json):
    from .collect import services
    o, rest = _opts(args, flags=("running",))
    q = " ".join(rest)
    rows = [r for r in services.collect() if _match(q, r.get("name"), r.get("display"))
            and (not o.get("running") or r.get("state") == "running")]
    if as_json:
        return [{k: r.get(k) for k in ("name", "display", "state", "start", "exe", "pid", "account")} for r in rows]
    return _table(rows, [(_L("Ad", "Name"), "name", "<"), (_L("Görünen ad", "Display"), "display", "<"),
                         (_L("Durum", "State"), "state", "<"), (_L("Başlangıç", "Start"), "start", "<"),
                         ("exe", "exe", "<")])


def _device_rows(o, rest):
    from .collect import drivers
    q = " ".join(rest)
    rows = drivers.collect()
    return [r for r in rows if (r.get("present") or o.get("hidden"))
            and (not o.get("problems") or r.get("problem") or r.get("no_driver"))
            and _match(q, r.get("device"), r.get("class_name"), r.get("provider"), r.get("device_id"))]


def _problem(r):
    if r.get("no_driver"):
        return _L("sürücü yok", "no driver")
    if r.get("problem"):
        return (t(r["problem_key"]) if r.get("problem_key") else "") + f" ({_L('kod', 'code')} {r['problem']})"
    return ""


def _devices(args, as_json):
    o, rest = _opts(args, flags=("problems", "hidden"))
    rows = _device_rows(o, rest)
    rows.sort(key=lambda r: (not (r.get("problem") or r.get("no_driver")), (r.get("class_name") or "").casefold(),
                             (r.get("device") or "").casefold()))
    if as_json:
        return [{k: r.get(k) for k in ("device", "class_name", "problem", "no_driver", "provider", "version", "date",
                                       "inf", "sys", "device_id", "present")} for r in rows]
    if o.get("problems") and not rows:
        return _L("Sorunlu aygıt yok: tüm aygıtların sürücüsü yüklü ve çalışıyor.",
                  "No problem devices: every device has a working driver.")
    return _table(rows, [(_L("Aygıt", "Device"), "device", "<"), (_L("Sınıf", "Class"), "class_name", "<"),
                         (_L("Sorun", "Problem"), _problem, "<"), (_L("Sağlayıcı", "Provider"), "provider", "<"),
                         (_L("Sürüm", "Version"), "version", "<"), (_L("Tarih", "Date"), "date", "<")])


def _driver(args, as_json):
    from .collect import drivers
    if not args:
        raise _Fail(_L("kullanım: ", "usage: ") + COMMANDS["driver"][0], 2)
    q = " ".join(args)
    rows = [r for r in drivers.collect() if r.get("present") or r.get("problem")]
    exact = [r for r in rows if (r.get("device_id") or "").casefold() == q.casefold()]
    hits = exact or [r for r in rows if _match(q, r.get("device"), r.get("device_id"))]
    if not hits:
        raise _Fail(_L("aygıt bulunamadı: ", "no device matches: ") + q)
    if len(hits) > 1 and not exact and not as_json:
        names = "\n".join(f"  {r['device']}  [{r['device_id']}]" for r in hits[:30])
        raise _Fail(_L("birden çok aygıt eşleşti; aygıt kimliğiyle sor:\n", "several devices match; use the ID:\n")
                    + names, 2)
    out = []
    for r in hits[:10]:
        d = {k: r.get(k) for k in ("device", "class_name", "manufacturer", "provider", "version", "date", "signer", "inf",
                                   "sys", "store", "service", "device_id", "hwids", "problem", "no_driver")}
        d["links"] = [{"label": t(k, **kw), "url": u} for k, kw, u in drivers.links(r)]
        out.append(d)
    if as_json:
        return out
    d = out[0]
    lines = [d["device"], _problem(hits[0]) or _L("çalışıyor", "working")]
    for k in ("class_name", "manufacturer", "provider", "version", "date", "signer", "inf", "sys", "store", "service",
              "device_id"):
        if d.get(k):
            lines.append(f"  {k}: {d[k]}")
    if d.get("hwids"):
        lines.append("  hwids: " + " | ".join(d["hwids"]))
    for ln in d["links"]:
        lines.append(f"  → {ln['label']}: {ln['url']}")
    return "\n".join(lines)


# ------------------------------------------------------------------------------------------------ güç / cihaz
def _power(args, as_json):
    from .collect import power
    o, rest = _opts(args, flags=("yes",))
    pw = power.collect()
    if not rest:
        if as_json:
            return pw
        plans = dict(pw["plans"])
        ov = power.OVERLAY_KEY.get(pw.get("overlay"))
        st = pw.get("status") or {}
        lines = [f"{_L('Güç planı', 'Power plan')}: {plans.get(pw['active'], pw['active'])}",
                 f"{_L('Güç modu', 'Power mode')}: {t('ov_' + ov) if ov else '—'}"
                 + ("" if pw["active"] == power.BALANCED else _L(" (yalnızca Dengeli planda değişir)",
                                                                  " (only changes on the Balanced plan)")),
                 f"{_L('Kaynak', 'Source')}: " + (_L("şebeke", "AC") if st.get("ac") else _L("pil", "battery"))
                 + (f" · %{st['battery']}" if st.get("battery") is not None else ""),
                 f"{_L('Parlaklık', 'Brightness')}: " + (f"%{pw['brightness']}" if pw.get("brightness") is not None
                                                         else "—"),
                 _L("Planlar: ", "Plans: ") + ", ".join(n for _, n in pw["plans"])]
        return "\n".join(lines)
    sub = rest[0]
    if sub == "plan" and len(rest) >= 2:
        q = " ".join(rest[1:]).casefold()
        hit = [(g, n) for g, n in pw["plans"] if q in (g.casefold(), n.casefold())] or \
              [(g, n) for g, n in pw["plans"] if q in n.casefold()]
        if len(hit) != 1:
            raise _Fail(_L("plan bulunamadı / belirsiz: ", "plan not found / ambiguous: ") + q, 2)
        _confirm(o.get("yes"), _L("güç planı → ", "power plan → ") + hit[0][1])
        if not power.set_plan(hit[0][0]):
            raise _Fail("PowerSetActiveScheme")
        return _L("Güç planı: ", "Power plan: ") + hit[0][1]
    if sub == "mode" and len(rest) == 2:
        keys = {k: g for g, k in power.OVERLAYS}
        if rest[1] not in keys:
            raise _Fail(" | ".join(keys), 2)
        if pw["active"] != power.BALANCED:
            raise _Fail(_L("Güç modu yalnızca Dengeli planda değişir.", "Power mode only changes on the Balanced plan."))
        _confirm(o.get("yes"), _L("güç modu → ", "power mode → ") + t("ov_" + rest[1]))
        if not power.set_overlay(keys[rest[1]]):
            raise _Fail("PowerSetActiveOverlayScheme")
        return _L("Güç modu: ", "Power mode: ") + t("ov_" + rest[1])
    raise _Fail(_L("kullanım: ", "usage: ") + COMMANDS["power"][0], 2)


def _brightness(args, as_json):
    from .collect import power
    o, rest = _opts(args, flags=("yes",))
    if not rest:
        b = power.collect().get("brightness")
        return {"brightness": b} if as_json else (f"%{b}" if b is not None else _L("desteklenmiyor", "not supported"))
    if not rest[0].isdigit() or not 0 <= int(rest[0]) <= 100:
        raise _Fail("0-100", 2)
    _confirm(o.get("yes"), _L("ekran parlaklığı → %", "display brightness → ") + rest[0])
    if not power.set_brightness(int(rest[0])):
        raise _Fail(_L("parlaklık değiştirilemedi", "brightness could not be changed"))
    return f"%{rest[0]}"


def _clevo(args, as_json):
    from .vendors import clevo
    if not clevo.vendor.detect():
        raise _Fail(_L("Bu bilgisayarda Clevo denetimi (CCDCHUService + InsydeDCHU.dll) yok.",
                       "No Clevo control (CCDCHUService + InsydeDCHU.dll) on this computer."))
    o, rest = _opts(args, flags=("yes",), values=("brightness", "color"))
    v = clevo.vendor
    if not rest:
        d = v.read()
        d["capabilities"] = v.capabilities()
        if as_json:
            return d
        lines = []
        for f in d["fans"]:
            lines.append(f"{f['name'].upper()}: {f.get('temp') or '—'} °C · {f['rpm']} rpm · %{f['duty']}")
        lines.append(f"{_L('BIOS güç modu', 'BIOS power mode')}: {t('pm_' + d['power_mode_key']) if d.get('power_mode_key') else d['power_mode']}")
        lines.append(f"{_L('Fan modu', 'Fan mode')}: {t('fm_' + d['fan_mode_key']) if d.get('fan_mode_key') else d['fan_mode']}")
        if d.get("control_center"):
            lines.append(_L("Control Center açık.", "Control Center is running."))
        return "\n".join(lines)
    if rest[0] == "power-mode" and len(rest) == 2:
        keys = {v_: k for k, v_ in clevo.POWER_MODES.items() if k in clevo.SETTABLE_POWER_MODES}
        if rest[1] not in keys:
            raise _Fail(" | ".join(keys), 2)
        _confirm(o.get("yes"), _L("BIOS güç modu → ", "BIOS power mode → ") + t("pm_" + rest[1])
                 + f"  (OutLog: clevocc30^101^{keys[rest[1]]})")
        v.set_power_mode(keys[rest[1]])
        return _L("Gönderildi; FnKey ~1 sn içinde uygular.", "Sent; FnKey applies it in ~1 s.")
    if rest[0] == "keyboard":
        bright = o.get("brightness")
        color = o.get("color")
        if bright is None and color is None:
            raise _Fail(_L("kullanım: ", "usage: ") + "clevo keyboard [--brightness 0-100] [--color #rrggbb] --yes", 2)
        raw = None
        if bright is not None:
            if not str(bright).isdigit() or not 0 <= int(bright) <= 100:
                raise _Fail("--brightness 0-100", 2)
            raw = round(int(bright) * 255 / 100)
        if color is not None:
            clevo.kb_color_value(color)
        plan = []
        if color is not None:
            plan.append(_L("renk ", "colour ") + color)
        if raw is not None:
            plan.append(_L("parlaklık %", "brightness ") + str(bright))
        _confirm(o.get("yes"), _L("klavye ışığı → ", "keyboard light → ") + ", ".join(plan)
                 + f"  (SetDCHU_Data {clevo.KB_CMD})")
        v.set_keyboard(brightness=raw, color=color)
        from .config import prefs
        last = dict(prefs.get("clevo_kb") or {})
        if color is not None:
            last["color"] = color
        if bright is not None:
            last["brightness_pct"] = int(bright)
        prefs.set("clevo_kb", last)
        return _L("Klavye ışığı ayarlandı.", "Keyboard light set.")
    raise _Fail(_L("kullanım: ", "usage: ") + COMMANDS["clevo"][0], 2)


def _summary(args, as_json):
    import platform
    import psutil
    from .collect import dxgi, wmi
    with wmi.com_thread():
        cs = (wmi.query("SELECT Manufacturer,Model FROM Win32_ComputerSystem", quiet=True) or [{}])[0]
        cpu = (wmi.query("SELECT Name,NumberOfCores,NumberOfLogicalProcessors FROM Win32_Processor", quiet=True)
               or [{}])[0]
        osr = (wmi.query("SELECT Caption,BuildNumber FROM Win32_OperatingSystem", quiet=True) or [{}])[0]
        try:
            gpus = [a["name"] for a in dxgi.adapters(features=False) if not a.get("software")]
        except Exception:
            gpus = []
    hw, _info = _sensor_data(["cpu", "gpu"])
    temps = []
    for h in hw:
        for s in h.get("sensors", []):
            if s["type"] == "Temperature" and s.get("value") and (h["type"] == "EmbeddedController" or
                                                                  s["name"] in ("CPU Package", "GPU Core")):
                temps.append(f"{h['name']} {s['name']}: {s['value']:.0f} °C")
    data = {
        "model": " ".join(x for x in (wmi.clean(cs.get("Manufacturer")), wmi.clean(cs.get("Model"))) if x),
        "cpu": wmi.clean(cpu.get("Name")), "cores": cpu.get("NumberOfCores"),
        "threads": cpu.get("NumberOfLogicalProcessors"), "memory": psutil.virtual_memory().total,
        "gpus": list(dict.fromkeys(gpus)), "windows": f"{osr.get('Caption')} ({osr.get('BuildNumber')})",
        "python": platform.python_version(), "temperatures": temps,
        "disks": [{"mount": p.mountpoint, "free": u.free, "total": u.total}
                  for p in psutil.disk_partitions() if p.fstype for u in [_safe_usage(p.mountpoint)] if u],
    }
    if as_json:
        return data
    lines = [data["model"], f"{data['cpu']} ({data['cores']}C/{data['threads']}T)",
             f"RAM {_bytes(data['memory'])}", "GPU: " + ", ".join(data["gpus"]), data["windows"]]
    lines += temps
    lines += [f"{d['mount']} {_bytes(d['free'])} {_L('boş', 'free')} / {_bytes(d['total'])}" for d in data["disks"]]
    return "\n".join(x for x in lines if x)


def _tweaks(args, as_json):
    try:
        from .winutil import cli as wcli
    except ImportError:
        raise _Fail(_L("Windows ayarları modülü yok.", "Windows tweaks module is missing."))
    try:
        return wcli.run(args, as_json)
    except wcli.NeedsYes as e:
        raise _Fail(str(e), NEEDS_YES)
    except wcli.Usage as e:
        raise _Fail(str(e), 2)


def _open(args, as_json):
    page = args[0] if args else None
    if page and page not in PAGES:
        raise _Fail(" | ".join(PAGES), 2)
    from .app import send_page
    if send_page(page):
        return _L("mergen öne getirildi.", "mergen brought to front.")
    import subprocess
    if getattr(sys, "frozen", False):        # mergen-cli.exe / mergen.com → yanındaki pencereli mergen.exe
        cmd = [os.path.join(os.path.dirname(sys.executable), "mergen.exe")]
    else:
        cmd = [sys.executable, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main.py")]
    if page:
        cmd.append("--page=" + page)
    subprocess.Popen(cmd, close_fds=True, creationflags=0x00000008)
    return _L("mergen başlatıldı.", "mergen started.")


HANDLERS = {"summary": _summary, "system": _system, "sensors": _sensors, "perf": _perf, "procs": _procs, "kill": _kill,
            "programs": _programs, "startup": _startup, "services": _services, "devices": _devices,
            "driver": _driver, "power": _power, "brightness": _brightness, "clevo": _clevo, "tweaks": _tweaks,
            "open": _open}

from . import cli_doctor as _doc  # noqa: E402  (IT aracı komutları: checkup, suspicious, install …)

from . import cli_fix as _fix  # noqa: E402  (sorun çözme: fix, backup, access, errcode …)

from . import cli_net as _net  # noqa: E402  (ağ: net status, routers, history …)

from . import cli_it as _it  # noqa: E402  (envanter, destek paketi, watch, mcp-setup)

HANDLERS.update(_doc.HANDLERS)
HANDLERS.update(_net.HANDLERS)
HANDLERS.update(_fix.HANDLERS)
HANDLERS.update(_it.HANDLERS)
_tail = {k: COMMANDS.pop(k) for k in ("open", "version", "help")}
COMMANDS.update(_doc.COMMANDS)
COMMANDS.update(_net.COMMANDS)
COMMANDS.update(_fix.COMMANDS)
COMMANDS.update(_it.COMMANDS)
COMMANDS.update(_tail)


def help_text():
    w = max(len(u) for u, _, _ in COMMANDS.values())
    w = min(w, 48)
    rows = []
    for use, tr, en in COMMANDS.values():
        desc = _L(tr, en)
        rows.append(f"{use.ljust(w)}  {desc}" if len(use) <= w else f"{use}\n{' ' * w}  {desc}")
    tail = _L("\nTüm komutlar --json kabul eder. Sistemi değiştirenler --yes olmadan yalnızca ne yapacağını söyler.",
              "\nEvery command accepts --json. Commands that change the system only describe the change without --yes.")
    return "\n".join(rows) + tail


def run(argv):
    """Komutu çalıştırır → (kod, metin). Metin --json'da JSON dizesidir."""
    argv = [str(a) for a in argv]
    as_json = "--json" in argv
    argv = [a for a in argv if a != "--json"]
    if not argv or argv[0] in ("help", "-h", "--help"):
        return 0, help_text()
    cmd, args = argv[0].lower(), argv[1:]
    if cmd in ("version", "--version"):
        return 0, f"mergen {__version__}"
    if cmd == "drivers":
        cmd = "devices"
    fn = HANDLERS.get(cmd)
    if fn is None:
        return 2, _L("bilinmeyen komut: ", "unknown command: ") + cmd + _L(" (help ile listele)", " (see help)")
    try:
        out = fn(args, as_json)
    except _Fail as e:
        return e.code, str(e)
    except Exception as e:  # noqa: BLE001  (komut satırına hata dönsün, iz error.log'a)
        import traceback
        from .config import log_error
        log_error("cli: " + " ".join(argv) + "\n" + traceback.format_exc())
        return 1, f"{type(e).__name__}: {e}"
    if out is None:                 # akış komutları (watch) çıktısını kendisi bastı
        return 0, ""
    if as_json:
        return 0, json.dumps(out, ensure_ascii=False, indent=1, default=str)
    return 0, out


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass
    code, out = run(argv)
    if out:
        print(out, file=sys.stderr if code not in (0, NEEDS_YES) else sys.stdout)
    return code


if __name__ == "__main__":
    # -m mergen.cli: modül __main__ olarak yüklenir; cli_doctor "mergen.cli"yi ayrıca yükler → _Fail sınıfı iki kopya
    # olurdu. Tek kopya için paketteki modülün main()'i çalıştırılır.
    from mergen import cli as _pkg
    sys.exit(_pkg.main())
