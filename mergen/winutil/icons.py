"""Hızlı simge değiştirici ve simge önbelleği araçları.

Masaüstü kısayolları (.lnk) ve klasörlerin simgelerini tek tıkla değiştirir (.ico / .exe / .dll / .png / .jpg),
resimleri otomatik çok çözünürlüklü .ico'ya çevirir, eski simgeyi geri alınabilir biçimde kaydeder ve
Explorer'ı yeniden başlatmadan SHChangeNotify ile masaüstünü tazeler."""
import ctypes
import glob
import hashlib
import json
import os
import re
import struct
import subprocess
import winreg

from ..config import DATA_DIR, log_error
from .extra import ICONS_DIR

UNDO_FILE = os.path.join(DATA_DIR, "icons-undo.json")
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}
ICON_EXTS = {".ico", ".exe", ".dll", ".icl"}

_FILE_ATTR_READONLY = 0x01
_FILE_ATTR_HIDDEN = 0x02
_FILE_ATTR_SYSTEM = 0x04
_SHCNE_UPDATEITEM = 0x00002000
_SHCNE_ASSOCCHANGED = 0x08000000
_SHCNF_PATHW = 0x0005
_SHCNF_IDLIST = 0x0000


def user_desktop():
    """Kullanıcının gerçek Masaüstü klasörü (OneDrive'a taşınmışsa onu döner)."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            val, _ = winreg.QueryValueEx(k, "Desktop")
            p = os.path.expandvars(val)
            if os.path.isdir(p):
                return p
    except OSError:
        pass
    p = os.path.join(os.path.expanduser("~"), "Desktop")
    return p if os.path.isdir(p) else os.path.expanduser("~")


def _parse_icon_loc(raw):
    """"C:\\a\\b.ico,0" → ("C:\\a\\b.ico", 0)."""
    if not raw:
        return "", 0
    s = str(raw).strip()
    if "," in s:
        p, idx = s.rsplit(",", 1)
        try:
            return os.path.expandvars(p.strip().strip('"')), int(idx.strip())
        except ValueError:
            return os.path.expandvars(p.strip().strip('"')), 0
    return os.path.expandvars(s.strip('"')), 0


def read_lnk(path):
    """Bir .lnk kısayolunun (hedef, simge_yolu, simge_indeksi) bilgilerini okur."""
    import win32com.client
    shell = win32com.client.Dispatch("WScript.Shell")
    sc = shell.CreateShortcut(path)
    target = sc.TargetPath or ""
    ico_path, ico_idx = _parse_icon_loc(sc.IconLocation or "")
    if not ico_path or ico_path == ",0":
        ico_path = target
        ico_idx = 0
    return target, ico_path, ico_idx


def read_folder_icon(folder):
    """Bir klasörün desktop.ini içindeki (simge_yolu, simge_indeksi) değerini okur."""
    ini = os.path.join(folder, "desktop.ini")
    if not os.path.isfile(ini):
        return "", 0
    try:
        with open(ini, "rb") as f:
            raw = f.read()
        text = raw.decode("utf-16") if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else raw.decode("utf-8", "replace")
    except OSError:
        return "", 0
    for ln in text.splitlines():
        m = re.match(r"^\s*IconResource\s*=\s*(.+)$", ln, re.I)
        if m:
            return _parse_icon_loc(m.group(1))
        m2 = re.match(r"^\s*IconFile\s*=\s*(.+)$", ln, re.I)
        if m2:
            p = os.path.expandvars(m2.group(1).strip().strip('"'))
            idx = 0
            for ln2 in text.splitlines():
                m3 = re.match(r"^\s*IconIndex\s*=\s*(-?\d+)", ln2, re.I)
                if m3:
                    idx = int(m3.group(1))
            return p, idx
    return "", 0


def inspect_item(path):
    """Tek bir .lnk dosyası ya da klasör için öğe sözlüğü döndürür (desteklenmiyorsa None)."""
    path = os.path.abspath(path)
    if os.path.isdir(path):
        ico_p, ico_i = read_folder_icon(path)
        return {
            "path": path,
            "name": os.path.basename(path) or path,
            "kind": "dir",
            "target": path,
            "icon_path": ico_p,
            "icon_index": ico_i,
            "writable": os.access(path, os.W_OK),
        }
    if os.path.isfile(path) and path.lower().endswith(".lnk"):
        try:
            target, ico_p, ico_i = read_lnk(path)
        except Exception as e:
            log_error(f"icons.read_lnk {path}: {e!r}")
            target, ico_p, ico_i = "", "", 0
        return {
            "path": path,
            "name": os.path.splitext(os.path.basename(path))[0],
            "kind": "lnk",
            "target": target,
            "icon_path": ico_p,
            "icon_index": ico_i,
            "writable": os.access(path, os.W_OK),
        }
    return None


def scan_desktop(folder=None):
    """Masaüstündeki kısayol (.lnk) ve klasörleri listeler."""
    root = folder or user_desktop()
    items = []
    try:
        entries = sorted(os.scandir(root), key=lambda e: (not e.is_dir(), e.name.casefold()))
    except OSError:
        return []
    for e in entries:
        if e.name.startswith(".") or e.name.lower() == "desktop.ini":
            continue
        if e.is_dir() or e.name.lower().endswith(".lnk"):
            info = inspect_item(e.path)
            if info:
                items.append(info)
    return items


# ------------------------------------------------------------------------------------------------ PNG/JPG → ICO
def image_to_ico(src_path, dest_ico=None, sizes=(16, 32, 48, 256)):
    """PNG / JPG / BMP / WebP görselini çok çözünürlüklü PNG-gömülü .ico dosyasına çevirir (Qt QImage ile)."""
    from PyQt6.QtCore import QBuffer, QIODevice, Qt
    from PyQt6.QtGui import QImage, QPainter

    img = QImage(src_path)
    if img.isNull():
        raise ValueError(f"Görüntü okunamadı: {src_path}")
    img = img.convertToFormat(QImage.Format.Format_ARGB32)

    frames = []
    for sz in sizes:
        canvas = QImage(sz, sz, QImage.Format.Format_ARGB32)
        canvas.fill(Qt.GlobalColor.transparent)
        scaled = img.scaled(sz, sz, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        p = QPainter(canvas)
        p.drawImage((sz - scaled.width()) // 2, (sz - scaled.height()) // 2, scaled)
        p.end()
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        canvas.save(buf, "PNG")
        frames.append((sz, bytes(buf.data())))

    if not dest_ico:
        os.makedirs(ICONS_DIR, exist_ok=True)
        with open(src_path, "rb") as f:
            h = hashlib.sha256(f.read()).hexdigest()[:12]
        stem = re.sub(r"[^a-zA-Z0-9_-]", "_", os.path.splitext(os.path.basename(src_path))[0])[:24] or "icon"
        dest_ico = os.path.join(ICONS_DIR, f"{stem}_{h}.ico")
    else:
        os.makedirs(os.path.dirname(os.path.abspath(dest_ico)), exist_ok=True)

    header = struct.pack("<HHH", 0, 1, len(frames))
    offset = 6 + 16 * len(frames)
    entries = []
    blobs = []
    for sz, data in frames:
        b = 0 if sz >= 256 else sz
        entries.append(struct.pack("<BBBBHHII", b, b, 0, 0, 1, 32, len(data), offset))
        blobs.append(data)
        offset += len(data)
    with open(dest_ico, "wb") as f:
        f.write(header + b"".join(entries) + b"".join(blobs))
    return dest_ico


# ------------------------------------------------------------------------------------------------ geri alma kaydı
def undo_records():
    try:
        with open(UNDO_FILE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_undo(d):
    os.makedirs(os.path.dirname(UNDO_FILE), exist_ok=True)
    tmp = UNDO_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, UNDO_FILE)


def _remember_icon(item_path, old_ico, old_idx):
    key = os.path.abspath(item_path).casefold()
    recs = undo_records()
    if key not in recs:
        recs[key] = {"path": os.path.abspath(item_path), "icon_path": old_ico, "icon_index": old_idx}
        _save_undo(recs)


def has_undo(item_path):
    return os.path.abspath(item_path).casefold() in undo_records()


# ------------------------------------------------------------------------------------------------ uygulama
def _set_attrs(path, add=0, remove=0):
    k32 = ctypes.windll.kernel32
    cur = k32.GetFileAttributesW(path)
    if cur == 0xFFFFFFFF:
        return
    new = (cur | add) & ~remove
    k32.SetFileAttributesW(path, new)


def notify_icon_change(path=None):
    """Explorer'ı kapatmadan simge değişikliğini anında bildirir."""
    try:
        s32 = ctypes.windll.shell32
        if path:
            s32.SHChangeNotify(_SHCNE_UPDATEITEM, _SHCNF_PATHW, path, None)
        s32.SHChangeNotify(_SHCNE_ASSOCCHANGED, _SHCNF_IDLIST, None, None)
    except Exception:
        pass


def set_item_icon(item_path, icon_source, icon_index=0, notify=True):
    """Bir .lnk veya klasörün simgesini değiştirir; resimse otomatik .ico üretir. → kullanılan .ico yolu."""
    item_path = os.path.abspath(item_path)
    icon_source = os.path.abspath(icon_source)
    ext = os.path.splitext(icon_source)[1].lower()
    if ext in IMAGE_EXTS:
        ico_path = image_to_ico(icon_source)
        icon_index = 0
    elif ext in ICON_EXTS:
        ico_path = icon_source
    else:
        raise ValueError(f"Desteklenmeyen simge biçimi: {ext}")

    if os.path.isdir(item_path):
        old_p, old_i = read_folder_icon(item_path)
        _remember_icon(item_path, old_p, old_i)
        _write_folder_ini(item_path, ico_path, icon_index)
    elif os.path.isfile(item_path) and item_path.lower().endswith(".lnk"):
        _, old_p, old_i = read_lnk(item_path)
        _remember_icon(item_path, old_p, old_i)
        import win32com.client
        shell = win32com.client.Dispatch("WScript.Shell")
        sc = shell.CreateShortcut(item_path)
        sc.IconLocation = f"{ico_path},{int(icon_index)}"
        sc.Save()
    else:
        raise ValueError("Yalnızca kısayol (.lnk) ve klasörler desteklenir")

    if notify:
        notify_icon_change(item_path)
    return ico_path


def _write_folder_ini(folder, ico_path, icon_index):
    ini = os.path.join(folder, "desktop.ini")
    if os.path.isfile(ini):
        _set_attrs(ini, remove=_FILE_ATTR_HIDDEN | _FILE_ATTR_SYSTEM | _FILE_ATTR_READONLY)
    lines = []
    if os.path.isfile(ini):
        try:
            with open(ini, "r", encoding="utf-8", errors="replace") as f:
                lines = [ln for ln in f.read().splitlines()
                         if not re.match(r"^\s*(IconResource|IconFile|IconIndex)\s*=", ln, re.I)]
        except OSError:
            lines = []
    if not any(ln.strip().lower() == "[.shellclassinfo]" for ln in lines):
        lines.insert(0, "[.ShellClassInfo]")
    if ico_path:
        idx = next(i for i, ln in enumerate(lines) if ln.strip().lower() == "[.shellclassinfo]")
        lines.insert(idx + 1, f"IconResource={ico_path},{int(icon_index)}")
    with open(ini, "w", encoding="utf-8", newline="\r\n") as f:
        f.write("\n".join(lines) + "\n")
    _set_attrs(ini, add=_FILE_ATTR_HIDDEN | _FILE_ATTR_SYSTEM)
    _set_attrs(folder, add=_FILE_ATTR_READONLY)


def restore_item_icon(item_path, notify=True):
    """Kaydedilmiş eski simgeye döndürür."""
    item_path = os.path.abspath(item_path)
    key = item_path.casefold()
    recs = undo_records()
    rec = recs.pop(key, None)
    old_p = (rec or {}).get("icon_path") or ""
    old_i = int((rec or {}).get("icon_index") or 0)

    if os.path.isdir(item_path):
        ini = os.path.join(item_path, "desktop.ini")
        if old_p:
            _write_folder_ini(item_path, old_p, old_i)
        elif os.path.isfile(ini):
            _set_attrs(ini, remove=_FILE_ATTR_HIDDEN | _FILE_ATTR_SYSTEM | _FILE_ATTR_READONLY)
            try:
                os.remove(ini)
            except OSError:
                _write_folder_ini(item_path, "", 0)
            _set_attrs(item_path, remove=_FILE_ATTR_READONLY)
    elif os.path.isfile(item_path) and item_path.lower().endswith(".lnk"):
        import win32com.client
        shell = win32com.client.Dispatch("WScript.Shell")
        sc = shell.CreateShortcut(item_path)
        sc.IconLocation = f"{old_p},{old_i}" if old_p else ",0"
        sc.Save()
    else:
        raise ValueError("Yalnızca kısayol (.lnk) ve klasörler desteklenir")

    if rec is not None:
        _save_undo(recs)
    if notify:
        notify_icon_change(item_path)


def rebuild_icon_cache(hard=False):
    """Windows simge önbelleğini yeniler. hard=True: Explorer'ı durdurup iconcache_*.db dosyalarını siler."""
    notify_icon_change()
    ie4 = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "ie4uinit.exe")
    if os.path.isfile(ie4):
        subprocess.run([ie4, "-show"], capture_output=True, creationflags=0x08000000)
    if not hard:
        return {"ok": True, "removed": 0}
    removed = 0
    subprocess.run(["taskkill.exe", "/F", "/IM", "explorer.exe"], capture_output=True, creationflags=0x08000000)
    cache_dir = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Explorer")
    for pat in ("iconcache_*.db", "thumbcache_*.db"):
        for p in glob.glob(os.path.join(cache_dir, pat)):
            try:
                os.remove(p)
                removed += 1
            except OSError:
                pass
    subprocess.Popen(["explorer.exe"], close_fds=True)
    return {"ok": True, "removed": removed}


def open_god_mode():
    """Windows'un gizli 'Tüm Ayarlar' (God Mode) penceresini açar."""
    subprocess.Popen(["explorer.exe", "shell:::{ED7BA470-8E54-465E-825C-99712043E01C}"], close_fds=True)
