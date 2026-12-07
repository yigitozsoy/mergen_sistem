"""mergen'i Claude'a MCP sunucusu olarak tanıtma (Claude Desktop + Claude Code). Arayüzsüz; CLI `mcp-setup` ve
"•••" › Claude'a MCP olarak ekle aynı işlevleri kullanır.

- Claude Desktop: `%APPDATA%\\Claude\\claude_desktop_config.json` (Store sürümünde paket klasöründeki kopyası)
  içindeki `mcpServers.mergen`. Yazmadan önce `.bak-mergen` yedeği alınır; dosya bozuksa dokunulmaz.
- Claude Code: `claude mcp add --scope user …` (Claude Code kendi dosyasını kendisi yazar; ~/.claude.json'a mergen
  doğrudan YAZMAZ, yalnızca durum için okur). `claude` PATH'te yoksa kopyalanacak komut verilir.
Kurulu sürümde komut `mergen-cli.exe --mcp` (konsol alt sistemi; yoksa `mergen.exe --mcp`), kaynaktan çalışırken
bu Python + `-m mergen.mcp` + PYTHONPATH."""
import glob
import json
import os
import shutil
import subprocess
import sys

NAME = "mergen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NO_WINDOW = 0x08000000


def server_entry():
    """→ {"command", "args", ["env"]} (Claude Desktop biçimi)."""
    if getattr(sys, "frozen", False):
        d = os.path.dirname(sys.executable)
        cli = os.path.join(d, "mergen-cli.exe")
        return {"command": cli if os.path.exists(cli) else sys.executable, "args": ["--mcp"]}
    py = sys.executable
    if os.path.basename(py).lower() == "pythonw.exe":
        py = os.path.join(os.path.dirname(py), "python.exe")
    return {"command": py, "args": ["-X", "utf8", "-m", "mergen.mcp"], "env": {"PYTHONPATH": ROOT}}


def command_line(entry=None):
    e = entry or server_entry()
    return subprocess.list2cmdline([e["command"]] + e["args"])


# ------------------------------------------------------------------------------------------------ Claude Desktop
def desktop_config_path():
    """Var olan Claude Desktop yapılandırması (ya da kurulu Claude'un yazacağı yer); Claude yoksa None."""
    appdata = os.environ.get("APPDATA", "")
    local = os.environ.get("LOCALAPPDATA", "")
    cands = [os.path.join(appdata, "Claude")]
    cands += glob.glob(os.path.join(local, "Packages", "Claude_*", "LocalCache", "Roaming", "Claude"))
    for d in cands:
        f = os.path.join(d, "claude_desktop_config.json")
        if os.path.exists(f):
            return f
    for d in cands:
        if os.path.isdir(d):
            return os.path.join(d, "claude_desktop_config.json")
    return None


def _read(path):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8-sig") as fh:
        txt = fh.read()
    return json.loads(txt) if txt.strip() else {}


def compare(current, entry):
    """Saf: kayıtlı girdi ile istenen → 'absent' / 'same' / 'different'."""
    if not current:
        return "absent"
    keys = ("command", "args", "env")
    return "same" if all((current.get(k) or None) == (entry.get(k) or None) for k in keys) else "different"


def desktop_status(entry=None):
    path = desktop_config_path()
    if path is None:
        return {"target": "desktop", "state": "missing", "path": None}
    try:
        cur = (_read(path).get("mcpServers") or {}).get(NAME)
    except (OSError, ValueError) as e:
        return {"target": "desktop", "state": "broken", "path": path, "error": str(e)}
    return {"target": "desktop", "state": compare(cur, entry or server_entry()), "path": path}


def desktop_apply(entry=None):
    path = desktop_config_path()
    if path is None:
        raise RuntimeError("Claude Desktop not found")
    data = _read(path)                # bozuk JSON → ValueError, dosyaya dokunulmaz
    if os.path.exists(path):
        shutil.copy2(path, path + ".bak-mergen")
    data.setdefault("mcpServers", {})[NAME] = entry or server_entry()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    return path


# ------------------------------------------------------------------------------------------------ Claude Code
def claude_exe():
    return shutil.which("claude")


def code_status(entry=None):
    entry = entry or server_entry()
    f = os.path.join(os.path.expanduser("~"), ".claude.json")
    cur = None
    try:
        cur = (_read(f).get("mcpServers") or {}).get(NAME)
    except (OSError, ValueError):
        pass
    if cur:
        cur = {k: cur.get(k) for k in ("command", "args", "env")}
    state = compare(cur, entry)
    if state == "absent" and not claude_exe():
        state = "no_cli"
    return {"target": "code", "state": state, "path": f, "cli": claude_exe()}


def code_add_argv(entry=None):
    """`claude mcp add` komutu (kullanıcı kapsamı)."""
    e = entry or server_entry()
    argv = ["claude", "mcp", "add", "--scope", "user"]
    for k, v in (e.get("env") or {}).items():
        argv += ["-e", f"{k}={v}"]
    return argv + [NAME, "--", e["command"]] + list(e["args"])


def code_apply(entry=None):
    exe = claude_exe()
    if not exe:
        raise RuntimeError("claude CLI not on PATH")
    argv = code_add_argv(entry)
    argv[0] = exe
    run = dict(capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
               creationflags=NO_WINDOW)
    if code_status(entry)["state"] == "different":
        subprocess.run([exe, "mcp", "remove", "--scope", "user", NAME], **run)
    r = subprocess.run(argv, **run)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout or "").strip() or f"exit {r.returncode}")
    return (r.stdout or "").strip()


def status(entry=None):
    entry = entry or server_entry()
    return {"entry": entry, "command": command_line(entry), "targets": [desktop_status(entry), code_status(entry)]}
