"""Fan güvenlik ağı (üreticiden bağımsız; şu an Clevo).

- Fanı otomatik dışı bir kipe yalnızca bu modül geçirir (Güç sekmesi onaydan sonra `guard().apply(...)` çağırır).
- Otomatik dışı kip etkinken tercihte `fan_override` işareti tutulur. Uygulama kapanırken (aboutToQuit) fan otomatiğe
  döndürülür; uygulama çöker / sonlandırılırsa işaret kalır ve bir sonraki açılışta `restore_stale()` otomatiğe döndürür.
- Özel kip (otomatik + ofset) etkinken saniyede bir EC sıcaklıkları okunur: CPU ya da GPU `LIMIT_C`'yi
  `HOLD_READS` ardışık okumada aşarsa otomatik kipe dönülür ve bildirim gösterilir. ("En yüksek" kipte fan zaten tam
  hızda; ağ orada da izler ama otomatiğe düşürmez — düşürmek fanı yavaşlatırdı.)
- Okuma / yazma arka plan iş parçacığında; testte `guard()` yerine sahte üretici verilen `FanGuard(vendor)` kullanılır.
"""
import threading
import time

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from ..config import log_error, prefs

LIMIT_C = 90
HOLD_READS = 3
POLL_MS = 1000


def hot(data, limit=LIMIT_C):
    """vendor.read() verisinde sınırı aşan en yüksek sıcaklık ya da None."""
    temps = [f.get("temp") for f in (data or {}).get("fans", []) if f.get("temp")]
    m = max(temps) if temps else None
    return m if m is not None and m >= limit else None


class FanGuard(QObject):
    changed = pyqtSignal()               # kip değişti (arayüz tazelensin)
    tripped = pyqtSignal(float)          # güvenlik ağı otomatiğe döndürdü (sıcaklık)
    _read_done = pyqtSignal(object)

    def __init__(self, vendor):
        super().__init__()
        self.vendor = vendor
        self.mode, self.offset = 0, 0
        self._hot_reads = 0
        self._busy = False
        self._lock = threading.Lock()
        self.timer = QTimer(self)
        self.timer.setInterval(POLL_MS)
        self.timer.timeout.connect(self._poll)
        self._read_done.connect(self._on_read)
        self.tripped.connect(self._notify)

    @property
    def active(self):
        return self.mode != 0 or self.offset != 0

    # ---- yazma
    def apply(self, mode, offset=0):
        """Onaydan SONRA çağrılır. Hata olursa istisna yükseltir (arayüz bildirir); işaret yazmadan önce konur ki yazma
        yarıda kalırsa bile bir sonraki açılış otomatiğe döndürsün."""
        mode, offset = int(mode), int(offset or 0)
        if mode == 1:
            offset = 0
        override = mode != 0 or offset != 0
        if override:
            prefs.set("fan_override", {"vendor": self.vendor.name, "mode": mode, "offset": offset, "t": time.time()})
        with self._lock:
            self.vendor.set_fan(mode, offset)
        self.mode, self.offset = mode, offset
        self._hot_reads = 0
        if override:
            self.timer.start()
        else:
            self.timer.stop()
            prefs.set("fan_override", None)
        self.changed.emit()

    def restore(self):
        """Otomatiğe dön (kapanışta, güvenlik ağında). Hataları yalnızca günlüğe yazar."""
        if not self.active and not prefs.get("fan_override"):
            return False
        try:
            with self._lock:
                self.vendor.set_fan(0, 0)
            self.mode = self.offset = 0
            self.timer.stop()
            prefs.set("fan_override", None)
            self.changed.emit()
            return True
        except Exception as e:
            log_error(f"fan restore: {e!r}")
            return False

    # ---- izleme
    def _poll(self):
        if self._busy:
            return
        self._busy = True

        def work():
            try:
                d = self.vendor.read()
            except Exception as e:
                log_error(f"fan guard read: {e!r}")
                d = None
            self._read_done.emit(d)
        threading.Thread(target=work, daemon=True, name="mergen-fanguard").start()

    def _on_read(self, d):
        self._busy = False
        self.check(d)

    def check(self, d):
        """Bir okuma turu; True = güvenlik ağı tetiklendi."""
        if not self.active or self.mode == 1:
            self._hot_reads = 0
            return False
        h = hot(d)
        self._hot_reads = self._hot_reads + 1 if h is not None else 0
        if self._hot_reads >= HOLD_READS:
            self._hot_reads = 0
            if self.restore():
                self.tripped.emit(float(h))
                return True
        return False

    def _notify(self, temp):
        try:
            from PyQt6.QtGui import QIcon
            from PyQt6.QtWidgets import QApplication, QSystemTrayIcon
            from ..config import asset
            from ..i18n import t
            if QApplication.instance() is None or not QSystemTrayIcon.isSystemTrayAvailable():
                return
            tray = getattr(self, "_tray", None) or QSystemTrayIcon(QIcon(asset("logo.ico")))
            self._tray = tray
            tray.show()
            tray.showMessage("mergen", t("fan_guard_tripped", v=f"{temp:.0f}", limit=LIMIT_C),
                             QSystemTrayIcon.MessageIcon.Warning, 10000)
        except Exception as e:
            log_error(f"fan guard notify: {e!r}")


_guard = None


def guard(create=True):
    """Bu bilgisayarın üretici modülü için tek güvenlik ağı (yoksa None)."""
    global _guard
    if _guard is None and create:
        from . import detect_any
        v = detect_any()
        if v is None or not hasattr(v, "fan_plan"):
            return None
        _guard = FanGuard(v)
    return _guard


def restore_stale():
    """Açılışta: önceki oturum fanı otomatik dışında bırakıp kapanamadıysa (çökme / sonlandırma) otomatiğe döndür.
    Arka planda çalışır; arayüzü bekletmez."""
    st = prefs.get("fan_override")
    if not st:
        return False

    def work():
        try:
            from . import detect_any
            v = detect_any()
            if v is not None and hasattr(v, "fan_plan"):
                v.set_fan(0, 0)
            prefs.set("fan_override", None)
        except Exception as e:
            log_error(f"fan restore at start: {e!r}")
    threading.Thread(target=work, daemon=True, name="mergen-fanrestore").start()
    return True
