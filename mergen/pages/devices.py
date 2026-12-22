"""Sekme — Aygıtlar (Aygıt Yöneticisi gibi): sınıflara göre aygıt ağacı, sorunlu / sürücüsüz aygıtlar en üstte gri
rozetle, seçili aygıtın sürücü ayrıntıları (sağlayıcı, sürüm, tarih, .inf, .sys, DriverStore, imza, donanım kimlikleri)
ve sürücü bulma bağlantıları (yonga üreticisinin sayfası, Microsoft Update Kataloğu, bilgisayar üreticisi).

Hiçbir şey otomatik indirilmez / kurulmaz: bağlantılar yalnızca tıklanınca tarayıcıda açılır. Veriler arka plan
iş parçacığında toplanır (WMI ~4 sn)."""
import threading

from PyQt6.QtCore import QObject, QSortFilterProxyModel, Qt, pyqtSignal
from PyQt6.QtGui import QStandardItem, QStandardItemModel
from PyQt6.QtWidgets import (QAbstractItemView, QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                             QScrollArea, QSplitter, QTreeView, QVBoxLayout, QWidget)

from ..glass import GlassMenu
from .. import actions, icons
from ..config import log_error, prefs
from ..i18n import t
from ..theme import color, theme
from .base import Page
from .programs import fdate

RowRole = Qt.ItemDataRole.UserRole + 1
SortRole = Qt.ItemDataRole.UserRole + 2

CLASS_ICONS = {
    "Display": "gpu", "Monitor": "monitor_icon", "DiskDrive": "hdd", "SCSIAdapter": "storage", "HDC": "storage",
    "Volume": "volume_disk", "Net": "network", "NetService": "network", "Bluetooth": "bluetooth", "USB": "usb",
    "USBDevice": "usb", "Keyboard": "keyboard", "Mouse": "mouse", "HIDClass": "mouse", "Camera": "camera",
    "Image": "camera", "MEDIA": "volume_up", "AudioEndpoint": "headset", "Battery": "battery", "Processor": "memory",
    "System": "board", "Computer": "computer", "Firmware": "board", "SecurityDevices": "board", "Ports": "plug",
    "PrintQueue": "computer", "SoftwareDevice": "apps", "SoftwareComponent": "apps",
}


def problem_text(r):
    if r.get("no_driver") and r.get("problem") in (28, 0, None):
        return t("drv_no_driver")
    if not r.get("problem"):
        return ""
    return t(r["problem_key"]) if r.get("problem_key") else t("prob_code", code=r["problem"])


class _Bridge(QObject):
    done = pyqtSignal(object, object)


class DeviceProxy(QSortFilterProxyModel):
    def __init__(self):
        super().__init__()
        self.setRecursiveFilteringEnabled(True)
        self.setSortRole(SortRole)
        self.text = ""
        self.problems_only = False
        self.hidden = False

    def set_state(self, text=None, problems_only=None, hidden=None):
        if text is not None:
            self.text = text.strip().casefold()
        if problems_only is not None:
            self.problems_only = problems_only
        if hidden is not None:
            self.hidden = hidden
        self.invalidateFilter()

    def filterAcceptsRow(self, row, parent):
        idx = self.sourceModel().index(row, 0, parent)
        r = idx.data(RowRole)
        if r is None:                 # sınıf satırı: çocuklarından biri görünürse görünür (özyinelemeli süzgeç)
            return False
        if not r.get("present") and not self.hidden:
            return False
        if self.problems_only and not (r.get("problem") or r.get("no_driver")):
            return False
        if not self.text:
            return True
        hay = " ".join(str(x) for x in (r.get("device"), r.get("class_name"), r.get("provider"), r.get("manufacturer"),
                                        r.get("device_id"), r.get("version"), r.get("sys"), r.get("inf")) if x)
        p = parent
        while p.isValid():
            hay += " " + (p.data() or "")
            p = p.parent()
        return self.text in hay.casefold()


class DevicesPage(Page):
    key = "devices"
    icon = "devices"

    def build(self):
        self.rows = []
        self.oem = self.oem_key = None
        self.loaded = False
        self._busy = False
        self.bridge = _Bridge()
        self.bridge.done.connect(self._on_data)

        bar = QHBoxLayout()
        bar.setSpacing(10)
        self.cb_problems = QCheckBox(t("problems_only"))
        self.cb_problems.setChecked(bool(prefs.get("devices_problems_only", False)))
        self.cb_problems.toggled.connect(lambda on: (prefs.set("devices_problems_only", on),
                                                     self.proxy.set_state(problems_only=on), self._expand()))
        self.cb_hidden = QCheckBox(t("dev_show_hidden"))
        self.cb_hidden.setChecked(bool(prefs.get("devices_hidden", False)))
        self.cb_hidden.toggled.connect(lambda on: (prefs.set("devices_hidden", on), self.proxy.set_state(hidden=on),
                                                   self._update_status()))
        bar.addWidget(self.cb_problems)
        bar.addWidget(self.cb_hidden)
        bar.addStretch(1)
        self.status = QLabel("")
        self.status.setObjectName("Secondary")
        bar.addWidget(self.status)
        for key, fn in (("refresh", self.load), ("open_devmgmt", lambda: actions.shell_execute("devmgmt.msc"))):
            b = QPushButton(t(key))
            b.setObjectName("Pill")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(fn)
            bar.addWidget(b)
        self.root.addLayout(bar)
        self.root.addSpacing(6)

        self.summary = QLabel("")
        self.summary.setObjectName("Badge")
        self.summary.hide()
        self.root.addWidget(self.summary, 0, Qt.AlignmentFlag.AlignLeft)
        self.root.addSpacing(6)

        self.model = QStandardItemModel(0, 5)
        self.model.setHorizontalHeaderLabels([t("col_device"), t("col_problem"), t("col_provider"), t("col_version"),
                                              t("col_date")])
        self.proxy = DeviceProxy()
        self.proxy.setSourceModel(self.model)
        self.proxy.set_state(problems_only=self.cb_problems.isChecked(), hidden=self.cb_hidden.isChecked())
        self.view = QTreeView()
        self.view.setObjectName("DataView")
        self.view.setModel(self.proxy)
        self.view.setUniformRowHeights(True)
        self.view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.view.setSortingEnabled(False)
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.view.customContextMenuRequested.connect(self._context_menu)
        self.view.selectionModel().currentChanged.connect(lambda cur, _p: self._show_detail(cur))
        self.view.doubleClicked.connect(lambda idx: self._properties(idx.data(RowRole)) if idx.data(RowRole) else None)
        h = self.view.header()
        for i, w in enumerate((330, 170, 150, 120, 90)):
            h.resizeSection(i, w)

        self.detail = QWidget()
        self.dlay = QVBoxLayout(self.detail)
        self.dlay.setContentsMargins(16, 4, 8, 8)
        self.dlay.setSpacing(8)
        dscroll = QScrollArea()
        dscroll.setWidgetResizable(True)
        dscroll.setFrameShape(QFrame.Shape.NoFrame)
        dscroll.setWidget(self.detail)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.addWidget(self.view)
        split.addWidget(dscroll)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        split.setChildrenCollapsible(False)
        self.split = split
        self._sized = False
        self.root.addWidget(split, 1)
        self._clear_detail(t("dev_pick"))
        theme.bind(self, lambda w: w._repaint_icons())

    # ---- veri
    def on_shown(self):
        if not self._sized:
            w = max(800, self.split.width())
            self.split.setSizes([int(w * 0.6), int(w * 0.4)])
            self._sized = True
        if not self.loaded:
            self.load()

    def ensure_loaded(self):
        self.on_shown()

    def load(self):
        if self._busy:
            return
        self._busy = True
        self.status.setText(t("loading"))
        threading.Thread(target=self._work, daemon=True, name="mergen-devices").start()

    def _work(self):
        rows = oem = oem_key = None
        try:
            from ..collect import drivers
            rows = drivers.collect()
        except Exception as e:
            log_error(f"devices: {e!r}")
            rows = []
        try:
            from ..collect import system, wmi
            cs = (wmi.query("SELECT Manufacturer,Model FROM Win32_ComputerSystem", quiet=True) or [{}])[0]
            mfr, model = wmi.clean(cs.get("Manufacturer")), wmi.clean(cs.get("Model"))
            oem = " ".join(x for x in (None if system.generic(mfr) else mfr, model) if x) or None
            from ..collect import brands
            oem_key = brands.detect(name=model, manufacturer=None if system.generic(mfr) else mfr)
        except Exception as e:
            log_error(f"devices oem: {e!r}")
        self.bridge.done.emit(rows, (oem, oem_key))

    def _on_data(self, rows, oem):
        self._busy = False
        self.loaded = True
        self.rows = rows or []
        self.oem, self.oem_key = oem
        self._rebuild()

    def _rebuild(self):
        cur = self.view.currentIndex().data(RowRole)
        cur_id = cur.get("id") if cur else None
        self.model.removeRows(0, self.model.rowCount())
        groups = {}
        for r in self.rows:
            groups.setdefault(r.get("class_name") or t("dev_other_class"), []).append(r)

        def bad(r):
            return bool(r.get("problem") or r.get("no_driver"))
        order = sorted(groups, key=lambda g: (not any(bad(r) for r in groups[g]), g.casefold()))
        self._class_items = []
        sel = None
        for n, g in enumerate(order):
            rs = groups[g]
            klass = next((r.get("class") for r in rs if r.get("class")), None)
            it = QStandardItem(g)
            it.setData(f"{n:04d}", SortRole)
            it.setData(klass, Qt.ItemDataRole.UserRole + 3)
            f = it.font()
            f.setBold(True)
            it.setFont(f)
            nbad = sum(1 for r in rs if bad(r))
            cnt = QStandardItem(t("n_problems", n=nbad) if nbad else "")
            self.model.appendRow([it, cnt] + [QStandardItem("") for _ in range(3)])
            self._class_items.append(it)
            for r in sorted(rs, key=lambda r: (not bad(r), (r.get("device") or "").casefold())):
                cells = [QStandardItem(r.get("device") or ""), QStandardItem(problem_text(r)),
                         QStandardItem(r.get("provider") or ""), QStandardItem(r.get("version") or ""),
                         QStandardItem(fdate(r.get("date")) if r.get("date") else "")]
                cells[0].setData(r, RowRole)
                if not r.get("present"):
                    for c in cells:
                        c.setForeground(theme_color("text2"))
                it.appendRow(cells)
                if r.get("id") == cur_id:
                    sel = cells[0]
        self._repaint_icons()
        self._expand()
        self._update_status()
        if sel is not None:
            self.view.setCurrentIndex(self.proxy.mapFromSource(sel.index()))

    def _repaint_icons(self):
        c = color("text")
        for it in getattr(self, "_class_items", []):
            it.setIcon(icons.icon(CLASS_ICONS.get(it.data(Qt.ItemDataRole.UserRole + 3), "info"), c, 18))

    def _expand(self):
        """Sorunlu aygıt içeren sınıflar (ve arama / süzgeç varken hepsi) açık."""
        filt = bool(self.proxy.text) or self.proxy.problems_only
        for i in range(self.proxy.rowCount()):
            idx = self.proxy.index(i, 0)
            src = self.proxy.mapToSource(idx)
            item = self.model.itemFromIndex(src)
            has_bad = any((item.child(j, 0).data(RowRole) or {}).get("problem")
                          or (item.child(j, 0).data(RowRole) or {}).get("no_driver") for j in range(item.rowCount()))
            self.view.setExpanded(idx, filt or has_bad)

    def _update_status(self):
        vis = [r for r in self.rows if r.get("present") or self.cb_hidden.isChecked()]
        bad = [r for r in vis if r.get("problem") or r.get("no_driver")]
        nod = [r for r in vis if r.get("no_driver")]
        self.status.setText(t("dev_status", n=len(vis)))
        if not self.rows:
            self.summary.hide()
            return
        if bad:
            txt = t("dev_summary_bad", n=len(bad))
            if nod:
                txt += " · " + t("dev_summary_nodriver", n=len(nod))
        else:
            txt = t("dev_summary_ok")
        self.summary.setText(txt)
        self.summary.show()

    def set_filter(self, text):
        super().set_filter(text)
        if hasattr(self, "proxy"):
            self.proxy.set_state(text=text)
            self._expand()

    # ---- ayrıntı paneli
    def _clear_detail(self, hint=None):
        while self.dlay.count():
            it = self.dlay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
            elif it.layout() is not None:
                _drop_layout(it.layout())
        if hint:
            lbl = QLabel(hint)
            lbl.setObjectName("EmptyHint")
            lbl.setWordWrap(True)
            self.dlay.addWidget(lbl)
        self.dlay.addStretch(1)

    def _show_detail(self, idx):
        r = idx.data(RowRole) if idx.isValid() else None
        if r is None:
            self._clear_detail(t("dev_pick"))
            return
        self._clear_detail()
        self.dlay.takeAt(self.dlay.count() - 1)      # sondaki boşluğu kaldır, en sona yeniden eklenecek
        title = QLabel(r.get("device") or "")
        title.setObjectName("CardTitle")
        title.setWordWrap(True)
        self.dlay.addWidget(title)
        st = problem_text(r)
        badge = QLabel(st if st else t("dev_working") if r.get("present") else t("dev_not_connected"))
        badge.setObjectName("Badge")
        self.dlay.addWidget(badge, 0, Qt.AlignmentFlag.AlignLeft)

        from ..collect import devprop
        loc = devprop.get(r["device_id"], "location") if r.get("device_id") else None
        g = QGridLayout()
        g.setHorizontalSpacing(16)
        g.setVerticalSpacing(5)
        g.setColumnStretch(1, 1)
        rows = [("col_class", r.get("class_name") or r.get("class")), ("col_manufacturer", r.get("manufacturer")),
                ("dev_location", loc), ("col_provider", r.get("provider")), ("col_version", r.get("version")),
                ("col_date", fdate(r.get("date")) if r.get("date") else None),
                ("col_signer", r.get("signer")), ("col_inf", r.get("inf")), ("col_sys", r.get("sys")),
                ("col_store", r.get("store")), ("col_service_name", r.get("service")),
                ("col_device_id", r.get("device_id")),
                ("dev_hwids", "\n".join(r.get("hwids") or []) or None)]
        n = 0
        for k, v in rows:
            if not v:
                continue
            a = QLabel(t(k))
            a.setObjectName("RowLabel")
            a.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
            b = QLabel(str(v))
            b.setObjectName("RowValue")
            b.setWordWrap(True)
            b.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            g.addWidget(a, n, 0)
            g.addWidget(b, n, 1)
            n += 1
        self.dlay.addLayout(g)

        # sürücü bul
        head = QLabel(t("drv_find"))
        head.setObjectName("RowLabel")
        self.dlay.addSpacing(6)
        self.dlay.addWidget(head)
        hint = QLabel(t("drv_find_hint_missing") if r.get("no_driver") or r.get("problem") else t("drv_find_hint"))
        hint.setObjectName("Secondary")
        hint.setWordWrap(True)
        self.dlay.addWidget(hint)
        flow = QVBoxLayout()
        flow.setSpacing(6)
        for key, kw, url in self._links(r):
            b = QPushButton(t(key, **kw))
            b.setObjectName("Pill")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip(url)
            b.clicked.connect(lambda _=False, u=url: actions.open_url(u))
            flow.addWidget(b, 0, Qt.AlignmentFlag.AlignLeft)
        self.dlay.addLayout(flow)

        acts = QHBoxLayout()
        acts.setSpacing(8)
        for key, fn, on in (("dev_properties", lambda: self._properties(r), bool(r.get("device_id"))),
                            ("open_sys", lambda: actions.open_folder(r.get("sys")), bool(r.get("sys"))),
                            ("open_store", lambda: actions.open_folder(r.get("store"), select=False),
                             bool(r.get("store")))):
            if not on:
                continue
            b = QPushButton(t(key))
            b.setObjectName("Pill")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(fn)
            acts.addWidget(b)
        acts.addStretch(1)
        self.dlay.addSpacing(6)
        self.dlay.addLayout(acts)
        self.dlay.addStretch(1)

    def _links(self, r):
        from ..collect import drivers
        return drivers.links(r, self.oem, self.oem_key)

    def _properties(self, r):
        """Windows'un kendi aygıt Özellikler penceresi (Sürücü sekmesinden güncelle / geri al / kaldır)."""
        if r and r.get("device_id"):
            actions.shell_execute("rundll32.exe", f'devmgr.dll,DeviceProperties_RunDLL /DeviceID "{r["device_id"]}"')

    def _context_menu(self, pos):
        idx = self.view.indexAt(pos)
        r = self.proxy.index(idx.row(), 0, idx.parent()).data(RowRole) if idx.isValid() else None
        if r is None:
            return
        m = GlassMenu(self)

        def add(key, fn, on=True):
            a = m.addAction(t(key))
            a.setEnabled(bool(on))
            a.triggered.connect(fn)
        add("dev_properties", lambda: self._properties(r), r.get("device_id"))
        add("open_sys", lambda: actions.open_folder(r.get("sys")), r.get("sys"))
        add("open_inf", lambda: actions.open_folder(r.get("inf_path")), r.get("inf_path"))
        add("open_store", lambda: actions.open_folder(r.get("store"), select=False), r.get("store"))
        m.addSeparator()
        for key, kw, url in self._links(r):
            a = m.addAction(t(key, **kw))
            a.triggered.connect(lambda _=False, u=url: actions.open_url(u))
        m.addSeparator()
        add("copy_device_id", lambda: actions.copy(r.get("device_id")), r.get("device_id"))
        add("copy_name", lambda: actions.copy(r.get("device")))
        m.exec(self.view.viewport().mapToGlobal(pos))


def theme_color(role):
    from PyQt6.QtGui import QBrush, QColor
    return QBrush(QColor(color(role)))


def _drop_layout(lay):
    while lay.count():
        it = lay.takeAt(0)
        if it.widget() is not None:
            it.widget().deleteLater()
        elif it.layout() is not None:
            _drop_layout(it.layout())
