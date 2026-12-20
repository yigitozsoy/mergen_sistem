"""OneDrive: klasörleri OneDrive'dan geri alma (Known Folder Move'u geri çevirme) ve kaldırmadan önceki denetimler.

Akış (CLAUDE.md bölüm 3, Sekme 7):
1. Klasörleri geri al: Masaüstü / Belgeler / Resimler … `%USERPROFILE%\\OneDrive\\…` yerine `%USERPROFILE%\\…`.
   Sıra: tara (yalnızca-çevrimiçi dosya varsa DUR ve listele) → kopyala (aynısı varsa atla, farklısı varsa DUR) →
   her dosyayı doğrula (boyut + değiştirilme zamanı) → kayıt defteri (User Shell Folders + Shell Folders; eski
   değerler `onedrive-undo.json`'a) → isteğe bağlı: kaynak dosyaları Geri Dönüşüm Kutusu'na (OneDrive klasöründe
   silmek buluttan da siler; varsayılan KAPALI). Asla önce silinmez.
2. OneDrive'ı kaldır: yalnızca hiçbir bilinen klasör OneDrive'da değilken ve OneDrive kökünde yalnızca-çevrimiçi
   dosya yokken (`removal_check`). Kaldırmanın kendisi WinUtil'in RemoveOnedrive betiği (engine üzerinden, önizlemeli).

Test: `Ctx(base=r"Software\\mergen-test\\Explorer", profile=<geçici klasör>, roots=[...])` — tüm kayıt defteri
okuma/yazma HKCU altındaki sahte köke gider, dosya işlemleri geçici klasörde kalır. Gerçek sistemde test edilmez.
"""
import ctypes
import json
import os
import shutil
import subprocess
import time
import winreg

from ..config import DATA_DIR, log_error

SHELL = r"Software\Microsoft\Windows\CurrentVersion\Explorer"
# (anahtar, User Shell Folders değer adı, %USERPROFILE% altındaki yerel klasör)
FOLDERS = [
    ("desktop", "Desktop", "Desktop"),
    ("documents", "Personal", "Documents"),
    ("pictures", "My Pictures", "Pictures"),
    ("music", "My Music", "Music"),
    ("videos", "My Video", "Videos"),
    ("downloads", "{374DE290-123F-4565-9164-39C4925E467B}", "Downloads"),
]
# Belgeler'in ikinci kimliği: Windows bazen {F42EE2D3-…} ve {24D89E24-…} değerlerini de tutar; aynı yola güncellenir.
ALIASES = {"Personal": ["{F42EE2D3-909F-4907-8871-4C22FC0BF756}", "{24D89E24-2F19-4534-9DDE-6A6671FBB8FE}"],
           "My Pictures": ["{0DDD015D-B06C-45D5-8C4C-F59713854639}"],
           "Desktop": ["{754AC886-DF64-4CBA-86B5-F7FBF4FBCEF5}"],
           "{374DE290-123F-4565-9164-39C4925E467B}": ["{7D83EE9B-2244-4E70-B1F5-5393042AF1E4}"]}
FILE_ATTRIBUTE_OFFLINE = 0x1000
FILE_ATTRIBUTE_RECALL_ON_OPEN = 0x40000
FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x400000
FILE_ATTRIBUTE_REPARSE_POINT = 0x400
ONLINE_ONLY = FILE_ATTRIBUTE_OFFLINE | FILE_ATTRIBUTE_RECALL_ON_OPEN | FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS
LIST_MAX = 200


class Ctx:
    def __init__(self, base=SHELL, profile=None, roots=None, undo_path=None, test=False):
        self.base = base
        self.profile = profile or os.environ.get("USERPROFILE") or os.path.expanduser("~")
        self.display_roots = list(roots if roots is not None else onedrive_roots())
        self.roots = [os.path.normcase(os.path.abspath(r)) for r in self.display_roots]
        self.undo_path = undo_path or os.path.join(DATA_DIR, "onedrive-undo.json")
        self.test = test or base != SHELL

    def expand(self, raw):
        s = str(raw or "")
        for var in ("%USERPROFILE%", "%userprofile%"):
            s = s.replace(var, self.profile)
        return os.path.normpath(os.path.expandvars(s)) if s else ""

    def in_onedrive(self, path):
        p = os.path.normcase(os.path.abspath(path)) if path else ""
        return bool(p) and any(p == r or p.startswith(r + os.sep) for r in self.roots)


def onedrive_roots():
    """Bu kullanıcının OneDrive kök klasörleri (kişisel + iş), var olanlar."""
    out = []
    for var in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        v = os.environ.get(var)
        if v:
            out.append(v)
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\OneDrive\Accounts") as k:
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(k, i)
                except OSError:
                    break
                i += 1
                try:
                    with winreg.OpenKey(k, sub) as a:
                        out.append(winreg.QueryValueEx(a, "UserFolder")[0])
                except OSError:
                    pass
    except OSError:
        pass
    seen, res = set(), []
    for p in out:
        n = os.path.normcase(os.path.abspath(p))
        if n not in seen and os.path.isdir(p):
            seen.add(n)
            res.append(p)
    return res


def _read(ctx, sub, name):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, ctx.base + "\\" + sub) as k:
            return winreg.QueryValueEx(k, name)
    except OSError:
        return None, None


def folders(ctx):
    """Bilinen klasörlerin durumu: [{key, value, raw, path, target, in_onedrive}]."""
    out = []
    for key, value, local in FOLDERS:
        raw, _typ = _read(ctx, "User Shell Folders", value)
        if raw is None:
            continue
        path = ctx.expand(raw)
        out.append({"key": key, "value": value, "raw": raw, "path": path,
                    "target": os.path.join(ctx.profile, local), "target_raw": "%USERPROFILE%\\" + local,
                    "in_onedrive": ctx.in_onedrive(path)})
    return out


def scan(path, cancel=None):
    """Dosyaları açmadan gezer (yalnızca-çevrimiçi dosyalar indirilmez). Bağlantı / bağlama noktası klasörlerine girmez.
    -> {"files", "bytes", "online": [ilk LIST_MAX yol], "online_count", "items": [(göreli yol, boyut, mtime)]}"""
    res = {"files": 0, "bytes": 0, "online": [], "online_count": 0, "items": [], "skipped_links": 0}
    if not path or not os.path.isdir(path):
        return res
    stack = [path]
    while stack:
        if cancel and cancel():
            break
        d = stack.pop()
        try:
            it = os.scandir(d)
        except OSError:
            continue
        with it:
            for e in it:
                try:
                    st = e.stat(follow_symlinks=False)
                except OSError:
                    continue
                attrs = getattr(st, "st_file_attributes", 0)
                if e.is_dir(follow_symlinks=False):
                    if attrs & FILE_ATTRIBUTE_REPARSE_POINT and not attrs & ONLINE_ONLY:
                        res["skipped_links"] += 1
                        continue
                    stack.append(e.path)
                    continue
                rel = os.path.relpath(e.path, path)
                if attrs & ONLINE_ONLY:
                    res["online_count"] += 1
                    if len(res["online"]) < LIST_MAX:
                        res["online"].append(rel)
                    continue
                res["files"] += 1
                res["bytes"] += st.st_size
                res["items"].append((rel, st.st_size, st.st_mtime))
    return res


def _same(a_size, a_mtime, dst):
    try:
        st = os.stat(dst)
    except OSError:
        return None                           # yok
    return st.st_size == a_size and abs(st.st_mtime - a_mtime) <= 2


def plan(ctx, keys):
    """Seçilen klasörler için ön denetim. -> [{key, src, dst, files, bytes, online, online_count, conflicts, skip,
    blocked}] — blocked doluysa o klasör taşınamaz (yalnızca-çevrimiçi dosya, çakışma, hedef = kaynak …)."""
    out = []
    for f in folders(ctx):
        if f["key"] not in keys:
            continue
        item = {"key": f["key"], "value": f["value"], "src": f["path"], "dst": f["target"],
                "dst_raw": f["target_raw"], "conflicts": [], "skip": 0, "blocked": []}
        if not f["in_onedrive"]:
            item["blocked"].append("not_in_onedrive")
        if os.path.normcase(f["path"]) == os.path.normcase(f["target"]):
            item["blocked"].append("same")
        if ctx.in_onedrive(f["target"]):
            item["blocked"].append("target_in_onedrive")
        s = scan(f["path"])
        item.update(files=s["files"], bytes=s["bytes"], online=s["online"], online_count=s["online_count"],
                    items=s["items"])
        if s["online_count"]:
            item["blocked"].append("online_only")
        for rel, size, mtime in s["items"]:
            same = _same(size, mtime, os.path.join(f["target"], rel))
            if same is True:
                item["skip"] += 1
            elif same is False:
                if len(item["conflicts"]) < LIST_MAX:
                    item["conflicts"].append(rel)
        if item["conflicts"]:
            item["blocked"].append("conflicts")
        out.append(item)
    return out


def copy_verify(item, progress=None, cancel=None):
    """Kopyala → doğrula. Kaynağa dokunmaz. -> (başarılı mı, hatalı dosyalar listesi)."""
    src, dst = item["src"], item["dst"]
    os.makedirs(dst, exist_ok=True)
    bad = []
    total = len(item["items"]) or 1
    for n, (rel, size, mtime) in enumerate(item["items"]):
        if cancel and cancel():
            return False, ["cancelled"]
        s, d = os.path.join(src, rel), os.path.join(dst, rel)
        if _same(size, mtime, d) is True:
            continue
        try:
            os.makedirs(os.path.dirname(d), exist_ok=True)
            shutil.copy2(s, d)
        except OSError as e:
            bad.append(f"{rel}: {e.strerror or e}")
        if progress and n % 50 == 0:
            progress(n, total)
    for rel, size, mtime in item["items"]:                      # doğrulama ayrı turda: her dosya hedefte, aynı
        if _same(size, mtime, os.path.join(dst, rel)) is not True:
            bad.append(rel)
    return not bad, bad[:LIST_MAX]


def _load_undo(ctx):
    try:
        with open(ctx.undo_path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save_undo(ctx, d):
    os.makedirs(os.path.dirname(ctx.undo_path), exist_ok=True)
    tmp = ctx.undo_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, ctx.undo_path)


def _names(value):
    return [value] + ALIASES.get(value, [])


def set_folder(ctx, item):
    """Kayıt defterinde klasörü yerel yola çevir; eski değerler önce geri alma dosyasına."""
    undo = _load_undo(ctx)
    for sub in ("User Shell Folders", "Shell Folders"):
        for name in _names(item["value"]):
            old, typ = _read(ctx, sub, name)
            if old is None:
                continue
            undo.setdefault(sub, {}).setdefault(name, [old, typ])     # ilk (asıl) değer korunur
    undo["t"] = time.time()
    _save_undo(ctx, undo)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, ctx.base + "\\User Shell Folders") as k:
        for name in _names(item["value"]):
            if name == item["value"] or _read(ctx, "User Shell Folders", name)[0] is not None:
                winreg.SetValueEx(k, name, 0, winreg.REG_EXPAND_SZ, item["dst_raw"])
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, ctx.base + "\\Shell Folders") as k:
        for name in _names(item["value"]):
            if name == item["value"] or _read(ctx, "Shell Folders", name)[0] is not None:
                winreg.SetValueEx(k, name, 0, winreg.REG_SZ, item["dst"])
    if not ctx.test:
        notify_shell()


def undo_registry(ctx):
    """Geri alma dosyasındaki eski değerleri geri yazar (dosyaları taşımaz). -> geri yazılan değer sayısı."""
    undo = _load_undo(ctx)
    n = 0
    for sub in ("User Shell Folders", "Shell Folders"):
        vals = undo.get(sub) or {}
        if not vals:
            continue
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, ctx.base + "\\" + sub) as k:
            for name, (old, typ) in vals.items():
                winreg.SetValueEx(k, name, 0, typ or winreg.REG_EXPAND_SZ, old)
                n += 1
    if n:
        os.replace(ctx.undo_path, ctx.undo_path + ".applied")
        if not ctx.test:
            notify_shell()
    return n


def has_undo(ctx):
    return bool(_load_undo(ctx).get("User Shell Folders"))


def create_junction(src, dst):
    """Boşalan eski klasörün yerine hedefe yönlenen NTFS Junction (emniyet ağı) oluşturur.
    -> {"ok": bool, "error": str | None, "locks": [süreç adı…]}"""
    if not src or not dst or not os.path.isdir(dst):
        return {"ok": False, "error": "target_missing", "locks": []}
    if os.path.exists(src):
        has_files = any(True for _r, _d, fs in os.walk(src) if fs)
        if has_files:
            return {"ok": False, "error": "source_not_empty", "locks": []}
        try:
            shutil.rmtree(src)
        except OSError as e:
            holders = []
            try:
                from ..collect import locks as _locks
                r = _locks.find(src)
                holders = sorted({x["name"] for x in r.get("rows", []) if x.get("name")})
            except Exception:
                pass
            return {"ok": False, "error": str(e), "locks": holders}
    try:
        p = subprocess.run(["cmd", "/c", "mklink", "/J", src, dst], capture_output=True, text=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=15)
        if p.returncode != 0:
            return {"ok": False, "error": (p.stderr or p.stdout or f"rc={p.returncode}").strip(), "locks": []}
    except OSError as e:
        return {"ok": False, "error": str(e), "locks": []}
    return {"ok": True, "error": None, "locks": []}


def orphan_folders(ctx=None):
    """OneDrive çalışmadığı halde OneDrive altında kalan bilinen klasörler."""
    ctx = ctx or Ctx()
    if onedrive_running():
        return []
    return [f for f in folders(ctx) if f["in_onedrive"]]


def move(ctx, item, remove_source=False, create_junction_link=False, progress=None, cancel=None):
    """Tek klasör: kopyala → doğrula → kayıt defteri → (isteğe bağlı) kaynağı Geri Dönüşüm Kutusu'na → (isteğe bağlı)
    eski yola NTFS Junction emniyet ağı. -> {"ok", "stage", "bad", "junction"}. Bir aşama başarısızsa sonrakiler yapılmaz."""
    if item.get("blocked"):
        return {"ok": False, "stage": "check", "bad": item["blocked"]}
    ok, bad = copy_verify(item, progress, cancel)
    if not ok:
        return {"ok": False, "stage": "copy", "bad": bad}
    try:
        set_folder(ctx, item)
    except OSError as e:
        log_error(f"onedrive set_folder: {e!r}")
        return {"ok": False, "stage": "registry", "bad": [str(e)]}
    if remove_source:
        from ..collect.cleanup import to_recycle_bin
        paths = [os.path.join(item["src"], rel) for rel, _s, _m in item["items"]]
        for i in range(0, len(paths), 200):
            if not to_recycle_bin(paths[i:i + 200]):
                return {"ok": False, "stage": "remove", "bad": ["recycle"]}
    jres = None
    if create_junction_link and remove_source:
        jres = create_junction(item["src"], item["dst"])
    return {"ok": True, "stage": "done", "bad": [], "junction": jres}


def notify_shell():
    """Explorer'a klasör yollarının değiştiğini bildir (oturum kapatıp açmak en sağlamı)."""
    try:
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)    # SHCNE_ASSOCCHANGED
    except Exception:
        pass


def onedrive_running():
    try:
        from ..collect import ntproc
        return any(str(p.get("name") or "").lower() == "onedrive.exe" for p in ntproc.snapshot())
    except Exception:
        return False


def risks(ctx, path):
    """Taşımanın kıracağı şeyler: bu klasörün altındaki git depoları (ilk 3 düzey), çalışan süreçlerin exe'leri,
    Claude Code proje bellek klasörleri (yol adından türetilir). -> {"repos": [...], "procs": [...], "claude": [...]}"""
    out = {"repos": [], "procs": [], "claude": []}
    if not path or not os.path.isdir(path):
        return out
    base_depth = path.rstrip(os.sep).count(os.sep)
    for root, dirs, _files in os.walk(path):
        if ".git" in dirs:
            out["repos"].append(os.path.relpath(root, path))
            dirs[:] = []
            continue
        if root.count(os.sep) - base_depth >= 3:
            dirs[:] = []
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("node_modules", "__pycache__")]
        if len(out["repos"]) >= LIST_MAX:
            break
    try:
        import psutil
        pn = os.path.normcase(path) + os.sep
        for p in psutil.process_iter(["name", "exe"]):
            exe = p.info.get("exe") or ""
            if exe and os.path.normcase(exe).startswith(pn):
                out["procs"].append(p.info.get("name") or exe)
    except Exception:
        pass
    proj = os.path.join(ctx.profile, ".claude", "projects")
    if os.path.isdir(proj):
        enc = "".join(c if c.isalnum() else "-" for c in path)
        out["claude"] = [d for d in os.listdir(proj) if d.lower().startswith(enc.lower())][:LIST_MAX]
    return out


def removal_check(ctx):
    """OneDrive'ı kaldırmadan önce: -> engel listesi (boş = izin var).
    "folders_in_onedrive": [anahtar…], "online_only": [ilk LIST_MAX göreli yol], "online_count"."""
    blockers = {}
    left = [f["key"] for f in folders(ctx) if f["in_onedrive"]]
    if left:
        blockers["folders_in_onedrive"] = left
    online, count = [], 0
    for r in ctx.display_roots:
        s = scan(r)
        count += s["online_count"]
        online += [os.path.join(os.path.basename(r), x) for x in s["online"]]
    if count:
        blockers["online_only"] = online[:LIST_MAX]
        blockers["online_count"] = count
    return blockers
