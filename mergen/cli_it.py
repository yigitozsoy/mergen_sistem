"""IT / otomasyon komutları (cli.py'nin devamı): envanter, destek paketi, canlı izleme (JSON satırları), Claude'a MCP
olarak ekleme.

- `inventory` kişisel alanları (bilgisayar / kullanıcı adı, seri, MAC, IP, ürün anahtarı) --personal olmadan çıkarır;
  `--out x.csv --append` ile çok makinenin envanteri tek CSV'de toplanır.
- `support-bundle` yalnızca bir zip yazar (sistemi değiştirmez); içindeki metinlerde kullanıcı / bilgisayar adı maskelenir.
- `watch` her aralıkta bir JSON satırı basar (Ctrl+C ya da --count ile biter); uygulama içi konsolda da canlı akar."""
import datetime
import json
import os
import time
import zipfile

from .i18n import t


def _cli():
    from . import cli
    return cli


def _L(tr, en):
    return _cli()._L(tr, en)


def _downloads():
    """İndirilenler klasörü (FOLDERID_Downloads; taşınmış olabilir), yoksa kullanıcı klasörü."""
    try:
        import ctypes
        import uuid
        g = ctypes.create_string_buffer(uuid.UUID("374DE290-123F-4565-9164-39C4925E467B").bytes_le)
        p = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(g, 0, None, ctypes.byref(p)) == 0:
            v = p.value
            ctypes.windll.ole32.CoTaskMemFree(p)
            if v and os.path.isdir(v):
                return v
    except Exception:
        pass
    return os.path.expanduser("~")


# ------------------------------------------------------------------------------------------------ inventory
def inventory(args, as_json):
    c = _cli()
    o, _rest = c._opts(args, flags=("personal", "no-software", "append"), values=("out",))
    from .collect import inventory as inv
    d = inv.gather(software=not o.get("no-software"))
    if not o.get("personal"):
        d = inv.strip(d)
    if o.get("out"):
        path = os.path.abspath(o["out"])
        try:
            inv.write(path, d, append=bool(o.get("append")))
        except ValueError:
            raise c._Fail(_L("--out uzantısı .csv, .html ya da .json olmalı", "--out must end in .csv, .html or .json"), 2)
        if as_json:
            return {"written": path}
        return _L("Yazıldı: ", "Written: ") + path
    if as_json:
        return d
    f = inv.flat(d)
    names = {"computer": _L("Bilgisayar", "Computer"), "user": _L("Kullanıcı", "User"), "domain": _L("Etki alanı", "Domain"),
             "manufacturer": _L("Üretici", "Manufacturer"), "model": "Model", "serial": _L("Seri no", "Serial"),
             "chassis": _L("Kasa", "Chassis"), "bios": "BIOS", "bios_date": _L("BIOS tarihi", "BIOS date"),
             "cpu": _L("İşlemci", "CPU"), "cores": _L("Çekirdek", "Cores"), "threads": _L("İş parçacığı", "Threads"),
             "memory_gb": _L("Bellek (GB)", "Memory (GB)"), "memory_modules": _L("Bellek modülü", "Memory modules"),
             "gpus": _L("Ekran kartı", "GPU"), "disks": "Disk", "os": "Windows", "os_build": _L("Derleme", "Build"),
             "os_install": _L("Kurulum", "Installed"), "last_boot": _L("Son açılış", "Last boot"),
             "license": _L("Lisans", "License"), "license_channel": _L("Lisans kanalı", "License channel"),
             "secure_boot": _L("Güvenli önyükleme", "Secure Boot"), "bitlocker": "BitLocker", "macs": "MAC",
             "support_url": _L("Destek sayfası", "Support page"), "software_count": _L("Kurulu yazılım", "Installed software")}
    w = max(len(v) for v in names.values())
    lines = [f"{names[k].ljust(w)}  {v}" for k, v in f.items() if k in names and v not in ("", None)]
    if d.get("workgroup"):
        lines.insert(0, f"{_L('Çalışma grubu', 'Workgroup').ljust(w)}  {d['workgroup']}")
    if not o.get("personal"):
        lines.append(_L("\nKişisel bilgiler çıkarıldı (--personal ile gösterilir). Dosyaya: --out envanter.csv|html|json",
                        "\nPersonal data removed (--personal shows it). To a file: --out inventory.csv|html|json"))
    return "\n".join(lines)


# ------------------------------------------------------------------------------------------------ support-bundle
def _mask(text, words):
    for w in sorted((x for x in words if x and len(x) >= 3), key=len, reverse=True):
        text = text.replace(w, "<…>")
    return text


def _tail(path, limit=512 * 1024):
    try:
        with open(path, "rb") as fh:
            fh.seek(0, 2)
            n = fh.tell()
            fh.seek(max(0, n - limit))
            return fh.read().decode("utf-8", "replace")
    except OSError:
        return None


def support_bundle(args, as_json):
    """Destek paketi: sistem raporu + envanter + check-up + sağlık + sorunlu aygıtlar + başlangıç + günlükler."""
    c = _cli()
    o, _rest = c._opts(args, flags=("personal", "checkup"), values=("out",))
    from .config import CACHE_DIR, DATA_DIR, read_json
    personal = bool(o.get("personal"))
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M")
    path = os.path.abspath(o.get("out") or os.path.join(_downloads(), f"mergen-{_L('destek', 'support')}-{stamp}.zip"))
    if os.path.isdir(path):
        path = os.path.join(path, f"mergen-{_L('destek', 'support')}-{stamp}.zip")
    words = []
    if not personal:
        prof = os.environ.get("USERPROFILE") or ""
        words = [prof, prof.replace("\\", "/"), os.environ.get("USERNAME"), os.environ.get("COMPUTERNAME"),
                 os.environ.get("USERDOMAIN") if os.environ.get("USERDOMAIN") != os.environ.get("COMPUTERNAME") else None]
    files, notes = {}, []

    def piece(name, argv):
        code, out = c.run(argv + (["--personal"] if personal and argv[0] in ("system", "inventory") else []))
        if code == 0 and out:
            files[name] = out
        else:
            notes.append(f"{name}: {_L('alınamadı', 'failed')} ({code}) {str(out)[:200]}")

    from .collect import wmi
    with wmi.com_thread():
        piece("system.txt", ["system"])
        piece("inventory.json", ["inventory", "--json"])
        cached = read_json(os.path.join(CACHE_DIR, "checkup.json"))
        if o.get("checkup") or not cached:
            piece("checkup.json", ["checkup", "--json", "--quick"] if not o.get("checkup") else ["checkup", "--json"])
        else:
            files["checkup.json"] = json.dumps(cached, ensure_ascii=False, indent=1, default=str)
            notes.append(_L("checkup.json: önbellekteki son check-up (yenisi için --checkup)",
                            "checkup.json: last cached check-up (use --checkup for a fresh one)"))
        piece("health.txt", ["health", "--days", "30"])
        piece("devices-problems.txt", ["devices", "--problems"])
        piece("startup.txt", ["startup"])
        piece("security.txt", ["security"])
        piece("harden.txt", ["harden"])
    for name in ("error.log", "helper.log"):
        txt = _tail(os.path.join(DATA_DIR, name))
        if txt:
            files["logs/" + name] = txt
    readme = [f"mergen {_cli().__version__} — {_L('destek paketi', 'support bundle')} {stamp}", "",
              _L("İçerik: sistem raporu, envanter, check-up, son 30 günün çökme / hata özeti, sorunlu aygıtlar, "
                 "başlangıç öğeleri, güvenlik durumu, mergen günlükleri.",
                 "Contents: system report, inventory, check-up, crash / error summary for the last 30 days, problem "
                 "devices, startup items, security state, mergen logs."),
              _L("Kişisel bilgiler (seri no, MAC, IP, kullanıcı / bilgisayar adı) çıkarıldı." if not personal else
                 "Kişisel bilgiler DAHİL (--personal).",
                 "Personal data (serials, MAC, IP, user / computer name) removed." if not personal else
                 "Personal data INCLUDED (--personal)."),
              _L("Hiçbir şey otomatik gönderilmez; bu dosyayı kendiniz paylaşırsınız.",
                 "Nothing is sent anywhere; you share this file yourself.")] + ([""] + notes if notes else [])
    files["README.txt"] = "\n".join(readme)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, txt in files.items():
            z.writestr(name, _mask(txt, words) if words else txt)
    size = os.path.getsize(path)
    if as_json:
        return {"written": path, "size": size, "files": sorted(files), "notes": notes}
    return (_L("Destek paketi yazıldı: ", "Support bundle written: ") + path + f" ({c._bytes(size)})\n  " +
            "\n  ".join(sorted(files)) + ("\n" + "\n".join(notes) if notes else ""))


# ------------------------------------------------------------------------------------------------ watch
def _temps():
    out = {}
    hw, _info = _cli()._sensor_data(["cpu", "gpu"])
    for h in hw:
        for s in h.get("sensors", []):
            if s["type"] == "Temperature" and s.get("value") and (h["type"] == "EmbeddedController" or
                                                                  s["name"] in ("CPU Package", "GPU Core")):
                out[f"{h['name']} {s['name']}"] = round(s["value"], 1)
    return out


def watch(args, as_json):
    """Her --interval saniyede bir JSON satırı: işlemci, bellek, disk, ağ (+ --sensors sıcaklıklar)."""
    import psutil
    c = _cli()
    o, _rest = c._opts(args, flags=("sensors",), values=("interval", "count"))
    try:
        iv = max(0.5, float(o.get("interval") or 1))
        count = int(o["count"]) if o.get("count") else None
    except ValueError:
        raise c._Fail(_L("kullanım: ", "usage: ") + COMMANDS["watch"][0], 2)
    cancel = c.cancel_event()
    psutil.cpu_percent(None)
    d0, n0, t0 = psutil.disk_io_counters(), psutil.net_io_counters(), time.time()
    n = 0
    try:
        while count is None or n < count:
            if cancel.wait(iv):
                break
            d1, n1, t1 = psutil.disk_io_counters(), psutil.net_io_counters(), time.time()
            dt = max(0.001, t1 - t0)
            vm = psutil.virtual_memory()
            row = {"t": datetime.datetime.now().isoformat(timespec="seconds"), "cpu": psutil.cpu_percent(None),
                   "mem": vm.percent, "mem_used": vm.total - vm.available,
                   "disk_r": round((d1.read_bytes - d0.read_bytes) / dt) if d0 and d1 else None,
                   "disk_w": round((d1.write_bytes - d0.write_bytes) / dt) if d0 and d1 else None,
                   "net_r": round((n1.bytes_recv - n0.bytes_recv) / dt), "net_s": round((n1.bytes_sent - n0.bytes_sent) / dt)}
            if o.get("sensors"):
                row["temps"] = _temps()
            c.emit(json.dumps(row, ensure_ascii=False))
            d0, n0, t0 = d1, n1, t1
            n += 1
    except KeyboardInterrupt:
        pass
    return None


# ------------------------------------------------------------------------------------------------ mcp-setup
def mcp_setup(args, as_json):
    c = _cli()
    o, rest = c._opts(args, flags=("yes",))
    from . import mcp_setup as ms
    st = ms.status()
    targets = [x for x in rest if x in ("desktop", "code", "all")]
    if rest and not targets:
        raise c._Fail(_L("kullanım: ", "usage: ") + COMMANDS["mcp-setup"][0], 2)
    if not targets:
        if as_json:
            return st
        lines = [_L("Komut: ", "Command: ") + st["command"]]
        for x in st["targets"]:
            lines.append(f"{'Claude Desktop' if x['target'] == 'desktop' else 'Claude Code'}: "
                         f"{t('mcp_state_' + x['state'])}" + (f"  ({x['path']})" if x.get("path") else ""))
        lines.append(_L("Eklemek için: mergen mcp-setup desktop|code|all --yes",
                        "To add: mergen mcp-setup desktop|code|all --yes"))
        return "\n".join(lines)
    want = {"desktop", "code"} if "all" in targets else set(targets)
    plan = []
    if "desktop" in want:
        plan.append(f"Claude Desktop: {(st['targets'][0]['path'] or '—')} → mcpServers.mergen = {st['command']}")
    if "code" in want:
        plan.append("Claude Code: " + " ".join(ms.code_add_argv()))
    c._confirm(o.get("yes"), "\n  " + "\n  ".join(plan))
    done, errs = [], []
    if "desktop" in want:
        try:
            done.append("Claude Desktop: " + ms.desktop_apply())
        except Exception as e:
            errs.append(f"Claude Desktop: {e}")
    if "code" in want:
        try:
            ms.code_apply()
            done.append("Claude Code: user scope")
        except Exception as e:
            errs.append(f"Claude Code: {e}")
    if as_json:
        return {"done": done, "errors": errs}
    if errs and not done:
        raise c._Fail("\n".join(errs))
    return "\n".join([_L("Eklendi — ", "Added — ") + x for x in done] + errs +
                     [_L("Claude'u yeniden başlatınca mergen araçları görünür.", "Restart Claude to see the mergen tools.")])


HANDLERS = {"inventory": inventory, "support-bundle": support_bundle, "watch": watch, "mcp-setup": mcp_setup}

COMMANDS = {
    "inventory": ("inventory [--personal] [--no-software] [--out dosya.csv|html|json [--append]]",
                  "envanter / varlık kaydı: model, seri, donanım, Windows ve lisans, ağ, BitLocker, yazılımlar",
                  "asset inventory: model, serial, hardware, Windows and license, network, BitLocker, software"),
    "support-bundle": ("support-bundle [--out yol] [--checkup] [--personal]",
                       "destek paketi (zip): rapor, envanter, check-up, sağlık, aygıtlar, günlükler; kişisel bilgiler çıkarılmış",
                       "support bundle (zip): report, inventory, check-up, health, devices, logs; personal data removed"),
    "watch": ("watch [--interval sn] [--count N] [--sensors]", "canlı izleme: her aralıkta bir JSON satırı",
              "live monitor: one JSON line per interval"),
    "mcp-setup": ("mcp-setup [desktop|code|all --yes]", "mergen'i Claude Desktop / Claude Code'a MCP sunucusu olarak ekler",
                  "adds mergen to Claude Desktop / Claude Code as an MCP server"),
}
