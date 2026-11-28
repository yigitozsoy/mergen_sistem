"""Güncellemeler: winget'in bildirdiği program güncellemeleri, tamga'nın yeri ve mergen'in kendi yeni sürümü.

Karar (2026-11-28): güncelleme merkezi **tamga** (aile uygulamaları + winget + Windows Update; yönetici kurulumları
tek PowerShell ile, sessiz kurulum hataları vb. orada çözülmüş). mergen güncellemeleri kendi bağlamında GÖSTERİR
(Programlar › Güncellemeler); "Güncelle" tamga kuruluysa tamga'yı açar, değilse winget'i görünür bir konsolda
çalıştırır (yükleyici kendi UAC'ını sorar). `parse_upgrades` tamga/winget.py'den kopyadır — ana kopya tamga'da;
orada değişirse buraya da al.

Ağ: yalnızca winget (kendi kaynakları) ve kendi sürümü için GitHub Releases'e kimliksiz GET; kişisel bilgi gitmez."""
import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request
import winreg

from .. import REPO, __version__

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
NEW_CONSOLE = getattr(subprocess, "CREATE_NEW_CONSOLE", 0x10)
AGREE = ["--accept-source-agreements", "--disable-interactivity"]
TAMGA_APPID = "{FB53E9DE-E7AE-4660-8910-541D2D3F23BF}"
UNINSTALL = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"


def winget_exe():
    w = shutil.which("winget")
    if w:
        return w
    p = os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Microsoft\WindowsApps\winget.exe")
    return p if os.path.exists(p) else None


def _clean(text):
    """Dönen çubuk / ilerleme satırlarını at: her satırın son \\r'den sonrası kalır (tamga kopyası)."""
    return [ln.rsplit("\r", 1)[-1].rstrip() for ln in text.replace("\r\n", "\n").split("\n")]


def parse_upgrades(text):
    """`winget upgrade` çıktısı -> [{name, id, version, available, source}] (tamga/winget.py kopyası).

    Başlık satırı (Name Id Version Available Source, ya da Türkçesi) tire satırının hemen üstündedir;
    sütun başlangıçları başlıktaki sözcüklerin konumu. Tablo ilk boş satırda biter."""
    lines = _clean(text)
    out = []
    for i, ln in enumerate(lines):
        if i == 0 or not re.fullmatch(r"-{10,}", ln.strip()):
            continue
        head = lines[i - 1]
        cols = [m.start() for m in re.finditer(r"\S+", head)]
        if len(cols) < 4:
            continue
        for row in lines[i + 1:]:
            if not row.strip():
                break
            cells = [row[a:b].strip() for a, b in zip(cols, cols[1:] + [None])]
            pid = cells[1]
            if not pid or " " in pid:
                continue
            out.append({"name": cells[0].rstrip("…").strip() or pid, "id": pid, "version": cells[2],
                        "available": cells[3], "source": cells[4] if len(cells) > 4 else ""})
        break
    return out


def list_upgrades(timeout=180):
    """-> (liste, hata). hata: "" | "missing" | "fail"."""
    w = winget_exe()
    if not w:
        return [], "missing"
    try:
        p = subprocess.run([w, "upgrade", "--include-unknown"] + AGREE, capture_output=True, timeout=timeout,
                           creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return [], "fail"
    rows = parse_upgrades(p.stdout.decode("utf-8", "replace"))
    return rows, ("" if rows or p.returncode in (0, -1978335212) else "fail")   # 0x8A150014: güncelleme yok


def run_upgrades(ids=None):
    """winget'i yeni bir konsol penceresinde çalıştırır (kullanıcı ilerlemeyi görür, yükleyici UAC'ını kendisi
    sorar). Birden çok paket: cmd /c ile sırayla, sonunda "pause". Dönüş: Popen."""
    w = winget_exe() or "winget"
    agree = "--accept-source-agreements --accept-package-agreements"
    if ids is None:
        line = f'"{w}" upgrade --all --include-unknown {agree}'
    else:
        line = " & ".join(f'"{w}" upgrade --id "{pid}" --exact {agree}' for pid in ids if re.fullmatch(r"[\w.+-]+", pid))
    if not line:
        return None
    return subprocess.Popen(["cmd.exe", "/c", line + " & echo. & pause"], creationflags=NEW_CONSOLE)


# ---------------------------------------------------------------------------------------------- tamga
def tamga_exe():
    """Kurulu tamga.exe (Inno kaydı: HKCU/HKLM Uninstall\\{AppId}_is1 → InstallLocation)."""
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (0, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(root, UNINSTALL + "\\" + TAMGA_APPID + "_is1", 0,
                                    winreg.KEY_READ | view) as k:
                    loc = str(winreg.QueryValueEx(k, "InstallLocation")[0]).strip().strip('"')
            except OSError:
                continue
            p = os.path.join(loc, "tamga.exe")
            if os.path.exists(p):
                return p
    p = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "tamga", "tamga.exe")
    return p if os.path.exists(p) else None


def open_tamga():
    exe = tamga_exe()
    if not exe:
        return False
    subprocess.Popen([exe], close_fds=True)
    return True


# ---------------------------------------------------------------------------------------------- kendi sürümü
def vtuple(v):
    return tuple(int(x) for x in re.findall(r"\d+", str(v or ""))[:3]) or (0,)


def newer(a, b):
    """a, b'den yeni mi ("0.10" > "0.9")."""
    return vtuple(a) > vtuple(b)


def latest_self(timeout=10):
    """{"version", "page"} | {"error": "none" | "rate" | "net"}. Yalnızca herkese açık sürüm bilgisi."""
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases/latest",
                                 headers={"User-Agent": f"mergen/{__version__}",
                                          "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        return {"error": "none" if e.code == 404 else "rate" if e.code in (403, 429) else "net"}
    except Exception:
        return {"error": "net"}
    m = re.search(r"\d+(?:\.\d+){0,2}", str(data.get("tag_name", "")))
    return {"version": m.group(0) if m else "",
            "page": str(data.get("html_url") or f"https://github.com/{REPO}/releases/latest")}
