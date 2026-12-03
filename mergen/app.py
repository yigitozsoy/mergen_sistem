"""Giriş: tek örnek (ikinci açılış var olan pencereyi öne getirir), hata günlüğü, tema."""
import ctypes
import os
import sys
import traceback

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import QApplication

from .config import log_error

SERVER_NAME = "mergen-" + (os.environ.get("USERNAME") or "user")
AUMID = "tamga.mergen"


def _excepthook(etype, value, tb):
    log_error("".join(traceback.format_exception(etype, value, tb)))
    sys.__excepthook__(etype, value, tb)


def selfcheck():
    """Paket denetimi (build.ps1): tüm modüller içe aktarılır, varlıklar, dil dosyaları ve yardımcı bulunur.
    Pencere açmaz, sisteme yazmaz. 0 = tamam; hata error.log'a."""
    import importlib
    import json
    import pkgutil
    from . import config
    try:
        import mergen
        for m in pkgutil.walk_packages(mergen.__path__, "mergen."):
            importlib.import_module(m.name)
        importlib.import_module("PyQt6.QtMultimedia")         # Cihazlar: ses / kamera denemesi
        importlib.import_module("PyQt6.QtMultimediaWidgets")
        for f in ("logo.ico", "logo.png"):
            if not os.path.isfile(config.asset(f)):
                raise FileNotFoundError(f)
        for lang in ("tr", "en"):
            json.load(open(os.path.join(config.BASE_DIR, "locales", lang + ".json"), encoding="utf-8"))
        from .helper_client import helper_path
        if getattr(sys, "frozen", False) and not helper_path():
            raise FileNotFoundError("helper\\mergen-helper.exe")
        return 0
    except Exception:
        log_error("selfcheck:\n" + traceback.format_exc())
        return 1


def _send(msg):
    sock = QLocalSocket()
    sock.connectToServer(SERVER_NAME)
    if sock.waitForConnected(300):
        sock.write(msg + b"\n")
        sock.flush()
        sock.waitForBytesWritten(300)
        sock.disconnectFromServer()
        return True
    return False


def _already_running(page=None):
    return _send(b"page:" + page.encode() if page else b"show")


def send_page(page=None):
    """Komut satırı: çalışan mergen'i öne getirir (ve sekmeye geçirir). mergen kapalıysa False."""
    from PyQt6.QtCore import QCoreApplication
    if QCoreApplication.instance() is None:
        send_page.app = QCoreApplication([])
    return _already_running(page)


def _attach_console():
    """Pencereli (PyInstaller) exe'de komut satırı çıktısı: çağıran konsola bağlan (yönlendirilmişse dokunma)."""
    if getattr(sys, "frozen", False) and ctypes.windll.kernel32.AttachConsole(-1):
        for name, mode in (("stdout", "w"), ("stderr", "w"), ("stdin", "r")):
            if getattr(sys, name) is None:
                try:
                    setattr(sys, name, open("CONOUT$" if mode == "w" else "CONIN$", mode, encoding="utf-8"))
                except OSError:
                    pass


def _bring_to_front(win):
    if win.isMinimized():
        win.showNormal()
    win.show()
    win.raise_()
    win.activateWindow()


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    sys.excepthook = _excepthook
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(AUMID)
    except Exception:
        pass
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    if "--selfcheck" in argv:
        return selfcheck()
    if len(argv) > 1 and argv[1] == "--cli":          # mergen.exe --cli <komut> … (python -m mergen.cli ile aynı)
        _attach_console()
        from .cli import main as cli_main
        return cli_main(argv[2:])
    if len(argv) > 1 and argv[1] == "--mcp":          # MCP sunucusu (stdio)
        from .mcp import main as mcp_main
        return mcp_main()
    page = next((a.split("=", 1)[1] for a in argv if a.startswith("--page=")), None)
    app = QApplication(argv)
    app.setApplicationName("mergen")
    if "--quit" in argv:              # kurulum / kaldırma: çalışan mergen'i kapat
        _send(b"quit")
        return 0
    if _already_running(page):
        return 0

    QLocalServer.removeServer(SERVER_NAME)
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    server.listen(SERVER_NAME)

    from . import tamga_sync
    from .config import prefs
    from .theme import theme
    theme.apply()
    tamga_sync.install(prefs, theme)

    from .window import MainWindow
    win = MainWindow()
    if page and page in [c.key for c in win.page_classes]:
        win.show_page(page)
    from . import tray
    ctl = tray.install(app, win, force_tray="--tray" in argv)   # --tray: pencere gizli, tepsi simgesi görünür
    if "--tray" not in argv:
        if prefs.get("window_maximized"):
            win.showMaximized()
        else:
            win.show()

    def on_conn():
        s = server.nextPendingConnection()
        if s is None:
            return

        def on_read():
            data = bytes(s.readAll())
            if b"quit" in data:
                win.close()
                app.quit()
            elif data.startswith(b"page:"):
                key = data[5:].strip().decode("utf-8", "ignore")
                if key in [c.key for c in win.page_classes]:
                    win.show_page(key)
                _bring_to_front(win)
            elif b"show" in data:
                _bring_to_front(win)
        s.readyRead.connect(on_read)
    server.newConnection.connect(on_conn)
    from . import sensor_service
    from .monitor import monitor
    if prefs.get("sensors_alert") or prefs.get("sensors_csv"):     # sekme açılmasa da uyarı / CSV çalışsın
        sensor_service.service()

    def health_daily():               # pil / disk sağlığı günlük geçmişi (günde bir, arka planda)
        import threading
        from .pages.health import record_daily
        threading.Thread(target=record_daily, name="mergen-health", daemon=True).start()
        from .collect.changes import daily
        threading.Thread(target=daily, name="mergen-changes", daemon=True).start()
    QTimer.singleShot(90_000, health_daily)

    from . import rules
    rules.start_if_enabled()          # kural motoru yalnızca açıksa (varsayılan kapalı)
    from . import netwatch
    netwatch.start_if_enabled()       # kopma kaydı yalnızca açıksa (varsayılan kapalı)

    from .vendors import fanguard
    fanguard.restore_stale()          # önceki oturum çöktüyse fan otomatik dışında kalmış olabilir
    from .vendors import fancurve
    QTimer.singleShot(8000, fancurve.resume_if_enabled)   # yazılım fan eğrisi açıksa sürer (varsayılan kapalı)

    def on_quit():
        fc = fancurve.controller(create=False)
        if fc is not None:
            fc.pause()                # eğri tercihte açık kalır; fanı aşağıda güvenlik ağı otomatiğe döndürür
        g = fanguard.guard(create=False)
        if g is not None:
            g.restore()               # mergen'in ayarladığı fan kipi uygulamayla birlikte biter
        ctl.stop()
        monitor().stop()
        if sensor_service._service is not None:
            sensor_service._service.stop()
    app.aboutToQuit.connect(on_quit)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
