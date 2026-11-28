"""Yazılım fan eğrisi (varsayılan kapalı).

Clevo'nun "özel eğri" kipi (fan modu 6) belgesiz ve hiç yazılmaz. Bunun yerine yalnızca doğrulanmış yazma kullanılır:
BIOS'un otomatik eğrisine eklenen ofset (`SetDCHU_Data(121, alt 14, 0..255)`, `fanguard.apply(0, ofset)`). mergen
birkaç saniyede bir EC sıcaklıklarını okur, kullanıcının eğrisinin o sıcaklıkta istediği görev oranından otomatik
eğrinin verdiğini çıkarır ve farkı ofset olarak yazar. Sonuç: fan hiçbir zaman otomatiğin ALTINA inmez (eğri yalnızca
hızlandırır), güvenlik ağı (90 °C → otomatik) ve kapanışta / çökmeden sonra otomatiğe dönüş aynen geçerlidir.

Gereksiz yazmayı önlemek için: ofset 5'in katına yuvarlanır, artış hemen, azalış ancak `DOWN_SECS` boyunca daha düşük
istenince yazılır. Tercih: `fan_curve` = {"on": bool, "points": [[°C, %], …]}.
"""
import threading
import time

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from ..config import log_error, prefs

POLL_MS = 3000
DOWN_SECS = 20
STEP = 5
DEFAULT_POINTS = [[40, 0], [60, 35], [75, 60], [85, 100]]
T_MIN, T_MAX = 30, 100


def interp(points, temp):
    """Parçalı doğrusal eğri; ilk noktanın altında ilk değer, sonun üstünde son değer."""
    pts = sorted((float(a), float(b)) for a, b in points or [])
    if not pts or temp is None:
        return None
    if temp <= pts[0][0]:
        return pts[0][1]
    for (t0, d0), (t1, d1) in zip(pts, pts[1:]):
        if temp <= t1:
            return d0 if t1 == t0 else d0 + (d1 - d0) * (temp - t0) / (t1 - t0)
    return pts[-1][1]


def clean_points(points):
    """Doğrula: 2–8 nokta, °C T_MIN..T_MAX artan, % 0..100 azalmayan."""
    out = []
    for p in points or []:
        try:
            c, d = int(round(float(p[0]))), int(round(float(p[1])))
        except (TypeError, ValueError, IndexError):
            continue
        out.append([max(T_MIN, min(T_MAX, c)), max(0, min(100, d))])
    out.sort()
    res = []
    for c, d in out:
        if res and c <= res[-1][0]:
            continue
        if res and d < res[-1][1]:
            d = res[-1][1]
        res.append([c, d])
    return res if 2 <= len(res) <= 8 else [list(p) for p in DEFAULT_POINTS]


def wanted_offset(points, auto_curves, fans):
    """Fan başına (eğri(T) − otomatik(T)); en büyüğü, 0..100, STEP'e yukarı yuvarlanır. Veri yoksa None."""
    best = None
    for i, f in enumerate(fans or []):
        temp = f.get("temp")
        if not temp:
            continue
        want = interp(points, temp)
        auto = interp(auto_curves[i], temp) if i < len(auto_curves or []) and auto_curves[i] else 0.0
        if want is None:
            continue
        diff = want - (auto or 0.0)
        best = diff if best is None else max(best, diff)
    if best is None:
        return None
    best = max(0.0, min(100.0, best))
    return int(min(100, -(-best // STEP) * STEP))


def boosted(auto_curves, add=15):
    """Varsayılan eğri: otomatik eğrilerin en yükseği + `add` % (eğri yoksa DEFAULT_POINTS)."""
    temps = sorted({c for cur in auto_curves or [] for c, _d in cur if T_MIN <= c <= T_MAX})
    if not temps:
        return [list(p) for p in DEFAULT_POINTS]
    pts = [[c, int(min(100, -(-(max(interp(cur, c) for cur in auto_curves if cur) + add) // STEP) * STEP))]
           for c in temps]
    return clean_points(pts)


class Hysteresis:
    """Artış hemen; azalış DOWN_SECS boyunca daha düşük istenirse. step() yazılacak ofseti ya da None döner."""

    def __init__(self, current=0, down_secs=DOWN_SECS):
        self.current = int(current)
        self.down_secs = down_secs
        self._low_since = None

    def step(self, want, now):
        if want is None or want == self.current:
            self._low_since = None
            return None
        if want > self.current:
            self._low_since = None
            self.current = want
            return want
        if self._low_since is None:
            self._low_since = now
            return None
        if now - self._low_since >= self.down_secs:
            self._low_since = None
            self.current = want
            return want
        return None


class CurveController(QObject):
    changed = pyqtSignal()
    _read_done = pyqtSignal(object)

    def __init__(self, guard):
        super().__init__()
        self.guard = guard
        self.vendor = guard.vendor
        self.timer = QTimer(self)
        self.timer.setInterval(POLL_MS)
        self.timer.timeout.connect(self._poll)
        self._read_done.connect(self._on_read)
        self._busy = False
        self.hyst = Hysteresis(0)
        self.last = None                    # {"temps", "want", "offset"} arayüz için
        guard.tripped.connect(self._tripped)

    def config(self):
        c = prefs.get("fan_curve") or {}
        return {"on": bool(c.get("on")), "points": clean_points(c.get("points") or self.default_points())}

    def default_points(self):
        return boosted(((self.vendor.capabilities() or {}).get("curves")) or [])

    @property
    def running(self):
        return self.timer.isActive()

    def start(self, points=None):
        """Onaydan SONRA çağrılır."""
        cfg = self.config()
        if points is not None:
            cfg["points"] = clean_points(points)
        prefs.set("fan_curve", {"on": True, "points": cfg["points"]})
        self.hyst = Hysteresis(self.guard.offset if self.guard.mode == 0 else 0)
        if self.guard.mode == 1:
            self.guard.apply(0, 0)
        self.timer.start()
        self._poll()
        self.changed.emit()

    def stop(self, restore=True):
        self.timer.stop()
        c = prefs.get("fan_curve") or {}
        prefs.set("fan_curve", {"on": False, "points": clean_points(c.get("points") or self.default_points())})
        if restore:
            self.guard.restore()
        self.changed.emit()

    def pause(self):
        """Kapanışta: tercih "açık" kalır (sonraki açılışta sürer), fanı güvenlik ağı otomatiğe döndürür."""
        self.timer.stop()

    def _tripped(self, _temp):
        if self.running:
            self.stop(restore=False)

    def _poll(self):
        if self._busy:
            return
        self._busy = True

        def work():
            try:
                d = self.vendor.read()
            except Exception as e:
                log_error(f"fan curve read: {e!r}")
                d = None
            self._read_done.emit(d)
        threading.Thread(target=work, daemon=True, name="mergen-fancurve").start()

    def _on_read(self, d):
        self._busy = False
        if not self.running or not d:
            return
        curves = (self.vendor.capabilities() or {}).get("curves") or []
        fans = d.get("fans") or []
        want = wanted_offset(self.config()["points"], curves, fans)
        new = self.hyst.step(want, time.time())
        self.last = {"temps": [f.get("temp") for f in fans], "want": want, "offset": self.hyst.current}
        if new is not None and (new != self.guard.offset or self.guard.mode != 0):
            try:
                self.guard.apply(0, new)
            except Exception as e:
                log_error(f"fan curve apply: {e!r}")
                self.stop(restore=True)
                return
        self.changed.emit()


_ctl = None


def controller(create=True):
    global _ctl
    if _ctl is None and create:
        from .fanguard import guard
        g = guard()
        caps = g.vendor.capabilities() or {} if g is not None else {}
        if g is None or not caps.get("curves") or not caps.get("settable_fan_modes"):
            return None
        _ctl = CurveController(g)
    return _ctl


def resume_if_enabled():
    """Açılışta (birkaç saniye sonra): eğri önceki oturumda açıksa sürdür."""
    if not (prefs.get("fan_curve") or {}).get("on"):
        return None
    try:
        c = controller()
        if c is not None:
            c.start()
        return c
    except Exception as e:
        log_error(f"fan curve resume: {e!r}")
        return None
