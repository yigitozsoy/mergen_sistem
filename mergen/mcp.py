"""MCP sunucusu (Model Context Protocol, stdio üzerinden satır başına JSON-RPC 2.0) — Claude gibi istemciler mergen'in
verisini araç olarak okuyabilsin. Ek bağımlılık yok; her araç cli.run() üzerinden çalışır, yani komut satırıyla
birebir aynı davranır.

    python -X utf8 -m mergen.mcp          (kaynaktan)
    mergen.exe --mcp                      (kurulu sürüm)

Sistemi değiştiren araçlar (kill, güç planı / modu, parlaklık, Clevo güç modu / klavye, Windows ayarları) "confirm":
true olmadan hiçbir şey yapmaz, yalnızca ne yapacağını döndürür. İstemcinin araç onayı + bu bayrak = iki adımlı onay.
"""
import json
import sys

from . import __version__

PROTOCOL = "2025-06-18"

_S = {"type": "string"}
_B = {"type": "boolean"}
_I = {"type": "integer"}


def _schema(props=None, required=()):
    return {"type": "object", "properties": props or {}, "required": list(required), "additionalProperties": False}


def _flag(a, name, key=None):
    return [f"--{key or name}"] if a.get(name) else []


def _val(a, name, key=None):
    return [f"--{key or name}", str(a[name])] if a.get(name) not in (None, "") else []


def _words(a, name):
    v = a.get(name)
    if not v:
        return []
    return [str(x) for x in v] if isinstance(v, list) else [str(v)]


# ad -> (açıklama, şema, argv üretici, yazma mı)
TOOLS = {
    "summary": ("Short hardware/OS summary of this Windows PC: model, CPU, RAM, GPUs, Windows build, temperatures, "
                "free disk space.", _schema(), lambda a: ["summary"], False),
    "system_report": ("Detailed system information (like dxdiag) for the chosen sections; personal identifiers are "
                      "removed. Sections: general, cpu, board, memory, gpu, display, storage, network, audio, usb, "
                      "bluetooth, battery.",
                      _schema({"sections": {"type": "array", "items": _S}}),
                      lambda a: ["system"] + _words(a, "sections"), False),
    "sensors": ("Live temperatures, fan speeds, power and fan duty (all=true adds clocks, loads, voltages).",
                _schema({"all": _B}), lambda a: ["sensors"] + _flag(a, "all"), False),
    "performance": ("Current CPU (total and per core), memory, disk and network throughput, uptime, disk usage.",
                    _schema(), lambda a: ["perf"], False),
    "processes": ("Running processes sorted by cpu, mem or io, with exe paths.",
                  _schema({"sort": {"type": "string", "enum": ["cpu", "mem", "io"]}, "top": _I, "filter": _S}),
                  lambda a: ["procs"] + _val(a, "sort") + _val(a, "top") + _words(a, "filter"), False),
    "programs": ("Installed programs and Store apps (name, publisher, version, date, size, folder).",
                 _schema({"filter": _S}), lambda a: ["programs"] + _words(a, "filter"), False),
    "startup": ("Programs, tasks and services that run at startup, with on/off state.", _schema(),
                lambda a: ["startup"], False),
    "services": ("Windows services with state, start type and executable.",
                 _schema({"running_only": _B, "filter": _S}),
                 lambda a: ["services"] + _flag(a, "running_only", "running") + _words(a, "filter"), False),
    "devices": ("Device Manager: devices by class with driver provider/version/date; problems_only lists devices "
                "with errors or without a driver.",
                _schema({"problems_only": _B, "include_disconnected": _B, "filter": _S}),
                lambda a: ["devices"] + _flag(a, "problems_only", "problems") + _flag(a, "include_disconnected", "hidden")
                + _words(a, "filter"), False),
    "driver": ("Driver details for one device (name or device ID) plus links to find a driver (chip maker page, "
               "Microsoft Update Catalog). Nothing is downloaded.",
               _schema({"device": _S}, ["device"]), lambda a: ["driver"] + _words(a, "device"), False),
    "power": ("Windows power plan, power mode (overlay), power source and brightness.", _schema(),
              lambda a: ["power"], False),
    "clevo_status": ("Clevo laptops only: EC fan speeds, CPU/GPU temperature, BIOS power mode, fan mode.",
                     _schema(), lambda a: ["clevo"], False),
    "tweaks_list": ("Windows tweaks available (adapted from Chris Titus Tech WinUtil) with current state; optional "
                    "group filter.", _schema({"group": _S}), lambda a: ["tweaks", "list"] + _words(a, "group"), False),
    "tweak_show": ("Exact changes a tweak makes (registry, services, tasks, scripts) and its current state.",
                   _schema({"name": _S}, ["name"]), lambda a: ["tweaks", "show"] + _words(a, "name"), False),
    "windows_status": ("Windows Update mode (default/security/disabled), DNS per adapter and optional features.",
                       _schema(), lambda a: ["tweaks", "status"], False),
    # ---- yazma (confirm=true olmadan yalnızca önizleme)
    "kill_process": ("End a process (and optionally its children). Without confirm=true only describes it.",
                     _schema({"pid": _I, "tree": _B, "confirm": _B}, ["pid"]),
                     lambda a: ["kill", str(a["pid"])] + _flag(a, "tree") + _flag(a, "confirm", "yes"), True),
    "set_power_plan": ("Switch the Windows power plan by name or GUID. Without confirm=true only describes it.",
                       _schema({"plan": _S, "confirm": _B}, ["plan"]),
                       lambda a: ["power", "plan", str(a["plan"])] + _flag(a, "confirm", "yes"), True),
    "set_power_mode": ("Set the Windows power mode (Balanced plan only): efficiency, balanced, performance, "
                       "better_battery. Without confirm=true only describes it.",
                       _schema({"mode": {"type": "string", "enum": ["efficiency", "balanced", "performance",
                                                                    "better_battery"]}, "confirm": _B}, ["mode"]),
                       lambda a: ["power", "mode", a["mode"]] + _flag(a, "confirm", "yes"), True),
    "set_brightness": ("Set display brightness 0-100. Without confirm=true only describes it.",
                       _schema({"percent": _I, "confirm": _B}, ["percent"]),
                       lambda a: ["brightness", str(a["percent"])] + _flag(a, "confirm", "yes"), True),
    "clevo_power_mode": ("Clevo only: BIOS power mode quiet, power_saving, entertainment, performance. Without "
                         "confirm=true only describes it.",
                         _schema({"mode": {"type": "string", "enum": ["quiet", "power_saving", "entertainment",
                                                                      "performance"]}, "confirm": _B}, ["mode"]),
                         lambda a: ["clevo", "power-mode", a["mode"]] + _flag(a, "confirm", "yes"), True),
    "clevo_keyboard": ("Clevo only: keyboard backlight brightness (0-100) and/or colour (#rrggbb). Without "
                       "confirm=true only describes it.",
                       _schema({"brightness": _I, "color": _S, "confirm": _B}),
                       lambda a: ["clevo", "keyboard"] + _val(a, "brightness") + _val(a, "color")
                       + _flag(a, "confirm", "yes"), True),
    "tweak_apply": ("Apply Windows tweaks by name (current values are saved for undo first). Without confirm=true "
                    "only previews the exact changes.", _schema({"names": {"type": "array", "items": _S}, "confirm": _B},
                                                               ["names"]),
                    lambda a: ["tweaks", "apply"] + _words(a, "names") + _flag(a, "confirm", "yes"), True),
    "windows_fix": ("Run a WinUtil-style Windows action: updates_default, updates_security, updates_disable, fix_repair "
                    "(chkdsk/sfc/DISM), fix_update (reset Windows Update), fix_network, fix_ntp, ultperf_add, "
                    "ultperf_remove, ssh_server. Without confirm=true only shows the script.",
                    _schema({"action": {"type": "string", "enum": ["updates_default", "updates_security",
                                                                   "updates_disable", "fix_repair", "fix_update",
                                                                   "fix_network", "fix_ntp", "ultperf_add",
                                                                   "ultperf_remove", "ssh_server"]},
                             "restore_point": _B, "confirm": _B}, ["action"]),
                    lambda a: ["tweaks", "action", a["action"]] + _flag(a, "restore_point", "restore-point")
                    + _flag(a, "confirm", "yes"), True),
    "set_dns": ("Set DNS on all connected adapters: DHCP, Google, Cloudflare, Cloudflare_Malware, Quad9, Open_DNS, "
                "AdGuard_Ads_Trackers…, or 'undo' to restore the saved previous DNS. Without confirm=true only previews.",
                _schema({"provider": _S, "confirm": _B}, ["provider"]),
                lambda a: ["tweaks", "dns", str(a["provider"])] + _flag(a, "confirm", "yes"), True),
    "tweak_undo": ("Restore the values saved before a tweak was applied. Without confirm=true only previews.",
                   _schema({"names": {"type": "array", "items": _S}, "confirm": _B}, ["names"]),
                   lambda a: ["tweaks", "undo"] + _words(a, "names") + _flag(a, "confirm", "yes"), True),
    # ---- IT aracı (Teşhis sekmesi)
    "checkup": ("Full PC check-up: security (Defender, firewall, UAC), suspicious processes / crypto-miners, background "
                "resource hogs, disk space and health, crashes (blue screens, WHEA), startup bloat, cleanable files, "
                "pending program updates. Returns a 0-100 score and findings with the mergen command that fixes or "
                "details each. quick=true skips the slow steps (event log, cleanup scan, winget). Takes ~5-20 s.",
                _schema({"quick": _B, "include_ok": _B}),
                lambda a: ["checkup"] + _flag(a, "quick") + _flag(a, "include_ok", "all"), False),
    "security_status": ("Microsoft Defender / other antivirus, real-time protection, definition age, last scan, "
                        "firewall profiles, UAC and Defender threat history.", _schema(), lambda a: ["security"], False),
    "security_scorecard": ("Security hardening scorecard (0-100): Secure Boot, TPM, memory integrity (HVCI), LSA "
                           "protection, vulnerable driver blocklist, Spectre mitigations, WDigest, Defender tamper / cloud / "
                           "PUA / network protection / ASR rules / ransomware protection, SmartScreen, UAC level, file "
                           "extensions, AutoRun, PowerShell 2.0 and logging, auto lock, LLMNR, guest SMB, NTLM level, "
                           "account lockout. Each item says whether mergen can fix it (security_fix) or which Windows "
                           "Security page to open.", _schema(), lambda a: ["harden"], False),
    "security_fix": ("Turn on one recommended setting from security_scorecard (id from its output), or undo=true to restore the "
                     "values saved before. Without confirm=true only previews the exact registry / PowerShell changes. "
                     "Admin changes show one UAC prompt; some need a restart.",
                     _schema({"id": _S, "undo": _B, "confirm": _B}, ["id"]),
                     lambda a: ["harden", "undo" if a.get("undo") else "fix", str(a["id"])] + _flag(a, "confirm", "yes"), True),
    "suspicious_processes": ("Scan running processes for malware / hidden crypto-miner signs: known miner names, mining "
                             "pool URLs or algorithms in the command line, connections to pool ports, Windows process "
                             "names running from the wrong folder or look-alike names, executables in Temp / Downloads, "
                             "invalid signatures, obfuscated PowerShell, unsigned windowless processes using GPU/CPU. "
                             "Heuristic: a score, not a verdict.", _schema({"include_minor": _B}),
                             lambda a: ["suspicious"] + _flag(a, "include_minor", "all"), False),
    "resource_hogs": ("Measure for a few seconds which processes use the most CPU, GPU (per engine), memory and disk, "
                      "and whether they have a window (background vs app).",
                      _schema({"seconds": _I, "top": _I, "background_only": _B, "per_process": _B}),
                      lambda a: ["hogs"] + _val(a, "seconds", "secs") + _val(a, "top") +
                      _flag(a, "background_only", "background") + _flag(a, "per_process", "all"), False),
    "upgrade_advice": ("What disk / memory can be bought for this PC: free M.2 slots with PCIe generation and lanes, "
                       "SATA vs NVMe, Thunderbolt for external drives, memory type / form factor / speed, used and free "
                       "slots, BIOS maximum, suggested sizes and exact specs to search for.", _schema(),
                       lambda a: ["upgrade-advice"], False),
    "list_bundles": ("Curated quick-install bundles of common programs (winget ids): basic, office, comm, dev, it, net, "
                     "runtime, media. check_installed marks the ones already installed.", _schema({"check_installed": _B}),
                     lambda a: ["bundles"] + _flag(a, "check_installed", "installed"), False),
    "install_programs": ("Install programs with winget: bundle keys (e.g. 'basic', 'dev') and/or winget ids "
                         "(e.g. 'Git.Git'). Already installed ones are skipped. Without confirm=true only previews. "
                         "Can take minutes.", _schema({"names": {"type": "array", "items": _S}, "confirm": _B}, ["names"]),
                         lambda a: ["install"] + _words(a, "names") + _flag(a, "confirm", "yes"), True),
    "program_updates": ("List installed programs that have an update in winget.", _schema(), lambda a: ["updates"], False),
    "apply_updates": ("Update programs with winget: ids from program_updates, or all=true. Without confirm=true only "
                      "previews.", _schema({"ids": {"type": "array", "items": _S}, "all": _B, "confirm": _B}),
                      lambda a: ["updates", "apply"] + _words(a, "ids") + _flag(a, "all") + _flag(a, "confirm", "yes"),
                      True),
    "defender_scan": ("Run a Microsoft Defender scan: quick (waits, a few minutes), full (starts in a console window and "
                      "returns), or file (path). Without confirm=true only previews.",
                      _schema({"kind": {"type": "string", "enum": ["quick", "full", "file"]}, "path": _S, "confirm": _B},
                              ["kind"]),
                      lambda a: ["defender-scan", a["kind"]] + _words(a, "path") + _flag(a, "confirm", "yes"), True),
    "cleanup_scan": ("Cleanable files by category (temp files, browser / shader caches, crash dumps, Windows Update "
                     "cache, recycle bin…) with sizes; 'admin' ones only from the app.", _schema(),
                     lambda a: ["cleanup"], False),
    "cleanup_run": ("Delete the given cleanup categories (keys from cleanup_scan; empty = every non-admin category). "
                    "Locked / recent temp files are skipped. Without confirm=true only previews.",
                    _schema({"categories": {"type": "array", "items": _S}, "confirm": _B}),
                    lambda a: ["cleanup", "run"] + _words(a, "categories") + _flag(a, "confirm", "yes"), True),
    "network_status": ("Find out why the internet is down or slow: tests each link (PC, Wi-Fi/cable, IP, router, modem, "
                       "provider, internet, DNS, web) and returns the broken one, the reason and what to do. Takes ~8 s.",
                       _schema(), lambda a: ["net", "status"], False),
    "network_info": ("Network details by kind: info (adapters, like ipconfig /all), wifi (current connection: standard, "
                     "channel, width, security), nearby (visible Wi-Fi networks), routers (modem / router model, Wi-Fi "
                     "generation, WAN state; no password needed), devices (known LAN devices), history (Wi-Fi drops with "
                     "reasons). IP, MAC and Wi-Fi names are left out unless personal=true.",
                     _schema({"kind": {"type": "string", "enum": ["info", "wifi", "nearby", "routers", "devices", "history"]},
                              "personal": _B}, ["kind"]),
                     lambda a: ["net", a["kind"]] + _flag(a, "personal"), False),
    "speed_test": ("Internet speed test with speed.cloudflare.com (~20 s, may use a few hundred MB). Without confirm=true "
                   "only describes it.", _schema({"confirm": _B}), lambda a: ["net", "speed"] + _flag(a, "confirm", "yes"), True),
    "network_security": ("Home network / IP security check (read-only, local network + current DNS only): ports the router "
                         "opened via UPnP (to this PC or other devices), double NAT / CGNAT, firewall profiles, Remote Desktop, "
                         "SMBv1, remote-access tools listening, Wi-Fi encryption (open / WEP / TKIP / WPA2 / WPA3) and WPS, DNS "
                         "hijacking (known names resolve correctly? NXDOMAIN redirect?), hosts redirects, proxy, router admin "
                         "over plain HTTP / Telnet. blacklist=true also looks up the public IP on Spamhaus / SpamCop / DroneBL "
                         "(needs confirm=true; sends the IP to those lists).",
                         _schema({"blacklist": _B, "confirm": _B}),
                         lambda a: ["net", "security"] + _flag(a, "blacklist", "blacklist") + _flag(a, "confirm", "yes"),
                         False),
    "network_test": ("Internet tests: speed (down/up, latency under load, what it is enough for; ~20 s, a few hundred MB), "
                     "stability (30 s ping to router and internet: loss / jitter and whether Wi-Fi or provider is at fault, "
                     "gaming / video call suitability), dns (current DNS vs Cloudflare, Google, Quad9, AdGuard, OpenDNS), "
                     "sites (16 popular services: reachable, slow, DNS block, connection reset, certificate interception), "
                     "route (traceroute, double NAT, CGNAT, MTU), ipv6, or all. Without confirm=true only describes it.",
                     _schema({"kinds": {"type": "array", "items": {"type": "string", "enum": ["speed", "stability", "dns",
                                                                                              "sites", "route", "ipv6", "all"]}},
                              "confirm": _B}, ["kinds"]),
                     lambda a: ["net", "test"] + _words(a, "kinds") + _flag(a, "confirm", "yes"), True),
    "troubleshoot": ("Checks why something does not work (printer, sound, microphone, camera, Bluetooth, USB devices, Windows Update, "
                     "sleep, slow start-up) and returns the reason and what to do. Changes nothing.",
                     _schema({"topic": {"type": "string", "enum": ["printer", "sound", "mic", "camera", "bluetooth", "usb", "update",
                                                                    "sleep", "boot"]}}),
                     lambda a: ["fix"] + _words(a, "topic"), False),
    "backup_status": ("File backup, system restore and disk encryption state with advice.", _schema(), lambda a: ["backup"], False),
    "access_audit": ("Accounts, remote access (RDP, AnyDesk-like tools, shares), forced settings, and which apps last used the "
                     "camera, microphone and location.", _schema(), lambda a: ["access"], False),
    "connections": ("Network connections and listening ports by program, with signature (like netstat).",
                    _schema({"internet_only": _B, "listening_only": _B, "filter": _S}),
                    lambda a: ["connections"] + _flag(a, "internet_only", "internet") + _flag(a, "listening_only", "listening")
                    + _words(a, "filter"), False),
    "recent_changes": ("What changed recently: programs, drivers, services, start-up items, updates.", _schema({"days": _I}),
                       lambda a: ["changes"] + _val(a, "days"), False),
    "who_locks": ("Which programs hold a file or folder open.", _schema({"path": _S}, ["path"]), lambda a: ["who-locks"] + _words(a, "path"), False),
    "explain_error": ("Explains a Windows error code, NTSTATUS or blue screen name.", _schema({"code": _S}, ["code"]),
                      lambda a: ["errcode"] + _words(a, "code"), False),
    "hardware_test": ("Disk speed test (512 MB temp file) or 30 s CPU load test. Without confirm=true only describes it.",
                      _schema({"kind": {"type": "string", "enum": ["disk", "cpu"]}, "confirm": _B}, ["kind"]),
                      lambda a: ["hw-test", a["kind"]] + _flag(a, "confirm", "yes"), True),
    "health_summary": ("Crash / stability summary from the event log: blue screens, unexpected shutdowns, WHEA hardware "
                       "errors, GPU driver resets, disk errors, app crashes; battery / disk health alerts.",
                       _schema({"days": _I}), lambda a: ["health"] + _val(a, "days"), False),
    # ---- IT: envanter / destek paketi
    "inventory": ("Asset inventory of this PC: maker, model, chassis, BIOS, CPU, memory modules, GPUs, disks, Windows "
                  "edition / build / install date, license state and channel, Secure Boot, BitLocker, network adapters, "
                  "support page and installed software. Serial, MAC, IP, user / computer name and product key are left "
                  "out unless personal=true. out_file (.csv/.html/.json) writes it to a file; append adds a CSV row.",
                  _schema({"personal": _B, "no_software": _B, "out_file": _S, "append": _B}),
                  lambda a: ["inventory"] + _flag(a, "personal") + _flag(a, "no_software", "no-software")
                  + _val(a, "out_file", "out") + _flag(a, "append"), False),
    "support_bundle": ("Write a support bundle zip (system report, inventory, check-up, 30-day crash summary, problem "
                       "devices, startup items, security state, mergen logs) to the Downloads folder or out_path. "
                       "Personal data is removed unless personal=true. Only writes that file; nothing is sent.",
                       _schema({"out_path": _S, "fresh_checkup": _B, "personal": _B}),
                       lambda a: ["support-bundle"] + _val(a, "out_path", "out") + _flag(a, "fresh_checkup", "checkup")
                       + _flag(a, "personal"), False),
}
# Yalnızca dosya yazan (sistemi değiştirmeyen) araçlar: salt okunur değil ama yıkıcı da değil
WRITES_FILE = {"inventory", "support_bundle"}


def _P(tr, en):
    from .i18n import is_tr
    return tr if is_tr() else en


# ad -> (açıklama, [argüman], ileti üretici)  — "check-up yap ve açıkla" gibi hazır istekler
PROMPTS = {
    "checkup": ("Run a full check-up of this PC and explain the findings in plain language.", [],
                lambda a: _P("mergen'in checkup aracıyla bilgisayarımı denetle. Bulguları önem sırasına göre sade bir dille "
                             "açıkla; her biri için ne yapmam gerektiğini ve hangi mergen komutunun işe yaradığını söyle. "
                             "Benden onay almadan hiçbir ayarı değiştirme.",
                             "Check my PC with the mergen checkup tool. Explain the findings in plain language, most "
                             "important first; for each, say what I should do and which mergen command helps. Do not "
                             "change any setting without asking me.")),
    "slow_pc": ("Find out why this PC is slow.", [],
                lambda a: _P("Bilgisayarım yavaş. mergen ile şunlara bak: resource_hogs (arka planda ne kaynak tüketiyor), "
                             "performance, startup (açılışta başlayanlar), suspicious_processes ve hızlı checkup. En olası "
                             "nedenleri sırala ve ne yapabileceğimi söyle; bir şeyi kapatmadan / değiştirmeden önce sor.",
                             "My PC is slow. Use mergen to check resource_hogs (what uses resources in the background), "
                             "performance, startup items, suspicious_processes and a quick checkup. Rank the likely "
                             "causes and tell me what I can do; ask before ending or changing anything.")),
    "no_internet": ("Find out why the internet is down or slow.", [],
                    lambda a: _P("İnternetim çalışmıyor ya da yavaş. mergen'in network_status aracıyla zinciri sına, "
                                 "gerekirse network_info (wifi, routers, history) ile ayrıntıya bak. Sorunun nerede olduğunu "
                                 "ve adım adım ne yapmam gerektiğini anlat.",
                                 "My internet is down or slow. Test the chain with mergen's network_status tool and, if "
                                 "needed, look deeper with network_info (wifi, routers, history). Tell me where the "
                                 "problem is and what to do step by step.")),
    "something_broken": ("Troubleshoot a device or feature that does not work.",
                         [{"name": "topic", "description": "printer, sound, mic, camera, bluetooth, usb, update, sleep, boot",
                           "required": True}],
                         lambda a: _P(f"Şu çalışmıyor: {a.get('topic', '?')}. mergen'in troubleshoot aracıyla (topic="
                                      f"{a.get('topic', '?')}) nedenini bul, gerekirse recent_changes ve devices "
                                      "(problems_only) ile destekle; çözümü adım adım anlat.",
                                      f"This does not work: {a.get('topic', '?')}. Use mergen's troubleshoot tool "
                                      f"(topic={a.get('topic', '?')}) to find out why, backed by recent_changes and devices "
                                      "(problems_only) if useful, and explain the fix step by step.")),
    "inventory_report": ("Asset report of this PC for IT records.", [],
                         lambda a: _P("mergen'in inventory aracıyla bu bilgisayarın envanterini al ve IT kaydı için kısa bir "
                                      "tablo hazırla (model, işlemci, bellek, disk, Windows ve lisans, BitLocker, güvenli "
                                      "önyükleme, yazılım sayısı); dikkat gerektiren noktaları (lisans, şifreleme, eski BIOS) "
                                      "ayrıca belirt.",
                                      "Take this PC's inventory with mergen's inventory tool and make a short table for IT "
                                      "records (model, CPU, memory, disk, Windows and license, BitLocker, Secure Boot, "
                                      "software count); call out anything that needs attention (license, encryption, old BIOS).")),
}


def prompt_list():
    return [{"name": n, "description": d, "arguments": args} for n, (d, args, _fn) in PROMPTS.items()]


def prompt_get(name, args):
    spec = PROMPTS.get(name)
    if spec is None:
        raise KeyError(name)
    return {"description": spec[0],
            "messages": [{"role": "user", "content": {"type": "text", "text": spec[2](args or {})}}]}


def tool_list():
    out = []
    for name, (desc, schema, _fn, write) in TOOLS.items():
        out.append({"name": name, "description": desc, "inputSchema": schema,
                    "annotations": {"readOnlyHint": not write and name not in WRITES_FILE, "destructiveHint": write,
                                    "openWorldHint": False}})
    return out


def call(name, args):
    """→ (metin, hata mı)."""
    from .cli import NEEDS_YES, run
    spec = TOOLS.get(name)
    if spec is None:
        return f"unknown tool: {name}", True
    try:
        argv = spec[2](args or {})
    except (KeyError, TypeError) as e:
        return f"bad arguments: {e}", True
    code, out = run(argv)
    if code == NEEDS_YES:
        return out + "\n(Not applied: call again with confirm=true after the user agrees.)", False
    return out, code != 0


def handle(msg):
    """Tek JSON-RPC iletisi → cevap sözlüğü (bildirimlerde None)."""
    mid = msg.get("id")
    method = msg.get("method")
    if mid is None:                 # bildirim (notifications/initialized …)
        return None
    if method == "initialize":
        req = (msg.get("params") or {}).get("protocolVersion") or PROTOCOL
        result = {"protocolVersion": req if req in ("2024-11-05", "2025-03-26", "2025-06-18") else PROTOCOL,
                  "capabilities": {"tools": {"listChanged": False}, "prompts": {"listChanged": False}},
                  "serverInfo": {"name": "mergen", "version": __version__},
                  "instructions": "Windows system information, sensors, processes, devices/drivers and tweaks of the "
                                  "user's own PC. Tools that change the system need confirm=true; ask the user first."}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": tool_list()}
    elif method == "prompts/list":
        result = {"prompts": prompt_list()}
    elif method == "prompts/get":
        p = msg.get("params") or {}
        try:
            result = prompt_get(p.get("name"), p.get("arguments") or {})
        except KeyError:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": f"unknown prompt: {p.get('name')}"}}
    elif method == "tools/call":
        p = msg.get("params") or {}
        text, is_err = call(p.get("name"), p.get("arguments") or {})
        result = {"content": [{"type": "text", "text": text}], "isError": is_err}
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def main():
    stdin = sys.stdin.buffer if sys.stdin else None
    if stdin is None:
        return 1
    out = sys.stdout.buffer
    for raw in stdin:
        raw = raw.strip()
        if not raw:
            continue
        try:
            msg = json.loads(raw.decode("utf-8"))
        except ValueError:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        else:
            try:
                resp = handle(msg) if isinstance(msg, dict) else {
                    "jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "batch not supported"}}
            except Exception as e:  # noqa: BLE001
                resp = {"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": -32603, "message": repr(e)}}
        if resp is not None:
            out.write((json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8"))
            out.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
