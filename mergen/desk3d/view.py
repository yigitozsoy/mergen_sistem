"""Cihazlar sekmesinin 3B görünümü: Scene3D + masa yerleşimi + kablosuz yaylar + Wi-Fi / Bluetooth rozetleri.
2B şemayla (pages/desk.py DeskScene) aynı `picked(tür, veri)` sinyalini yayar; ayrıntı paneli ortak."""
import math

from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainterPath, QPen

from .. import icons
from ..config import log_error
from ..i18n import t
from ..widgets.scene3d import Scene3D, add, mul, quad_bezier
from . import layout


class DeskScene3D(Scene3D):
    picked = pyqtSignal(str, object)              # 2B sahneyle aynı: ("device", dev), ("screen", None)…
    item_menu = pyqtSignal(object, object)        # bir cihazda sağ tık: (dev, global QPoint)
    pc_menu = pyqtSignal(object)                   # bilgisayarda sağ tık: global QPoint

    def __init__(self, parent=None):
        super().__init__(parent)
        self.data = None
        self.links = []
        self.query = ""
        self.label_fn = None
        self.sub_fn = None
        self.model_clicked.connect(self._clicked)
        self.model_context.connect(self._context)

    # ---- veri
    def set_data(self, data):
        self.data = data
        self.rebuild()

    def set_filter(self, text):
        self.query = (text or "").strip().casefold()
        if self.data is not None:
            self.rebuild()

    def rebuild(self):
        data = dict(self.data or {})
        if self.query:
            q = self.query
            data["external"] = [d for d in data.get("external", [])
                                if q in " ".join(str(x) for x in (d.get("name"), d.get("kind"), d.get("brand"))
                                                 if x).casefold()]
        try:
            models, self.links, _pp = layout.build_scene(data, self.label_fn, self.sub_fn)
        except Exception as e:
            log_error(f"desk3d build: {e!r}")
            models, self.links = [], []
        self.set_models(models)

    def select(self, kind, ident):
        """DeskPage.show_detail'dan: seçimi modele çevir."""
        if kind == "device":
            self.selected = ident
        elif kind in ("screen", "internal", "port"):
            self.selected = "laptop"
        elif kind in ("wifi", "bluetooth"):
            self.selected = kind
        else:
            self.selected = None
        self.update()

    # ---- tıklama
    def _clicked(self, ident, pick):
        if isinstance(pick, tuple) and pick:
            kind, payload = pick[0], pick[1] if len(pick) > 1 else None
            if kind == "sticker":
                from ..collect import brands
                part, key = payload
                if part == "gpu":
                    self.picked.emit("screen", None)
                from ..pages.desk import open_url
                open_url(brands.driver_url(key, (self.data or {}).get("cpu_name") if part == "cpu" else None))
                return
            self.picked.emit(kind, payload)
        elif pick == "screen":
            self.picked.emit("screen", None)
        elif pick in ("wifi", "bluetooth"):
            self.picked.emit(pick, None)

    def _context(self, ident, pick, gpos):
        if isinstance(pick, tuple) and pick and pick[0] == "device":
            self.item_menu.emit(pick[1], gpos)
        elif ident == "laptop":
            self.pc_menu.emit(gpos)

    def tooltip_for(self, model, pick):
        if isinstance(pick, tuple) and pick:
            kind, payload = pick[0], pick[1] if len(pick) > 1 else None
            if kind == "port":
                return " · ".join(x for x in (payload.get("label"), payload.get("max_version") or
                                              payload.get("usb_cap")) if x)
            if kind == "internal":
                return t({"camera": "desk_int_camera", "microphone": "desk_int_mic", "keyboard": "desk_int_keyboard",
                          "touchpad": "desk_int_touchpad"}.get(payload, "desk_internal"))
            if kind == "sticker":
                from ..collect import brands
                b = brands.info(payload[1])
                return t("desk_brand_tip", b=b["name"]) if b else None
            if kind == "device":
                return model.label
        if pick == "screen":
            return t("desk_screen")
        return getattr(model, "label", None)

    # ---- çizim
    def paint_empty(self, p):
        p.setPen(QColor(self.palette["text2"]))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, t("loading") if self.data is None else "")

    def overlay(self, p, pr):
        pal = self.palette
        for kind, a, b, ident in self.links:
            sel = ident == self.selected
            mid = mul(add(a, b), 0.5)
            ctrl = (mid[0], max(a[1], b[1]) + 12 + 0.12 * math.dist(a, b), mid[2])
            pts = [pr(q)[0] for q in quad_bezier(a, ctrl, b, 18)]
            path = QPainterPath(pts[0])
            for q in pts[1:]:
                path.lineTo(q)
            pen = QPen(pal["text2"] if sel else pal["text3"], 1.6 if sel else 1.1)
            pen.setStyle(Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(pal["text2"])
            p.drawEllipse(pts[-1], 2.2, 2.2)
            m = pts[len(pts) // 2]
            lab = "2.4 GHz" if kind == "24" else None
            f = p.font()
            if lab:
                fs = QFont(f)
                if fs.pixelSize() > 0:
                    fs.setPixelSize(max(8, fs.pixelSize() - 3))
                else:
                    fs.setPointSizeF(max(6.5, fs.pointSizeF() - 2))
                p.setFont(fs)
            w = (p.fontMetrics().horizontalAdvance(lab) + 14) if lab else 20
            r = QRectF(m.x() - w / 2, m.y() - 9, w, 18)
            p.setPen(QPen(pal["edge"], 1))
            p.setBrush(pal["bg"])
            p.drawRoundedRect(r, 9, 9)
            if lab:
                p.setPen(pal["text2"])
                p.drawText(r, Qt.AlignmentFlag.AlignCenter, lab)
            else:
                icons.icon("bluetooth" if kind == "bluetooth" else "wifi", pal["text2"].name(), 12).paint(
                    p, int(r.left() + 4), int(r.top() + 3), 12, 12)
            p.setFont(f)
        self._emblems(p)

    def _emblems(self, p):
        """Sol üstte Wi-Fi (sinyal) ve Bluetooth rozetleri — tıklanınca ayrıntı."""
        data = self.data or {}
        pal = self.palette
        x, y = 12.0, 10.0
        fm = p.fontMetrics()
        wifi = (data.get("wifi") or [None])[0]
        inner = data.get("internal", {})
        items = []
        if wifi or inner.get("wifi"):
            items.append(("wifi", f"Wi-Fi {wifi['rssi_dbm']} dBm" if wifi and wifi.get("rssi_dbm") is not None
                          else "Wi-Fi"))
        if inner.get("bluetooth"):
            items.append(("bluetooth", t("desk_bluetooth")))
        for kind, txt in items:
            w = fm.horizontalAdvance(txt) + 38
            r = QRectF(x, y, w, 24)
            sel = self.selected == kind
            p.setPen(QPen(pal["text2"] if sel else pal["edge"], 1))
            p.setBrush(pal["card"])
            p.drawRoundedRect(r, 12, 12)
            icons.icon(kind, pal["text"].name(), 16).paint(p, int(r.left() + 9), int(r.top() + 4), 16, 16)
            p.setPen(pal["text"])
            p.drawText(r.adjusted(30, 0, -6, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, txt)
            self.add_hot(r, kind, kind, txt)
            x += w + 8

