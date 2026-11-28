"""Sağ tık menüsü düzenleyici (mergen'in kendi eklentisi; WinUtil'de yalnızca klasik menü anahtarı var).

- Windows 11 klasik / yeni menü: HKCU\\Software\\Classes\\CLSID\\{86ca1aa0-…}\\InprocServer32 boş varsayılan değer.
- Komutlar (HKCR\\<konum>\\shell\\<ad>): silinmez, "LegacyDisable" değeriyle gizlenir (geri açınca değer silinir).
- Kabuk eklentileri (shellex\\ContextMenuHandlers) ve Windows 11 paketli öğeleri: CLSID "Shell Extensions\\Blocked"
  listesine yazılır (HKCU: yönetici istemez). Geri açınca liste girdisi silinir.

HKCU değişiklikleri doğrudan yazılır; HKLM'deki komutlar engine.execute ile tek UAC'lı yükseltilmiş adımda.
Değişiklikler Explorer yeniden başlayınca görünür."""
import ctypes
import re
import winreg

from . import engine

CLASSIC_KEY = r"Software\Classes\CLSID\{86ca1aa0-34aa-4e8b-a509-50c905bae2a2}"
BLOCKED_KEY = r"Software\Microsoft\Windows\CurrentVersion\Shell Extensions\Blocked"
CLASSES = r"Software\Classes"

# (konum, etiket anahtarı)
LOCATIONS = [
    ("*", "ctx_loc_files"), ("AllFilesystemObjects", "ctx_loc_all"), ("Directory", "ctx_loc_folders"),
    ("Folder", "ctx_loc_folders"), ("Directory\\Background", "ctx_loc_background"),
    ("DesktopBackground", "ctx_loc_desktop"), ("Drive", "ctx_loc_drives"),
]

# Windows 11'in paketli / yerleşik öğeleri (kayıt defterinde komut olarak görünmez; Blocked ile gizlenir)
KNOWN = [
    ("{9F156763-7844-4DC4-B2B1-901F640F5155}", "Terminal'de aç / Open in Terminal"),
    ("{CB3B0003-8088-4EDE-8769-8B354AB2FF8C}", "Copilot'a sor / Ask Copilot"),
    ("{7AD84985-87B4-4a16-BE58-8B72A5B390F7}", "Cihaza yayınla / Cast to Device"),
    ("{e2bf9676-5f8f-435c-97eb-11607a5bedf7}", "Paylaş / Share"),
    ("{f81e9010-6ea4-11ce-a7ff-00aa003ca9f6}", "Erişim izni ver / Give access to"),
    ("{596AB062-B4D2-4215-9F74-E9109B0A8153}", "Önceki sürümleri geri yükle / Restore previous versions"),
    ("{3dad6c5d-2167-4cae-9914-f99e41c12cfa}", "Kitaplığa ekle / Include in library"),
    ("{BFE0E2A4-C70C-4AD7-AC3D-10D1ECEBB5B4}", "Fotoğraflar ile düzenle / Edit with Photos"),
    ("{8AB635F8-9A67-4698-AB99-784AD929F7B8}", "Clipchamp ile düzenle / Edit with Clipchamp"),
]

_shlwapi = ctypes.WinDLL("shlwapi")


def _indirect(s):
    if not s or not s.startswith("@"):
        return s
    buf = ctypes.create_unicode_buffer(512)
    if _shlwapi.SHLoadIndirectString(ctypes.c_wchar_p(s), buf, 512, None) == 0 and buf.value:
        return buf.value
    return None


def _clean(label):
    return re.sub(r"&(?!&)", "", label or "").replace("&&", "&").strip() or None


def _open(root, path):
    try:
        return winreg.OpenKey(root, path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY)
    except OSError:
        return None


def _subkeys(k):
    i = 0
    while True:
        try:
            yield winreg.EnumKey(k, i)
        except OSError:
            return
        i += 1


def _val(k, name):
    try:
        return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def _has(k, name):
    try:
        winreg.QueryValueEx(k, name)
        return True
    except OSError:
        return False


def _hives():
    return [("HKCU", winreg.HKEY_CURRENT_USER), ("HKLM", winreg.HKEY_LOCAL_MACHINE)]


def blocked():
    """{CLSID (büyük harf): "HKCU" / "HKLM"}"""
    out = {}
    for hv, root in reversed(_hives()):
        k = _open(root, BLOCKED_KEY)
        if not k:
            continue
        with k:
            i = 0
            while True:
                try:
                    name = winreg.EnumValue(k, i)[0]
                except OSError:
                    break
                out[name.upper()] = hv
                i += 1
    return out


def clsid_name(clsid):
    k = _open(winreg.HKEY_CLASSES_ROOT, "CLSID\\" + clsid)
    if not k:
        return None, None
    with k:
        name = _indirect(_val(k, "LocalizedString")) or _val(k, "")
        dll = None
        s = _open(k, "InprocServer32")
        if s:
            with s:
                dll = _val(s, "")
    return _clean(name), dll


def classic_menu():
    """True = Windows 11'de klasik (tam) menü açık."""
    k = _open(winreg.HKEY_CURRENT_USER, CLASSIC_KEY + "\\InprocServer32")
    if not k:
        return False
    with k:
        return _val(k, "") == ""


def set_classic_menu(on):
    if on:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, CLASSIC_KEY + "\\InprocServer32", 0,
                                winreg.KEY_WRITE | winreg.KEY_WOW64_64KEY) as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "")
    else:
        for sub in (CLASSIC_KEY + "\\InprocServer32", CLASSIC_KEY):
            try:
                winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER, sub, winreg.KEY_WOW64_64KEY)
            except OSError:
                pass


def scan():
    """→ [{id, kind (verb|handler|known), location, label, name, hive, path, command, enabled, extended, admin}]."""
    out = []
    seen = set()
    bl = blocked()
    for loc, loc_key in LOCATIONS:
        for hv, root in _hives():
            # komutlar
            k = _open(root, f"{CLASSES}\\{loc}\\shell")
            if k:
                with k:
                    for verb in list(_subkeys(k)):
                        vk = _open(k, verb)
                        if not vk:
                            continue
                        with vk:
                            label = _clean(_indirect(_val(vk, "MUIVerb")) or _indirect(_val(vk, "")) or verb)
                            cmd = None
                            ck = _open(vk, "command")
                            if ck:
                                with ck:
                                    cmd = _val(ck, "")
                            if cmd is None and _val(vk, "ExplorerCommandHandler") is None and not _has(vk, "SubCommands"):
                                continue
                            key = ("verb", loc, verb.lower())
                            if key in seen:
                                continue
                            seen.add(key)
                            out.append({"id": f"verb:{hv}:{loc}:{verb}", "kind": "verb", "location": loc,
                                        "loc_key": loc_key, "label": label, "name": verb, "hive": hv,
                                        "path": f"{hv}:\\{CLASSES}\\{loc}\\shell\\{verb}", "command": cmd,
                                        "enabled": not _has(vk, "LegacyDisable"), "extended": _has(vk, "Extended"),
                                        "admin": hv == "HKLM"})
            # kabuk eklentileri
            k = _open(root, f"{CLASSES}\\{loc}\\shellex\\ContextMenuHandlers")
            if k:
                with k:
                    for name in list(_subkeys(k)):
                        hk = _open(k, name)
                        if not hk:
                            continue
                        with hk:
                            clsid = _val(hk, "") or name
                        if not re.fullmatch(r"\{[0-9A-Fa-f-]{36}\}", clsid or ""):
                            continue
                        key = ("handler", clsid.upper())
                        if key in seen:
                            continue
                        seen.add(key)
                        cname, dll = clsid_name(clsid)
                        out.append({"id": "clsid:" + clsid.upper(), "kind": "handler", "location": loc,
                                    "loc_key": loc_key, "label": _clean(name.lstrip(" ")) if not name.startswith("{")
                                    else (cname or clsid), "name": cname or name, "hive": hv, "clsid": clsid,
                                    "command": dll, "enabled": clsid.upper() not in bl,
                                    "admin": bl.get(clsid.upper()) == "HKLM"})
    from ..i18n import is_tr
    for clsid, label in KNOWN:
        if ("handler", clsid.upper()) in seen:
            continue
        label = label.split(" / ")[0 if is_tr() else 1]
        out.append({"id": "clsid:" + clsid.upper(), "kind": "known", "location": "*", "loc_key": "ctx_loc_win11",
                    "label": label, "name": label, "hive": "HKCU", "clsid": clsid, "command": None,
                    "enabled": clsid.upper() not in bl, "admin": bl.get(clsid.upper()) == "HKLM"})
    return out


def steps_for(item, enable):
    """Öğeyi aç/kapat adımları (engine.Step). Kapatmak hiçbir şeyi silmez."""
    if item["kind"] == "verb":
        return [engine.Step("ctx", "reg", item["hive"] == "HKLM" and not engine.redirect, path=item["path"],
                            name="LegacyDisable", type="String", old=None if enable is False else "",
                            new=engine.REMOVE if enable else "", old_type="String")]
    clsid = item["clsid"]
    if enable:
        hv = blocked().get(clsid.upper(), "HKCU")
        return [engine.Step("ctx", "reg", hv == "HKLM" and not engine.redirect, path=f"{hv}:\\{BLOCKED_KEY}",
                            name=clsid, type="String", old=item["label"], new=engine.REMOVE, old_type="String")]
    return [engine.Step("ctx", "reg", False, path=f"HKCU:\\{BLOCKED_KEY}", name=clsid, type="String", old=None,
                        new=item["label"] or "", old_type="String")]


def set_enabled(items_states):
    """items_states: [(öğe, açık mı)] → engine.execute sonucu."""
    steps = [s for it, on in items_states for s in steps_for(it, on)]
    return engine.execute(steps)


def restart_explorer():
    engine.refresh_explorer("restart")
