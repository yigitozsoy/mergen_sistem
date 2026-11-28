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
}


def tool_list():
    out = []
    for name, (desc, schema, _fn, write) in TOOLS.items():
        out.append({"name": name, "description": desc, "inputSchema": schema,
                    "annotations": {"readOnlyHint": not write, "destructiveHint": write, "openWorldHint": False}})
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
                  "capabilities": {"tools": {"listChanged": False}},
                  "serverInfo": {"name": "mergen", "version": __version__},
                  "instructions": "Windows system information, sensors, processes, devices/drivers and tweaks of the "
                                  "user's own PC. Tools that change the system need confirm=true; ask the user first."}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": tool_list()}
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
