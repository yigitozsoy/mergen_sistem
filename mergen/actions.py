"""Sayfaların paylaştığı küçük işlemler: klasör aç, kayıt defterinde göster, çevrimiçi ara, onay kutusu ve
tek seferlik yönetici izniyle (UAC) komut çalıştırma.

Not: 5. aşamada yükseltilmiş mergen-helper gelince yönetici isteyen yazmalar oradan geçecek; o zamana kadar her
işlem kendi UAC penceresini açar (yalnızca bilinen komutlar: sc/PowerShell servis komutları, reg add, schtasks)."""
import ctypes
import os
import subprocess
from ctypes import wintypes
from urllib.parse import quote

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QDesktopServices, QGuiApplication
from PyQt6.QtWidgets import QMessageBox

from .config import log_error
from .i18n import t

SEE_MASK_NOCLOSEPROCESS = 0x40
SEE_MASK_NOASYNC = 0x100
ERROR_CANCELLED = 1223


class SHELLEXECUTEINFOW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
                ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                ("dwHotKey", wintypes.DWORD), ("hIcon", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]


def shell_execute(file, params=None, verb="open", show=1, wait=False, timeout_ms=120000):
    """ShellExecuteEx. Dönüş: (başarılı mı, çıkış kodu ya da None). Kullanıcı UAC'ı reddederse (False, "cancelled")."""
    info = SHELLEXECUTEINFOW()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = SEE_MASK_NOCLOSEPROCESS | SEE_MASK_NOASYNC
    info.lpVerb = verb
    info.lpFile = file
    info.lpParameters = params
    info.nShow = show
    k32 = ctypes.windll.kernel32
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(info)):
        err = ctypes.GetLastError()
        return False, "cancelled" if err == ERROR_CANCELLED else err
    code = None
    if info.hProcess:
        if wait:
            k32.WaitForSingleObject(info.hProcess, timeout_ms)
            c = wintypes.DWORD()
            if k32.GetExitCodeProcess(info.hProcess, ctypes.byref(c)):
                code = c.value
        k32.CloseHandle(info.hProcess)
    return True, code


def run_elevated(exe, params, wait=True):
    """Gizli pencerede, yönetici izniyle (UAC sorulur). Dönüş: (başarılı mı, çıkış kodu / hata)."""
    return shell_execute(exe, params, verb="runas", show=0, wait=wait)


def helper_or_elevated(req, fallback):
    """Önce yükseltilmiş mergen-helper'ın tipli komutu (UAC'sız, görev varsa), yoksa fallback() (tek seferlik UAC).
    Dönüş run_elevated ile aynı biçim: (başarılı mı, açıklama)."""
    try:
        from .helper_client import command
        r = command(req)
    except Exception as e:
        log_error(f"helper command {req.get('cmd')}: {e!r}")
        r = None
    if r is None:
        return fallback()
    return bool(r["ok"]), r.get("error") or 0


def powershell_elevated(command):
    ps = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), r"System32\WindowsPowerShell\v1.0\powershell.exe")
    return run_elevated(ps, f'-NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "{command}"')


def ps_quote(s):
    """PowerShell tek tırnaklı dize."""
    return "'" + str(s).replace("'", "''") + "'"


def open_folder(path, select=True):
    """Dosyaysa (ya da select) Gezgin'de seçili gösterir, klasörse açar."""
    if not path:
        return False
    p = os.path.normpath(os.path.expandvars(str(path).strip().strip('"')))
    if os.path.isfile(p) and select:
        subprocess.Popen(["explorer.exe", "/select,", p])
        return True
    if os.path.isdir(p):
        subprocess.Popen(["explorer.exe", p])
        return True
    parent = os.path.dirname(p)
    if parent and os.path.isdir(parent):
        subprocess.Popen(["explorer.exe", parent])
        return True
    return False


def show_in_regedit(path):
    """Kayıt Defteri Düzenleyicisi'ni verilen anahtarda açar (regedit'in kendi LastKey ayarı + /m yeni pencere).
    regedit yönetici ister; UAC'ı Windows sorar."""
    import winreg
    path = str(path)
    for short, long_ in (("HKLM\\", "HKEY_LOCAL_MACHINE\\"), ("HKCU\\", "HKEY_CURRENT_USER\\")):
        if path.upper().startswith(short):
            path = long_ + path[len(short):]
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER,
                              r"Software\Microsoft\Windows\CurrentVersion\Applets\Regedit") as k:
            try:        # kök adı Windows diline göre değişir ("Bilgisayar" / "Computer"): var olandan al
                root = str(winreg.QueryValueEx(k, "LastKey")[0]).split("\\", 1)[0] or "Computer"
            except OSError:
                root = "Computer"
            if root.upper().startswith("HKEY_"):
                root = "Computer"
            winreg.SetValueEx(k, "LastKey", 0, winreg.REG_SZ, root + "\\" + path)
        return shell_execute("regedit.exe", "/m")[0]
    except OSError as e:
        log_error(f"regedit: {e!r}")
        return False


def default_browser_command(scheme="https"):
    r"""Kullanıcının seçtiği varsayılan tarayıcının komut satırı ("…chrome.exe" --single-argument %1) ya da None.
    AssocQueryStringW, Ayarlar › Varsayılan uygulamalar'daki seçimi (UserChoice) çözer; HKCR\https\shell\open
    anahtarı ise çoğu sistemde hâlâ Edge'i gösterir — ona doğrudan bakan araçlar bu yüzden Edge açar."""
    try:
        n = wintypes.DWORD(2048)
        buf = ctypes.create_unicode_buffer(2048)
        # ASSOCF_NOTRUNCATE | ASSOCF_INIT_IGNOREUNKNOWN = 0x20 | 0x400; ASSOCSTR_COMMAND = 1
        if ctypes.windll.shlwapi.AssocQueryStringW(0x420, 1, scheme, "open", buf, ctypes.byref(n)) == 0:
            return buf.value or None
    except OSError:
        pass
    return None


def _split_command(cmd, url):
    """Ayrıştırılmış komut satırı ve URL → argv. %1 / %L yoksa URL sona eklenir."""
    import shlex
    try:
        argv = shlex.split(cmd, posix=False)
    except ValueError:
        return None
    argv = [a.strip('"') for a in argv]
    if not argv or not os.path.isfile(argv[0]):
        return None
    out, used = [argv[0]], False
    for a in argv[1:]:
        if a in ("%1", "%l", "%L", "%*"):
            if not used:
                out.append(url)
                used = True
        elif "%1" in a:
            out.append(a.replace("%1", url))
            used = True
        else:
            out.append(a)
    if not used:
        out.append(url)
    return out


def open_url(url):
    """Web bağlantısını kullanıcının varsayılan tarayıcısında açar (Edge'e zorlamaz); ms-settings:, mailto: gibi
    diğer şemalar Windows'a bırakılır. Hiçbir şey indirilmez. Dönüş: açıldı mı."""
    url = str(url or "").strip()
    if not url:
        return False
    scheme = url.split(":", 1)[0].lower()
    if scheme in ("http", "https"):
        cmd = default_browser_command(scheme)
        argv = _split_command(cmd, url) if cmd else None
        if argv:
            try:
                subprocess.Popen(argv, close_fds=True, creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
                return True
            except OSError as e:
                log_error(f"open_url {argv[0]}: {e!r}")
    try:
        return bool(QDesktopServices.openUrl(QUrl(url)))
    except Exception as e:
        log_error(f"open_url: {e!r}")
        return False


def search_online(text):
    """Genel web araması varsayılan tarayıcıda (Bing yerine Google: Bing bağlantıları Edge'e yönlendirmeye eğilimli)."""
    return open_url("https://www.google.com/search?q=" + quote(str(text)))


def copy(text):
    QGuiApplication.clipboard().setText(str(text or ""))


def confirm(parent, title, text, ok_text, destructive=True, details=None):
    box = QMessageBox(QMessageBox.Icon.Warning if destructive else QMessageBox.Icon.Question, title, text,
                      parent=parent)
    if details:
        box.setDetailedText(details)
    ok = box.addButton(ok_text, QMessageBox.ButtonRole.DestructiveRole if destructive
                       else QMessageBox.ButtonRole.AcceptRole)
    box.addButton(t("cancel"), QMessageBox.ButtonRole.RejectRole)
    box.exec()
    return box.clickedButton() is ok


def report(parent, ok, code=None):
    """run_elevated sonucunu kullanıcıya bildirir (başarıda sessiz)."""
    if ok and not code:
        return True
    if code == "cancelled":
        QMessageBox.information(parent, "mergen", t("uac_cancelled"))
    else:
        QMessageBox.warning(parent, "mergen", t("action_failed", code=code))
    return False
