"""Tepsi simgesinde sıcaklık ve her zaman üstte duran küçük ölçüm penceresi (ikisi de varsayılan kapalı).

- Tepsi (`tray_temp`): simgede işlemci sıcaklığı (yoksa işlemci yükü %), ipucunda CPU / GPU / bellek; menüde
  pencereyi aç, mini pencere, çık. Tepsi açıkken pencereyi kapatmak uygulamayı tepsiye indirir (`tray_close`).
- Mini pencere (`overlay`): çerçevesiz, her zaman üstte, sürüklenir; konumu ve saydamlığı tercihte. Oyun içi kaplama
  değildir (başka sürece hiçbir şey enjekte edilmez), yalnızca üstte duran bir Qt penceresi.

Veri: ortak örnekleyici (`monitor`: CPU / bellek / GPU yükü, PDH) + sensör servisi (sıcaklık, fan). Ekran kartı
sensörü `perf_sensors_gpu` açılmadıkça okunmaz (Optimus'ta harici GPU uyanık kalmasın); Clevo gibi üretici EC'si
varsa GPU sıcaklığı oradan gelir."""
from PyQt6.QtCore import QObject, QRectF, Qt
from PyQt6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPixmap
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget

from .config import asset, prefs
from .i18n import t

_ctl = None


def fmt_temp(v):
    return "—" if v is None else f"{v:.0f} °C"


def tray_pixmap(text, hot=False, size=32):
    """Simge: koyu yuvarlak kare + açık rakam (sıcakken ters renk; kırmızı yok)."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    bg, fg = (QColor("#f2f2f2"), QColor("#111111")) if hot else (QColor("#1c1c1c"), QColor("#f2f2f2"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(bg)
    p.drawRoundedRect(QRectF(0, 0, size, size), size * 0.22, size * 0.22)
    f = QFont("Segoe UI")
    f.setBold(True)
    f.setPixelSize(int(size * (0.62 if len(text) <= 2 else 0.46)))
    p.setFont(f)
    p.setPen(fg)
    p.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, text)
    p.end()
    return pm


def readings(sample, sensors):
    """monitor örneği + sensör iletisi → {"cpu", "ram", "gpu", "cpu_t", "gpu_t", "fan"} (yoksa None)."""
    from .sensor_service import pick
    out = {"cpu": None, "ram": None, "gpu": None, "cpu_t": None, "gpu_t": None, "fan": None}
    if sample:
        out["cpu"] = (sample.get("cpu") or {}).get("util")
        out["ram"] = (sample.get("mem") or {}).get("util")
        gpus = sample.get("gpus") or []
        if gpus:
            out["gpu"] = max(g.get("util") or 0.0 for g in gpus)
    if sensors:
        vals = {}
        for h in sensors.get("hardware", []):
            for s in h.get("sensors", []):
                vals[s["id"]] = s.get("value")
        pk = pick(sensors)
        for sid, lab in pk["temp"]:
            v = vals.get(sid)
            if v is None:
                continue
            key = "cpu_t" if str(lab).upper().startswith("CPU") or "cpu" in sid.lower() else "gpu_t"
            if out[key] is None:
                out[key] = v
        fans = [vals.get(sid) for sid, _l in pk["fan"] if vals.get(sid)]
        rpm = [v for v in fans if v and v > 100]
        if rpm:
            out["fan"] = max(rpm)
    return out


class Overlay(QWidget):
    """Üstte duran küçük ölçüm paneli."""

    ROWS = ("cpu", "gpu", "ram", "fan")

    def __init__(self, ctl):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint |
                         Qt.WindowType.Tool)
        self.ctl = ctl
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle("mergen")
        self.data = {}
        self._drag = None
        self.setWindowOpacity(float(prefs.get("overlay_opacity", 0.9)))
        self.resize(190, 96)
        pos = prefs.get("overlay_pos")
        if isinstance(pos, list) and len(pos) == 2:
            self.move(int(pos[0]), int(pos[1]))
            self._clamp()
        else:
            scr = QApplication.primaryScreen().availableGeometry()
            self.move(scr.right() - self.width() - 24, scr.top() + 24)

    def _clamp(self):
        scr = QApplication.screenAt(self.geometry().center()) or QApplication.primaryScreen()
        g = scr.availableGeometry()
        x = min(max(self.x(), g.left()), g.right() - self.width())
        y = min(max(self.y(), g.top()), g.bottom() - self.height())
        self.move(x, y)

    def lines(self):
        d = self.data
        pct = (lambda v: "—" if v is None else f"{v:.0f} %")
        out = [("CPU", pct(d.get("cpu")) + ("   " + fmt_temp(d.get("cpu_t")) if d.get("cpu_t") is not None else ""))]
        if d.get("gpu") is not None or d.get("gpu_t") is not None:
            out.append(("GPU", pct(d.get("gpu")) + ("   " + fmt_temp(d.get("gpu_t"))
                                                    if d.get("gpu_t") is not None else "")))
        out.append((t("ov_ram"), pct(d.get("ram"))))
        if d.get("fan"):
            out.append((t("ov_fan"), f"{d['fan']:.0f} {t('rpm_short')}"))
        return out

    def set_data(self, d):
        self.data = d
        h = 16 + 20 * len(self.lines())
        if h != self.height():
            self.resize(self.width(), h)
        self.update()

    def paintEvent(self, _e):
        from .theme import qcolor
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(qcolor("input_border"))
        p.setBrush(qcolor("bg"))
        p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 10, 10)
        f = QFont(self.font())
        f.setPixelSize(13)
        p.setFont(f)
        y = 8
        for lab, val in self.lines():
            p.setPen(qcolor("text2"))
            p.drawText(QRectF(12, y, 60, 20), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, lab)
            p.setPen(qcolor("text"))
            p.drawText(QRectF(60, y, self.width() - 72, 20),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, val)
            y += 20

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag = e.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, e):
        if self._drag is not None:
            self._drag = None
            self._clamp()
            prefs.set("overlay_pos", [self.x(), self.y()])

    def mouseDoubleClickEvent(self, _e):
        self.ctl.show_window()

    def contextMenuEvent(self, e):
        m = QMenu(self)
        m.addAction(t("tray_open")).triggered.connect(self.ctl.show_window)
        om = m.addMenu(t("ov_opacity"))
        cur = round(self.windowOpacity(), 2)
        for v in (1.0, 0.9, 0.75, 0.6, 0.45):
            a = om.addAction(f"{v * 100:.0f} %")
            a.setCheckable(True)
            a.setChecked(abs(cur - v) < 0.03)
            a.triggered.connect(lambda _c=False, x=v: self._opacity(x))
        m.addSeparator()
        m.addAction(t("ov_close")).triggered.connect(lambda: self.ctl.set_overlay(False))
        m.exec(e.globalPos())

    def _opacity(self, v):
        prefs.set("overlay_opacity", v)
        self.setWindowOpacity(v)


class TrayController(QObject):
    def __init__(self, app, win, force_tray=False):
        super().__init__()
        self.app, self.win = app, win
        self.force_tray = force_tray
        self.icon = None
        self.overlay = None
        self._sample = None
        self._sensors = None
        self._subscribed = False
        self._last_text = None
        win.installEventFilter(self)
        self.apply()

    # ---- durum
    def tray_on(self):
        return self.force_tray or bool(prefs.get("tray_temp", False))

    def overlay_on(self):
        return bool(prefs.get("overlay", False))

    def apply(self):
        need = self.tray_on() or self.overlay_on()
        if self.tray_on() and self.icon is None:
            self.icon = QSystemTrayIcon(QIcon(asset("logo.ico")), self)
            self.icon.setToolTip("mergen")
            self.icon.activated.connect(self._activated)
            self.icon.setContextMenu(self._menu())
            self.icon.show()
        elif not self.tray_on() and self.icon is not None:
            self.icon.hide()
            self.icon.deleteLater()
            self.icon = None
        if self.overlay_on() and self.overlay is None:
            self.overlay = Overlay(self)
            self.overlay.show()
        elif not self.overlay_on() and self.overlay is not None:
            self.overlay.close()
            self.overlay.deleteLater()
            self.overlay = None
        self.app.setQuitOnLastWindowClosed(not self.tray_on())
        self._subscribe(need)
        self._refresh()

    def _subscribe(self, on):
        from . import sensor_service
        from .monitor import monitor
        if on == self._subscribed:
            return
        self._subscribed = on
        mon, svc = monitor(), sensor_service.service()
        if on:
            mon.sample.connect(self._on_sample)
            svc.updated.connect(self._on_sensors)
            self._sample, self._sensors = mon.last, svc.last
        else:
            for sig, slot in ((mon.sample, self._on_sample), (svc.updated, self._on_sensors)):
                try:
                    sig.disconnect(slot)
                except TypeError:
                    pass
        mon.want("tray", on)
        svc.want("tray", on)

    def set_tray(self, on):
        prefs.set("tray_temp", bool(on))
        self.apply()

    def set_overlay(self, on):
        prefs.set("overlay", bool(on))
        self.apply()

    # ---- veri
    def _on_sample(self, s):
        self._sample = s
        self._refresh()

    def _on_sensors(self, msg):
        self._sensors = msg
        self._refresh()

    def _refresh(self):
        d = readings(self._sample, self._sensors)
        if self.icon is not None:
            if d["cpu_t"] is not None:
                text, hot = f"{d['cpu_t']:.0f}", d["cpu_t"] >= float(prefs.get("sensors_alert_temp", 95)) - 5
            elif d["cpu"] is not None:
                text, hot = f"{d['cpu']:.0f}", False
            else:
                text, hot = "", False
            key = (text, hot)
            if text and key != self._last_text:
                self._last_text = key
                self.icon.setIcon(QIcon(tray_pixmap(text[:3], hot)))
            pct = (lambda v: "—" if v is None else f"{v:.0f} %")
            tip = [f"mergen · CPU {pct(d['cpu'])}  {fmt_temp(d['cpu_t'])}"]
            if d["gpu"] is not None or d["gpu_t"] is not None:
                tip.append(f"GPU {pct(d['gpu'])}  {fmt_temp(d['gpu_t'])}")
            if d["ram"] is not None:
                tip.append(f"{t('ov_ram')} {d['ram']:.0f} %")
            self.icon.setToolTip("\n".join(tip))
        if self.overlay is not None:
            self.overlay.set_data(d)

    # ---- pencere
    def _menu(self):
        m = QMenu()
        m.addAction(t("tray_open")).triggered.connect(self.show_window)
        a = QAction(t("tray_overlay"), m)
        a.setCheckable(True)
        a.setChecked(self.overlay_on())
        a.toggled.connect(self.set_overlay)
        m.aboutToShow.connect(lambda: a.setChecked(self.overlay_on()))
        m.addAction(a)
        m.addSeparator()
        m.addAction(t("tray_quit")).triggered.connect(self.quit)
        self._menu_ref = m
        return m

    def _activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            if self.win.isVisible() and not self.win.isMinimized():
                self.win.hide()
            else:
                self.show_window()

    def show_window(self):
        if self.win.isMinimized():
            self.win.showNormal()
        else:
            self.win.show()
        self.win.raise_()
        self.win.activateWindow()

    def quit(self):
        self._quitting = True
        if self.overlay is not None:
            self.overlay.close()
        self.win.close()
        self.app.quit()

    def eventFilter(self, obj, e):
        from PyQt6.QtCore import QEvent
        if obj is self.win and e.type() == QEvent.Type.Close and not getattr(self, "_quitting", False):
            if self.icon is not None and prefs.get("tray_close", True):
                self.win.on_hide_to_tray()
                e.ignore()
                self.win.hide()
                return True
            if self.overlay is not None:          # ana pencere kapanınca mini pencere de kapanır
                self.overlay.close()
                self.app.quit()
        return False

    def stop(self):
        self._subscribe(False)
        if self.icon is not None:
            self.icon.hide()


def install(app, win, force_tray=False):
    global _ctl
    _ctl = TrayController(app, win, force_tray)
    return _ctl


def controller():
    return _ctl


def notify_icon():
    """Bildirim için görünür tepsi simgesi (varsa) — sensör uyarısı ikinci bir simge açmasın."""
    return _ctl.icon if _ctl is not None else None


