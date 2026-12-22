"""Sekme — Güç: Windows güç planı / güç modu / parlaklık (her bilgisayarda) + üretici modülü (yalnızca desteklenen
donanımda; şu an Clevo: güç modu, klavye ışığı, fan kipi).

Okumalar arka plan iş parçacığında, sekme görünürken 2 sn'de bir. Windows ayarı değiştiren her işlem onay ister
(parlaklık kaydırıcısı hariç: Windows'un kendi kaydırıcısıyla aynı, anında geri alınabilir)."""
import threading
import time

from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea,
                             QSlider, QVBoxLayout, QWidget)

from .. import actions
from ..collect import power
from ..config import log_error, prefs
from ..i18n import t
from ..widgets.rows import GAP, SettingRow
from .base import Page

POLL_MS = 2000


class _Bridge(QObject):
    done = pyqtSignal(object, object)    # power verisi, üretici verisi (ya da hata metni)


def _section(title):
    """Bölüm: üstte başlık satırı (rozet / düğme eklenebilir), altında düz satırlar."""
    f = QWidget()
    v = QVBoxLayout(f)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(GAP)
    head = QHBoxLayout()
    head.setContentsMargins(2, 0, 0, 4)
    head.setSpacing(8)
    lbl = QLabel(title)
    lbl.setObjectName("SectionHead")
    head.addWidget(lbl)
    head.addStretch(1)
    v.addLayout(head)
    return f, v, head, lbl


def _badge(text=""):
    b = QLabel(text)
    b.setObjectName("Badge")
    return b


class FanRow(SettingRow):
    """Bir fan: altta görev oranı ve sıcaklık, sağda devir."""

    def __init__(self, title):
        super().__init__("thermostat", title)
        self.rpm = QLabel("—")
        self.rpm.setObjectName("SumValue")
        self.right.addWidget(self.rpm)

    def set(self, fan):
        self.rpm.setText(t("dev_rpm", v=fan["rpm"]) if fan.get("rpm") else t("dev_fan_stopped"))
        parts = [t("dev_duty", v=fan.get("duty", 0))]
        if fan.get("temp"):
            parts.append(f"{fan['temp']} °C")
        self.set_sub(" · ".join(parts))


class DevicePage(Page):
    key = "device"
    icon = "laptop"

    @classmethod
    def available(cls):
        # Windows güç ayarları her bilgisayarda var; üretici kartı yalnızca desteklenen donanımda görünür.
        return True

    def build(self):
        from ..vendors import detect_any
        self.vendor = None
        try:
            self.vendor = detect_any()
        except Exception as e:
            log_error(f"vendor detect: {e!r}")
        self.bridge = _Bridge()
        self.bridge.done.connect(self._on_data)
        self._busy = False
        self._visible = False
        self._power = None
        self._updating = False
        self.timer = QTimer(self)
        self.timer.setInterval(POLL_MS)
        self.timer.timeout.connect(self.refresh)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 0, 8, 0)
        lay.setSpacing(18)
        scroll.setWidget(inner)
        self.root.addWidget(scroll, 1)

        self._ddc, self._ddc_t = None, 0.0     # harici ekranlar (DDC/CI), 15 sn'de bir
        self.ddc_rows = {}
        if self.vendor is not None:
            lay.addWidget(self._build_vendor())
        lay.addWidget(self._build_power())
        from ..widgets.rules_ui import RulesCard
        lay.addWidget(RulesCard(_section, self.vendor))
        lay.addStretch(1)

    # ---- üretici kartı (salt okunur)
    def _build_vendor(self):
        f, v, head, _ = _section(t("dev_vendor_title", name=self.vendor.name))
        self.cc_badge = _badge(t("dev_cc_running"))
        self.cc_badge.setToolTip(t("dev_cc_running_tip"))
        self.cc_badge.hide()
        head.insertWidget(1, self.cc_badge)
        self.ro_badge = _badge(t("dev_read_only"))
        head.addWidget(self.ro_badge)
        self.fan_tiles = []
        caps = {}
        try:
            caps = self.vendor.capabilities()
        except Exception as e:
            log_error(f"vendor caps: {e!r}")
        for i in range(caps.get("fans", 2)):
            tile = FanRow(t("dev_fan_" + ("cpu", "gpu", "gpu2")[i]))
            self.fan_tiles.append(tile)
            v.addWidget(tile)
        self.v_rows, rows = {}, {}
        for k, ic in (("dev_power_mode", "bolt"), ("dev_fan_mode", "tune"), ("dev_fan_offset", "tune"),
                      ("dev_keyboard", "keyboard")):
            row = rows[k] = SettingRow(ic, t(k))
            val = QLabel("—")
            val.setObjectName("RowValue")
            val.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            row.right.addWidget(val)
            v.addWidget(row)
            self.v_rows[k] = val
        settable = caps.get("settable_power_modes") or []
        self.ro_badge.setVisible(not caps.get("write"))
        self.cb_pm = None
        if settable:
            # Güç modu yazılabilir: etiket yerine onaylı seçim kutusu
            from ..vendors.clevo import POWER_MODES
            self.v_rows["dev_power_mode"].hide()
            self.cb_pm = QComboBox()
            self.cb_pm.setMinimumWidth(260)
            for m in settable:
                self.cb_pm.addItem(t("pm_" + POWER_MODES[m]), m)
            self.cb_pm.activated.connect(self._pm_chosen)
            rows["dev_power_mode"].right.addWidget(self.cb_pm)
        self._vendor = None
        kt = caps.get("keyboard_type")
        self.v_rows["dev_keyboard"].setText(t("dev_kb_present", n=kt) if kt else t("dev_kb_none"))
        if "keyboard" in (caps.get("write") or []):
            self.v_rows["dev_keyboard"].hide()
            rows["dev_keyboard"].right.addWidget(self._build_keyboard())
        self.fan_box = None
        if "fan" in (caps.get("write") or []):
            self.v_rows["dev_fan_mode"].hide()
            rows["dev_fan_offset"].hide()
            self._build_fan(caps, rows["dev_fan_mode"])
        self.vendor_note = QLabel(t("dev_vendor_note_pm" if settable else "dev_vendor_note"))
        self.vendor_note.setObjectName("Secondary")
        self.vendor_note.setWordWrap(True)
        v.addWidget(self.vendor_note)
        return f

    # ---- fan kipi (onaylı; güvenlik ağı vendors/fanguard.py)
    FAN_CHOICES = (("auto", 0), ("boost", 0), ("max", 1))

    def _build_fan(self, caps, fan_row):
        from ..vendors import fanguard
        self.guard = fanguard.guard()
        if self.guard is not None:
            self.guard.changed.connect(self.refresh)
            self.guard.tripped.connect(lambda _t: self.refresh())
        self._fan_dirty = False
        self.fan_box = fan_row
        v = fan_row.body
        fan_row.set_open(True)
        self.offset_box = QWidget()              # yalnızca "Güç artışı" kipinde
        row = QHBoxLayout(self.offset_box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        self.cb_fan = QComboBox()
        self.cb_fan.setMinimumWidth(260)
        for k, _m in self.FAN_CHOICES:
            self.cb_fan.addItem(t("fc_" + k), k)
        from ..vendors import fancurve
        self.fc = fancurve.controller() if self.guard is not None else None
        if self.fc is not None:
            self.cb_fan.addItem(t("fc_curve"), "curve")
            self.fc.changed.connect(self._curve_changed)
        self.cb_fan.activated.connect(self._fan_edited)
        fan_row.right.addWidget(self.cb_fan)
        self.sl_fan = QSlider(Qt.Orientation.Horizontal)
        self.sl_fan.setRange(0, 100)
        self.sl_fan.setSingleStep(5)
        self.sl_fan.setPageStep(10)
        self.sl_fan.setMinimumWidth(180)
        self.sl_fan.valueChanged.connect(self._fan_offset_moved)
        self.v_fan = QLabel("0 %")
        self.v_fan.setObjectName("RowValue")
        self.v_fan.setMinimumWidth(44)
        row.addWidget(self.sl_fan)
        row.addWidget(self.v_fan)
        self.btn_fan = QPushButton(t("apply"))
        self.btn_fan.setObjectName("Pill")
        self.btn_fan.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fan.clicked.connect(self._fan_apply)
        self.btn_fan.setEnabled(False)
        fan_row.right.addWidget(self.btn_fan)
        off_lab = QLabel(t("dev_fan_offset"))
        off_lab.setObjectName("RowLabel")
        row.insertWidget(0, off_lab)
        row.addStretch(1)
        v.addWidget(self.offset_box)
        self.fan_state = QLabel("")
        self.fan_state.setObjectName("Secondary")
        self.fan_state.setWordWrap(True)
        v.addWidget(self.fan_state)
        curves = caps.get("curves") or []
        self.curve_box = None
        if self.fc is not None:
            from ..widgets.fancurve_edit import CurveEdit
            self.curve_box = QWidget()
            cv = QVBoxLayout(self.curve_box)
            cv.setContentsMargins(0, 0, 0, 0)
            cv.setSpacing(4)
            self.curve_edit = CurveEdit(self.fc.config()["points"], curves)
            self.curve_edit.setFixedHeight(200)
            self.curve_edit.setMinimumWidth(460)
            self.curve_edit.edited.connect(self._curve_edited)
            cv.addWidget(self.curve_edit)
            self.curve_live = QLabel(t("fan_curve_hint"))
            self.curve_live.setObjectName("Secondary")
            self.curve_live.setWordWrap(True)
            cv.addWidget(self.curve_live)
            v.addWidget(self.curve_box)
        if curves:
            names = [t("dev_fan_" + n) for n in ("cpu", "gpu", "gpu2")]
            txt = " · ".join(f"{names[i]}: " + ", ".join(f"{c}°→{d}%" for c, d in pts)
                             for i, pts in enumerate(curves) if pts)
            cl = QLabel(t("fan_curve_auto", v=txt))
            cl.setObjectName("Secondary")
            cl.setWordWrap(True)
            v.addWidget(cl)
        note = QLabel(t("fan_guard_note", limit=fanguard.LIMIT_C))
        note.setObjectName("Secondary")
        note.setWordWrap(True)
        v.addWidget(note)
        self._fan_sync_slider()

    def _fan_choice(self):
        k = self.cb_fan.currentData()
        mode = dict(self.FAN_CHOICES).get(k, 0)
        return k, mode, self.sl_fan.value() if k == "boost" else 0

    def _fan_sync_slider(self):
        self.offset_box.setVisible(self.cb_fan.currentData() == "boost")
        if getattr(self, "curve_box", None) is not None:
            self.curve_box.setVisible(self.cb_fan.currentData() == "curve")

    def _curve_edited(self, _pts):
        self._fan_dirty = True
        self._fan_update_button()

    def _curve_changed(self):
        if self.curve_box is None:
            return
        last = self.fc.last if self.fc.running else None
        if last:
            names = [t("dev_fan_" + n) for n in ("cpu", "gpu", "gpu2")]
            temps = " · ".join(f"{names[i]} {tc}°" for i, tc in enumerate(last["temps"]) if tc)
            self.curve_live.setText(t("fan_curve_live", temps=temps, off=last["offset"]))
            from ..vendors.fancurve import interp
            self.curve_edit.set_live([(tc, interp(self.curve_edit.points, tc)) for tc in last["temps"] if tc])
        else:
            self.curve_live.setText(t("fan_curve_hint"))
            self.curve_edit.set_live([])
        self.refresh()

    def _fan_edited(self, _i=None):
        self._fan_dirty = True
        if self.cb_fan.currentData() == "boost" and self.sl_fan.value() == 0:
            self.sl_fan.setValue(20)
        self._fan_sync_slider()
        self._fan_update_button()

    def _fan_offset_moved(self, x):
        x = int(round(x / 5) * 5)
        if x != self.sl_fan.value():
            self.sl_fan.setValue(x)
            return
        self.v_fan.setText(f"{x} %")
        if self.sl_fan.isSliderDown() or self.sl_fan.hasFocus():
            self._fan_dirty = True
        self._fan_update_button()

    def _fan_current(self):
        if getattr(self, "fc", None) is not None and self.fc.running:
            return "curve", 0
        d = self._vendor or {}
        fm, off = d.get("fan_mode"), d.get("fan_offset") or 0
        if fm == 1:
            return "max", 0
        if fm == 0:
            return ("boost" if off else "auto"), off
        return None, off

    def _fan_update_button(self):
        k, _m, off = self._fan_choice()
        cur = self._fan_current()
        if k == "curve":
            same = cur[0] == "curve" and self.curve_edit.points == self.fc.config()["points"]
            self.btn_fan.setEnabled(self._fan_dirty and not same)
            return
        self.btn_fan.setEnabled(self._fan_dirty and (k, off) != cur)

    def _apply_fan_state(self, d):
        if self.fan_box is None:
            return
        k, off = self._fan_current()
        g = self.guard
        parts = []
        if k is None:
            fm = d.get("fan_mode_key")
            parts.append(t("fan_state_other", v=t("fm_" + fm) if fm else d.get("fan_mode")))
        if getattr(self, "fc", None) is not None and self.fc.running:
            parts.append(t("fan_state_curve"))
        elif g is not None and g.active:
            parts.append(t("fan_state_mergen"))
        if d.get("control_center"):
            parts.append(t("fan_cc_warn"))
        self.fan_state.setText(" · ".join(str(x) for x in parts))
        self.fan_state.setVisible(bool(parts))
        if not self._fan_dirty and k is not None:
            self.cb_fan.setCurrentIndex(self.cb_fan.findData(k))
            self.sl_fan.blockSignals(True)
            self.sl_fan.setValue(int(off))
            self.sl_fan.blockSignals(False)
            self.v_fan.setText(f"{int(off)} %")
            self._fan_sync_slider()
        self._fan_update_button()

    def _fan_apply(self):
        k, mode, off = self._fan_choice()
        if self.guard is None:
            return
        if k == "curve":
            return self._curve_apply()
        try:
            plan = self.vendor.fan_plan(mode, off)
        except ValueError as e:
            actions.report(self, False, str(e))
            return
        name = self.cb_fan.currentText() + (f" (+{off} %)" if k == "boost" else "")
        text = t("fan_confirm", name=name)
        if (self._vendor or {}).get("control_center"):
            text += "\n\n" + t("fan_cc_warn")
        if mode != 0 or off:
            text += "\n\n" + t("fan_confirm_guard")
        details = "\n".join(desc for _k, desc in plan)
        if not actions.confirm(self, t("dev_fan_mode"), text, t("apply"), destructive=False, details=details):
            return
        self.btn_fan.setEnabled(False)
        try:
            if getattr(self, "fc", None) is not None and self.fc.running:
                self.fc.stop(restore=False)
            self.guard.apply(mode, off)          # birkaç DLL çağrısı (~100 ms); QTimer'lı izleme ana iş parçacığında
        except Exception as e:
            log_error(f"fan apply: {e!r}")
            actions.report(self, False, type(e).__name__)
        self._fan_dirty = False
        QTimer.singleShot(1200, self.refresh)
        self.refresh()

    def _curve_apply(self):
        """Yazılım eğrisi: yalnızca doğrulanmış ofset yazması (kip 6 / özel eğri hiç gönderilmez)."""
        pts = self.curve_edit.points
        txt = ", ".join(f"{c}°→{d}%" for c, d in pts)
        text = t("fan_curve_confirm", pts=txt, secs=3) + "\n\n" + t("fan_confirm_guard")
        if (self._vendor or {}).get("control_center"):
            text += "\n\n" + t("fan_cc_warn")
        plan = [desc for _k, desc in self.vendor.fan_plan(0, 0)]
        if plan:
            plan[0] = plan[0].replace(", 0)", ", 0…255)", 1)
        details = t("fan_curve_details") + "\n" + "\n".join(plan)
        if not actions.confirm(self, t("dev_fan_mode"), text, t("apply"), destructive=False, details=details):
            return
        self.btn_fan.setEnabled(False)
        try:
            self.fc.start(pts)
        except Exception as e:
            log_error(f"fan curve start: {e!r}")
            actions.report(self, False, type(e).__name__)
        self._fan_dirty = False
        self.refresh()

    # ---- klavye ışığı (Clevo: okunamaz, son yazılan değer tercihlerde)
    def _build_keyboard(self):
        from ..widgets.kblight import KbLight
        return KbLight(self.vendor, compact=True)

    # ---- Windows güç kartı
    def _build_power(self):
        f, v, head, _ = _section(t("dev_power_title"))
        self.src_badge = _badge("")
        head.insertWidget(1, self.src_badge)

        def row(k, ic):
            r = SettingRow(ic, t(k))
            v.addWidget(r)
            return r

        self.cb_plan = QComboBox()
        self.cb_plan.setMinimumWidth(260)
        self.cb_plan.activated.connect(self._plan_chosen)
        row("dev_plan", "bolt").right.addWidget(self.cb_plan)

        self.cb_overlay = QComboBox()
        self.cb_overlay.setMinimumWidth(260)
        self.cb_overlay.activated.connect(self._overlay_chosen)
        self.overlay_row = row("dev_overlay", "tune")
        self.overlay_row.right.addWidget(self.cb_overlay)

        self.bright_row = row("dev_brightness", "sun")
        self.sl_bright, self.v_bright = self._slider_into(self.bright_row)
        self.sl_bright.setRange(0, 100)
        self.sl_bright.sliderReleased.connect(self._brightness_released)
        self.sl_bright.valueChanged.connect(lambda x: self.v_bright.setText(f"{x} %"))
        self.bright_row.hide()
        self._ddc_lay = QVBoxLayout()               # harici ekranlar
        self._ddc_lay.setSpacing(GAP)
        v.addLayout(self._ddc_lay)
        return f

    @staticmethod
    def _slider_into(row):
        sl = QSlider(Qt.Orientation.Horizontal)
        sl.setMinimumWidth(212)
        val = QLabel("—")
        val.setObjectName("RowValue")
        val.setMinimumWidth(38)
        val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row.right.addWidget(sl)
        row.right.addWidget(val)
        return sl, val

    # ---- görünürlük / yenileme
    def on_shown(self):
        self._visible = True
        self.refresh()
        self.timer.start()

    def on_hidden(self):
        self._visible = False
        self.timer.stop()

    def refresh(self):
        if self._busy:
            return
        self._busy = True
        threading.Thread(target=self._work, daemon=True, name="mergen-device").start()

    def _work(self):
        pw = vd = None
        try:
            pw = power.collect()
        except Exception as e:
            log_error(f"power collect: {e!r}")
        if prefs.get("dev_ddc", True) and (self._ddc is None or time.time() - self._ddc_t > 15):
            try:
                from ..collect import ddc
                self._ddc = ddc.monitors()
            except Exception as e:
                log_error(f"ddc: {e!r}")
                self._ddc = []
            self._ddc_t = time.time()
        if pw is not None:
            pw["ddc"] = self._ddc or []
        if self.vendor is not None:
            try:
                vd = self.vendor.read()
            except Exception as e:
                log_error(f"vendor read: {e!r}")
                vd = str(e)
        self.bridge.done.emit(pw, vd)

    def _on_data(self, pw, vd):
        self._busy = False
        if pw is not None:
            self._apply_power(pw)
        if self.vendor is not None:
            self._apply_vendor(vd)

    def _apply_vendor(self, d):
        if not isinstance(d, dict):
            self.vendor_note.setText(t("dev_vendor_error"))
            return
        for tile, fan in zip(self.fan_tiles, d["fans"]):
            tile.set(fan)
        self.cc_badge.setVisible(bool(d.get("control_center")))
        self._vendor = d
        pm = d.get("power_mode_key")
        self.v_rows["dev_power_mode"].setText(t("pm_" + pm) if pm else t("dev_unknown", n=d.get("power_mode")))
        fm = d.get("fan_mode_key")
        self.v_rows["dev_fan_mode"].setText(t("fm_" + fm) if fm else t("dev_unknown", n=d.get("fan_mode")))
        self.v_rows["dev_fan_offset"].setText(f"{d.get('fan_offset', 0)} %")
        self._apply_fan_state(d)
        if self.cb_pm is not None:
            i = self.cb_pm.findData(d.get("power_mode"))
            if i < 0 and d.get("power_mode") is not None:            # ör. Sessiz+ (yalnızca okunur)
                self.cb_pm.addItem(self.v_rows["dev_power_mode"].text(), d["power_mode"])
                i = self.cb_pm.count() - 1
            self.cb_pm.setCurrentIndex(i)

    def _apply_power(self, pw):
        self._power = pw
        self._updating = True
        try:
            st = pw.get("status") or {}
            if st.get("ac") is None:
                self.src_badge.hide()
            else:
                txt = t("dev_on_ac") if st["ac"] else t("dev_on_battery")
                if st.get("battery") is not None:
                    txt += f" · {st['battery']} %"
                if st.get("saver"):
                    txt += " · " + t("dev_saver")
                self.src_badge.setText(txt)
                self.src_badge.show()
            plans = pw.get("plans") or []
            if [self.cb_plan.itemData(i) for i in range(self.cb_plan.count())] != [p[0] for p in plans]:
                self.cb_plan.clear()
                for guid, name in plans:
                    self.cb_plan.addItem(name, guid)
            i = self.cb_plan.findData(pw.get("active"))
            self.cb_plan.setCurrentIndex(i)
            ov = pw.get("overlay")
            on_battery = st.get("ac") is False
            keys = [(g, k) for g, k in power.OVERLAYS if k != "better_battery" or on_battery or g == ov]
            if [self.cb_overlay.itemData(i) for i in range(self.cb_overlay.count())] != [g for g, _ in keys]:
                self.cb_overlay.clear()
                for g, k in keys:
                    self.cb_overlay.addItem(t("ov_" + k), g)
            self.cb_overlay.setCurrentIndex(self.cb_overlay.findData(ov))
            balanced = pw.get("active") == power.BALANCED
            self.cb_overlay.setEnabled(ov is not None and balanced)
            self.overlay_row.set_sub(t("dev_overlay_balanced_only") if ov is not None and not balanced else "")
            b = pw.get("brightness")
            self.bright_row.setVisible(b is not None)
            if b is not None and not self.sl_bright.isSliderDown():
                self.sl_bright.setValue(b)
                self.v_bright.setText(f"{b} %")
            self._apply_ddc(pw.get("ddc") or [])
        finally:
            self._updating = False

    def _apply_ddc(self, mons):
        """Harici ekran başına parlaklık kaydırıcısı (DDC/CI). Onay istemez (Windows'un kaydırıcısı gibi)."""
        if [m["id"] for m in mons] != list(self.ddc_rows):
            for row, _sl, _vl in self.ddc_rows.values():
                row.hide()
                row.deleteLater()
            self.ddc_rows = {}
            for m in mons:
                row = SettingRow("sun", t("dev_ddc", name=m["name"]))
                row.setToolTip(t("dev_ddc_tip", dev=m["device"]))
                sl, vl = self._slider_into(row)
                sl.setRange(0, int(m["max"] or 100))
                sl.valueChanged.connect(lambda x, vl=vl, mx=m["max"] or 100: vl.setText(f"{round(x * 100 / mx)} %"))
                sl.sliderReleased.connect(lambda mid=m["id"], s=sl: self._ddc_released(mid, s.value()))
                self._ddc_lay.addWidget(row)
                self.ddc_rows[m["id"]] = (row, sl, vl)
        for m in mons:
            _row, sl, vl = self.ddc_rows[m["id"]]
            if not sl.isSliderDown():
                sl.setValue(int(m["brightness"]))
                vl.setText(f"{round(m['brightness'] * 100 / (m['max'] or 100))} %")

    def _ddc_released(self, mon_id, val):
        def work():
            try:
                from ..collect import ddc
                ddc.set_brightness(mon_id, val)
            except Exception as e:
                log_error(f"ddc set: {e!r}")
            self._ddc_t = 0.0                  # sonraki yenilemede yeniden oku
        threading.Thread(target=work, daemon=True).start()

    # ---- yazma (onaylı)
    def _plan_chosen(self, i):
        guid, name = self.cb_plan.itemData(i), self.cb_plan.itemText(i)
        cur = (self._power or {}).get("active")
        if not guid or guid == cur:
            return
        if actions.confirm(self, t("dev_plan"), t("dev_plan_confirm", name=name), t("apply"), destructive=False):
            if not power.set_plan(guid):
                actions.report(self, False, "PowerSetActiveScheme")
        self.refresh()

    def _pm_chosen(self, i):
        mode = self.cb_pm.itemData(i)
        cur = (self._vendor or {}).get("power_mode")
        if mode is None or mode == cur:
            return
        if actions.confirm(self, t("dev_power_mode"), t("dev_pm_confirm", name=self.cb_pm.itemText(i)), t("apply"),
                           destructive=False, details=f"OutLog / PowerBIOSServer_Out: clevocc30^101^{mode}"):
            try:
                self.vendor.set_power_mode(mode)
            except Exception as e:
                log_error(f"vendor power mode: {e!r}")
                actions.report(self, False, type(e).__name__)
            QTimer.singleShot(1500, self.refresh)        # FnKey ~1 sn'de uygular
        self.refresh()

    def _overlay_chosen(self, i):
        guid = self.cb_overlay.itemData(i)
        cur = (self._power or {}).get("overlay")
        if guid is None or guid == cur:
            return
        if actions.confirm(self, t("dev_overlay"), t("dev_overlay_confirm", name=self.cb_overlay.itemText(i)),
                           t("apply"), destructive=False):
            if not power.set_overlay(guid):
                actions.report(self, False, "PowerSetActiveOverlayScheme")
        self.refresh()

    def _brightness_released(self):
        val = self.sl_bright.value()

        def work():
            try:
                power.set_brightness(val)
            except Exception as e:
                log_error(f"brightness: {e!r}")
        threading.Thread(target=work, daemon=True).start()

    def set_filter(self, text):
        self.filter_text = text
