"""Sekme 1 — Sistem bilgisi (dxdiag gibi, salt okunur).

Üstte tek ekranlık Özet (collect/sysummary.py), altında bölüm kutucukları (ad + tek satır özet). Kutucuğa tıklayınca
bölümün kartı o sıranın hemen altında açılır (açık kartlar system_expanded tercihinde). Arama yapılırken kutucuklar
gizlenir, eşleşen satırları olan kartlar alt alta görünür.

Açılışta önbellekten (cache/system.json) hemen gösterir, arka planda (ayrı iş parçacığı) WMI / DXGI'dan tazeler;
bölümler geldikçe kartlar güncellenir. Kişisel bilgiler (seri no, MAC, IP…) varsayılan gizli: satıra tıklayınca ya
da üstteki göz düğmesiyle hepsi birden görünür (seçim hatırlanır)."""
import datetime
import os
import threading

from PyQt6.QtCore import QObject, QPoint, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QGuiApplication
from PyQt6.QtWidgets import (QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu, QPushButton,
                             QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from ..collect import fmt, report
from ..config import CACHE_DIR, log_error, prefs, read_json, write_json
from ..i18n import t
from ..widgets import IconButton, IconLabel
from .base import Page

CACHE_FILE = os.path.join(CACHE_DIR, "system.json")
CACHE_VERSION = 1


def _fold(s):
    return (s or "").replace("İ", "i").replace("I", "ı").casefold()


class _Bridge(QObject):
    section = pyqtSignal(dict)
    done = pyqtSignal(dict)


class ValueLabel(QLabel):
    """Değer metni; kişisel bilgiyse gizli başlar, tıklayınca görünür."""

    def __init__(self, text, sensitive, page):
        super().__init__()
        self._text = text
        self.sensitive = sensitive
        self.page = page
        self.revealed = False
        self.setWordWrap(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.refresh()

    def hidden(self):
        return self.sensitive and not self.revealed and not self.page.show_personal

    def refresh(self):
        if self.hidden():
            self.setObjectName("HiddenValue")
            self.setText(t("hidden_value"))
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        else:
            self.setObjectName("RowValue")
            self.setText(self._text)
            self.unsetCursor()
            self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, e):
        if self.hidden() and e.button() == Qt.MouseButton.LeftButton:
            self.revealed = True
            self.refresh()
            return
        super().mousePressEvent(e)

    def full_text(self):
        return self._text


SECTION_ICONS = {"general": "computer", "cpu": "memory", "board": "board", "memory": "ram", "gpu": "gpu",
                 "display": "monitor_icon", "storage": "storage", "network": "network", "audio": "volume_up",
                 "usb": "usb", "bluetooth": "bluetooth", "battery": "battery", "net_conn": "network",
                 "net_wifi": "wifi", "net_path": "globe", "net_other": "ethernet", "net_router0": "hub", "net_router1": "storage",
                 "net_router2": "storage", "net_router3": "storage"}


def headline(sid, data):
    """Saf: kapalı kutucuğun alt satırı — bölümün en anlamlı tek değeri (kişisel olmayan)."""
    from ..collect import sysummary
    if not data:
        return ""
    rows = [r for r in data.get("rows", []) if not r.get("s") and r.get("v") not in (None, "", "None")]
    by = {r.get("k"): fmt.text(r.get("v")) for r in rows}
    if sid in ("general", "board") and by.get("lbl_model"):
        mfr = by.get("lbl_manufacturer", "")
        return f"{mfr} {by['lbl_model']}".strip() if mfr and mfr not in by["lbl_model"] else by["lbl_model"]
    if sid == "cpu" and by.get("lbl_cpu_name"):
        return sysummary.cpu_short(by["lbl_cpu_name"])
    groups = [fmt.text(g.get("title")) for g in data.get("groups", []) if g.get("title")]
    if sid == "memory" and by.get("lbl_installed") and groups:
        same = len(set(groups)) == 1
        return by["lbl_installed"] + " · " + (f"{len(groups)} × {groups[0]}" if same and len(groups) > 1
                                                else groups[0] if same else f"{len(groups)} × …")
    if sid == "battery":
        for g in data.get("groups", []):
            h = next((r for r in g.get("rows", []) if r.get("k") == "lbl_battery_health" and r.get("v")), None)
            if h:
                return f"{fmt.label(h)} {fmt.text(h['v'])}"
    if sid in ("gpu", "display", "storage", "network", "audio", "usb", "battery") and groups:
        return groups[0] + (f"  +{len(groups) - 1}" if len(groups) > 1 else "")
    if rows:
        return fmt.text(rows[0].get("v"))
    if groups:
        return groups[0] + (f"  +{len(groups) - 1}" if len(groups) > 1 else "")
    return ""


class ElideLabel(QLabel):
    """Tek satır; sığmayan metin "…" ile kısalır (tamamı ipucunda)."""

    def __init__(self, name):
        super().__init__()
        self._full = ""
        self.setObjectName(name)
        self.setMinimumWidth(40)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def set_full(self, text):
        self._full = text or ""
        self.setToolTip(self._full)
        self._elide()

    def _elide(self):
        self.setText(self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideRight, max(20, self.width())))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._elide()


class Tile(QFrame):
    """Kapalı bölüm: simge + ad + tek satır özet. Tıklayınca ayrıntı kartı hemen altında açılır."""

    def __init__(self, sid, page):
        super().__init__()
        self.sid = sid
        self.page = page
        self.setObjectName("SecTile")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(64)
        h = QHBoxLayout(self)
        h.setContentsMargins(14, 8, 10, 8)
        h.setSpacing(12)
        h.addWidget(IconLabel(SECTION_ICONS.get(sid, "info"), 20, "text"), 0, Qt.AlignmentFlag.AlignVCenter)
        v = QVBoxLayout()
        v.setSpacing(1)
        self.title = QLabel(t("sec_" + sid))
        self.title.setObjectName("TileTitle")
        v.addWidget(self.title)
        self.sub = ElideLabel("Secondary")
        v.addWidget(self.sub)
        h.addLayout(v, 1)
        self.chev_down = IconLabel("expand_more", 18, "text3")
        self.chev_up = IconLabel("expand_less", 18, "text2")
        h.addWidget(self.chev_down, 0, Qt.AlignmentFlag.AlignVCenter)
        h.addWidget(self.chev_up, 0, Qt.AlignmentFlag.AlignVCenter)
        self.set_open(False)

    def set_data(self, data):
        self.sub.set_full(headline(self.sid, data) or "—")

    def set_open(self, on):
        self.setProperty("open", bool(on))
        self.chev_down.setVisible(not on)
        self.chev_up.setVisible(bool(on))
        self.style().unpolish(self)
        self.style().polish(self)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.page.cards[self.sid].set_expanded(not self.page.cards[self.sid].expanded)
        super().mouseReleaseEvent(e)


class Card(QFrame):
    """Açık bölüm: başlık + Kopyala + kapat, satırlar (etiket: değer) ve alt gruplar (ör. her bellek modülü)."""

    def __init__(self, sid, page):
        super().__init__()
        self.sid = sid
        self.page = page
        self.data = None
        self.wanted = True                # arama süzgecine göre gösterilsin mi (TileGrid yerleştirir)
        self.closable = hasattr(page, "on_card_toggled")     # İnternet sekmesinin kartları hep açık
        self.expanded = sid in page.expanded if self.closable else True
        self.setObjectName("Card")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 10, 10, 14)
        v.setSpacing(2)
        head = QHBoxLayout()
        head.setSpacing(4)
        head.addWidget(IconLabel(SECTION_ICONS.get(sid, "info"), 20, "text"))
        head.addSpacing(4)
        self.title = QLabel(t("sec_" + sid))
        self.title.setObjectName("CardTitle")
        head.addWidget(self.title)
        head.addStretch(1)
        self.btn_copy = IconButton("copy", t("copy"), 32, 18)
        self.btn_copy.clicked.connect(self.copy)
        head.addWidget(self.btn_copy)
        self.btn_close = IconButton("expand_less", t("sys_less"), 32, 20)
        self.btn_close.clicked.connect(lambda _c=False: self.set_expanded(False))
        self.btn_close.setVisible(self.closable)
        head.addWidget(self.btn_close)
        v.addLayout(head)
        self.body = QWidget()
        self.body_lay = QVBoxLayout(self.body)
        self.body_lay.setContentsMargins(0, 2, 0, 0)
        self.body_lay.setSpacing(2)
        v.addWidget(self.body)
        self.blocks = []        # [(grup başlık widget'ı | None, başlık metni, [(etiket, değer)], ızgara)]
        self.values = []
        self.wraps = []         # grup blokları (sarmalayıcı) — genişliğe göre yan yana dizilir
        self._gcols = 0
        self.gw = None

    def set_data(self, data):
        if self.blocks and data == self.data:
            return              # tazeleme aynı veriyi getirdi: kartı yeniden kurma (sayfa kaymasın)
        self.data = data
        while self.body_lay.count():
            w = self.body_lay.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.blocks, self.values, self.wraps, self._gcols = [], [], [], 0
        if data.get("rows"):
            self._add_block(None, data["rows"])
        self.gw = QWidget()
        self.ggrid = QGridLayout(self.gw)
        self.ggrid.setContentsMargins(0, 0, 0, 0)
        self.ggrid.setHorizontalSpacing(28)
        self.ggrid.setVerticalSpacing(4)
        self.body_lay.addWidget(self.gw)
        for g in data.get("groups", []):
            self._add_block(g, g.get("rows", []))
        if not self.blocks:
            self._add_block(None, [fmt.row("lbl_status", None)], keep_empty=True)
        self._place_groups()
        self.apply_filter(self.page.filter_text)

    def _place_groups(self):
        """Grup bloklarını (her bellek modülü, her disk…) genişliğe göre 1–3 sütuna dizer."""
        if self.gw is None:
            return
        n = max(1, min(3, (self.width() - 40) // 420, len(self.wraps))) if self.width() > 0 else 1
        if n == self._gcols:
            return
        self._gcols = n
        for w in self.wraps:
            self.ggrid.removeWidget(w)
        for i, w in enumerate(self.wraps):
            self.ggrid.addWidget(w, i // n, i % n, Qt.AlignmentFlag.AlignTop)
        for c in range(3):
            self.ggrid.setColumnStretch(c, 1 if c < n else 0)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._place_groups()

    def _add_block(self, group, rows, keep_empty=False):
        head = None
        gtitle = ""
        if group is not None:
            head = QWidget()
            hl = QHBoxLayout(head)
            hl.setContentsMargins(0, 8, 0, 2)
            hl.setSpacing(8)
            gtitle = fmt.text(group.get("title"))
            if group.get("icon"):
                hl.addWidget(IconLabel(group["icon"], 18), 0, Qt.AlignmentFlag.AlignVCenter)
            lab = QLabel(gtitle)
            lab.setObjectName("GroupTitle")
            lab.setWordWrap(True)
            hl.addWidget(lab, 1)
            if group.get("badge"):
                b = QLabel(fmt.text(group["badge"]))
                b.setObjectName("Badge")
                hl.addWidget(b, 0, Qt.AlignmentFlag.AlignVCenter)
            wrap = QWidget()
            wl = QVBoxLayout(wrap)
            wl.setContentsMargins(0, 0, 0, 0)
            wl.setSpacing(2)
            wl.addWidget(head)
        grid_w = QWidget()
        grid = QGridLayout(grid_w)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(3)
        grid.setColumnStretch(1, 1)
        items = []
        for r in rows:
            if r.get("v") in (None, "") and not keep_empty:
                continue                 # boş satırları gösterme; raporda "—" olarak kalır
            lab = QLabel(fmt.label(r))
            lab.setObjectName("RowLabel")
            lab.setMinimumWidth(150)
            lab.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
            val = ValueLabel(fmt.text(r.get("v")), r.get("s") is True, self.page)
            n = grid.rowCount()
            grid.addWidget(lab, n, 0)
            grid.addWidget(val, n, 1)
            items.append((lab, val))
            self.values.append(val)
        if head is not None:
            wl.addWidget(grid_w)
            wl.addStretch(1)
            self.wraps.append(wrap)
        else:
            self.body_lay.addWidget(grid_w)
        if not items and head is None:
            grid_w.hide()
        self.blocks.append((head, gtitle, items, grid_w))

    def refresh_hidden(self):
        for v in self.values:
            v.refresh()

    def set_expanded(self, on, save=True):
        self.expanded = bool(on)
        if save:
            self.page.remember_expanded(self.sid, self.expanded)
        self.page.on_card_toggled(self)

    def apply_filter(self, text):
        """Arama yokken her şey görünür (kart açıksa). Aramada kart en az bir eşleşme içeriyorsa görünür kalır;
        bölüm adı eşleşirse hepsi görünür."""
        q = _fold(text.strip())
        self.btn_close.setVisible(self.closable and not q)
        if not q or q in _fold(self.title.text()):
            for head, _g, items, grid_w in self.blocks:
                if head:
                    head.show()
                grid_w.setVisible(bool(items) or head is None)
                for lab, val in items:
                    lab.show()
                    val.show()
            self.wanted = True
            return True
        any_hit = False
        for head, gtitle, items, grid_w in self.blocks:
            group_hit = bool(gtitle) and q in _fold(gtitle)
            hits = 0
            for lab, val in items:
                hit = group_hit or q in _fold(lab.text()) or (not val.hidden() and q in _fold(val.full_text()))
                lab.setVisible(hit)
                val.setVisible(hit)
                hits += hit
            show = group_hit or hits > 0
            if head:
                head.setVisible(show)
            grid_w.setVisible(show and bool(items))
            any_hit = any_hit or show
        self.wanted = any_hit
        return any_hit

    def copy(self):
        if not self.data:
            return
        sec = self.data
        if not self.page.show_personal:          # görünmeyen kişisel bilgiler panoya da gitmesin
            sec = report._strip({"sections": [self.data]}, only_hidden=True)["sections"][0]
        QGuiApplication.clipboard().setText(report.section_text(sec, t))
        self.page.flash(t("copied"))


class SummaryCard(QFrame):
    """Tek ekranlık özet: kutucuklar (bilgisayar, işlemci, bellek, ekran kartı, depolama, Windows, pil, çalışma
    süresi) + üreticinin destek sayfası. Genişliğe göre 2–4 sütun."""

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.tiles = []
        self.support_url = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        head = QHBoxLayout()
        head.setSpacing(4)
        title = QLabel(t("sys_summary"))
        title.setObjectName("SectionHead")
        head.addWidget(title)
        head.addStretch(1)
        self.btn_support = QPushButton(t("sys_support"))
        self.btn_support.setObjectName("Pill")
        self.btn_support.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_support.clicked.connect(self._open_support)
        self.btn_support.hide()
        head.addWidget(self.btn_support)
        v.addLayout(head)
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(10)
        self.grid.setVerticalSpacing(10)
        v.addLayout(self.grid)
        self._cols = 0
        self._items = []

    def set_tiles(self, tiles):
        if tiles == self.tiles:
            return
        self.tiles = tiles
        self._build()

    def _build(self):
        for w in self._items:
            w.setParent(None)
            w.deleteLater()
        self._items = []
        for tl in self.tiles:
            w = QFrame()
            w.setObjectName("SumTile")
            w.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            lay = QVBoxLayout(w)
            lay.setContentsMargins(14, 10, 14, 12)
            lay.setSpacing(2)
            top = QHBoxLayout()
            top.setSpacing(6)
            top.addWidget(IconLabel(tl["icon"], 16, "text2"))
            cap = QLabel(tl["title"])
            cap.setObjectName("Secondary")
            top.addWidget(cap, 1)
            lay.addLayout(top)
            val = QLabel(tl["value"])
            val.setObjectName("SumValue")
            val.setWordWrap(True)
            val.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            lay.addWidget(val)
            if tl.get("sub"):
                sub_ = QLabel(tl["sub"])
                sub_.setObjectName("Secondary")
                sub_.setWordWrap(True)
                lay.addWidget(sub_)
            lay.addStretch(1)
            self._items.append(w)
        self._cols = 0
        self._place()

    def _place(self):
        cols = max(2, min(4, self.width() // 270)) if self.width() > 0 else 3
        if cols == self._cols:
            return
        self._cols = cols
        for w in self._items:
            self.grid.removeWidget(w)
        for i, w in enumerate(self._items):
            self.grid.addWidget(w, i // cols, i % cols)
        for c in range(4):
            self.grid.setColumnStretch(c, 1 if c < cols else 0)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._place()

    def set_support(self, key):
        from ..collect import brands
        b = brands.info(key) if key else None
        self.support_url = b["url"] if b and b.get("url") else None
        self.btn_support.setVisible(bool(self.support_url))
        if self.support_url:
            self.btn_support.setToolTip(t("sys_support_tip", b=b["name"], u=self.support_url))

    def _open_support(self):
        if self.support_url:
            from .. import actions
            actions.open_url(self.support_url)


class CardColumns(QWidget):
    """Kartları genişliğe göre 1 ya da 2 sütuna yerleştirir (kısa sütuna ekleyerek)."""

    def __init__(self):
        super().__init__()
        self.cards = []
        self.lay = QHBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(14)
        self.cols = []
        self._ncols = 0
        self._key = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self.relayout)

    def set_cards(self, cards):
        self.cards = cards
        self._ncols = 0
        self.relayout(force=True)

    def schedule(self):
        self._timer.start()

    def relayout(self, force=False):
        """Kartlar sütunlara dağıtılır; görünürlük Card.wanted'dan gelir (arama süzgeci). Sütun sayısı ve görünen
        kartlar aynıysa yerleşim korunur: veri tazelenince kartlar sütun değiştirip sayfayı kaydırmasın."""
        n = 2 if self.width() >= 980 else 1
        key = (n, tuple(id(c) for c in self.cards if c.wanted))
        if not force and key == self._key:
            return
        self._key = key
        for c in self.cards:
            c.setParent(self)               # eski sütunlardan çıkar (sütunlar silinirken kartlar silinmesin)
            c.hide()
        while self.lay.count():
            item = self.lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.cols = []
        for _ in range(n):
            w = QWidget()
            v = QVBoxLayout(w)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(14)
            self.cols.append((v, [0]))
            self.lay.addWidget(w, 1)
        for c in self.cards:
            if not c.wanted:
                continue
            v, h = min(self.cols, key=lambda x: x[1][0])
            v.addWidget(c)
            c.show()
            h[0] += max(c.sizeHint().height(), 60) + 14
        for v, _h in self.cols:
            v.addStretch(1)
        self._ncols = n

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if (2 if self.width() >= 980 else 1) != self._ncols:   # sütun sayısı değişince
            self.schedule()


class TileGrid(QWidget):
    """Bölüm kutucukları ızgarası (genişliğe göre 2–4 sütun). Açık bölümün kartı, kutucuğunun bulunduğu sıranın hemen
    altında tam genişlikte durur; kutucuklar yer değiştirmez. Arama yapılırken kutucuklar gizlenir, eşleşen kartlar
    alt alta görünür."""

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.tiles = {}
        self.cards = {}
        self.order = []
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(10)
        self.grid.setVerticalSpacing(10)
        self._key = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self.relayout)

    def set_items(self, order, tiles, cards):
        self.order, self.tiles, self.cards = list(order), tiles, cards
        for w in list(tiles.values()) + list(cards.values()):
            w.setParent(self)
            w.hide()
        self.relayout(force=True)

    def cols(self):
        return max(2, min(4, self.width() // 270)) if self.width() > 0 else 3

    def schedule(self):
        self._timer.start()

    def relayout(self, force=False):
        searching = bool(self.page.filter_text.strip())
        sids = [s for s in self.order if self.cards[s].data is not None or not searching]
        if searching:
            sids = [s for s in sids if self.cards[s].wanted]
        n = self.cols()
        key = (n, searching, tuple(sids), tuple(s for s in sids if self.cards[s].expanded))
        if not force and key == self._key:
            return
        self._key = key
        while self.grid.count():
            self.grid.takeAt(0)
        for w in list(self.tiles.values()) + list(self.cards.values()):
            w.hide()
        row = 0
        if searching:
            for s in sids:
                self.grid.addWidget(self.cards[s], row, 0, 1, n)
                self.cards[s].show()
                row += 1
        else:
            for i in range(0, len(sids), n):
                chunk = sids[i:i + n]
                for j, s in enumerate(chunk):
                    tl = self.tiles[s]
                    tl.set_open(self.cards[s].expanded)
                    self.grid.addWidget(tl, row, j)
                    tl.show()
                row += 1
                for s in chunk:
                    if self.cards[s].expanded:
                        self.grid.addWidget(self.cards[s], row, 0, 1, n)
                        self.cards[s].show()
                        row += 1
        for c in range(4):
            self.grid.setColumnStretch(c, 1 if c < n else 0)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.cols() != (self._key[0] if self._key else 0):
            self.schedule()


class SystemPage(Page):
    key = "system"
    icon = "desktop"

    def build(self):
        from ..collect.system import SECTIONS
        self.show_personal = bool(prefs.get("system_show_personal", False))
        self.expanded = set(prefs.get("system_expanded", []) or [])
        self.data = None
        self._running = False
        self._bridge = _Bridge()
        self._bridge.section.connect(self._on_section)
        self._bridge.done.connect(self._on_done)

        bar = QHBoxLayout()
        bar.setSpacing(6)
        self.status = QLabel("")
        self.status.setObjectName("Secondary")
        bar.addWidget(self.status, 1)
        self.btn_fold = IconButton("expand_more", "", 36, 20)
        self.btn_fold.clicked.connect(self.toggle_all)
        bar.addWidget(self.btn_fold)
        self.btn_eye = IconButton("visibility", "", 36, 20)
        self.btn_eye.clicked.connect(self.toggle_personal)
        bar.addWidget(self.btn_eye)
        self.btn_refresh = IconButton("refresh", t("refresh"), 36, 20)
        self.btn_refresh.clicked.connect(self.refresh)
        bar.addWidget(self.btn_refresh)
        self.btn_export = QPushButton(t("export"))
        self.btn_export.setObjectName("Pill")
        self.btn_export.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export.clicked.connect(self.show_export_menu)
        bar.addWidget(self.btn_export)
        self.root.addLayout(bar)
        self.root.addSpacing(6)

        self.summary = SummaryCard(self)
        self.summary.hide()
        self.cards = {sid: Card(sid, self) for sid in SECTIONS}
        self.tiles = {sid: Tile(sid, self) for sid in SECTIONS}
        self.details_head = QLabel(t("sys_details"))
        self.details_head.setObjectName("SectionHead")
        self.columns = TileGrid(self)
        self.columns.set_items(SECTIONS, self.tiles, self.cards)
        self.no_match = QLabel(t("no_match"))
        self.no_match.setObjectName("EmptyHint")
        self.no_match.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.no_match.hide()
        inner = QWidget()
        iv = QVBoxLayout(inner)
        iv.setContentsMargins(0, 0, 8, 12)
        iv.setSpacing(10)
        iv.addWidget(self.summary)
        iv.addSpacing(10)
        iv.addWidget(self.details_head)
        iv.addWidget(self.no_match)
        iv.addWidget(self.columns)
        iv.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(inner)
        self.scroll = scroll
        self.root.addWidget(scroll, 1)
        self._update_eye()
        self._update_fold()

        self._flash_timer = QTimer(self)
        self._flash_timer.setSingleShot(True)
        self._flash_timer.timeout.connect(self._restore_status)
        self._status_text = ""

        self._balanced = False
        cached = read_json(CACHE_FILE)
        if cached and cached.get("cache_version") == CACHE_VERSION and cached.get("sections"):
            self._apply(cached)
            self._set_status(t("cached_at", t=self._when(cached.get("collected"))))
        self._started = False

    # ------------------------------------------------------------------ aç-kapa
    def jump(self, sid):
        """Bölüme git: kartı açar ve sayfayı kartın başına kaydırır."""
        if sid == "summary":
            self.scroll.verticalScrollBar().setValue(0)
            return
        card = self.cards.get(sid)
        if card is None:
            return
        if not card.expanded and not self.filter_text.strip():
            card.set_expanded(True)

        def go():
            y = card.mapTo(self.scroll.widget(), QPoint(0, 0)).y()
            self.scroll.verticalScrollBar().setValue(max(0, y - 80))
        QTimer.singleShot(0, go)

    def on_card_toggled(self, card):
        self.columns.relayout()
        if card.expanded:                       # açılan kartın başı görünmüyorsa görünür alana getir
            def go():
                bar = self.scroll.verticalScrollBar()
                y = card.mapTo(self.scroll.widget(), QPoint(0, 0)).y()
                view = self.scroll.viewport().height()
                if not bar.value() <= y <= bar.value() + view - 160:
                    bar.setValue(max(0, y - 80))           # kutucuk sırası da görünür kalsın
            QTimer.singleShot(0, go)

    def remember_expanded(self, sid, on):
        if on:
            self.expanded.add(sid)
        else:
            self.expanded.discard(sid)
        prefs.set("system_expanded", sorted(self.expanded))
        self._update_fold()

    def toggle_all(self):
        on = not self._all_open()
        self.expanded = set(self.cards) if on else set()
        prefs.set("system_expanded", sorted(self.expanded))
        for c in self.cards.values():
            c.expanded = on
        self.columns.relayout()
        self._update_fold()

    def _all_open(self):
        return all(c.expanded for c in self.cards.values() if c.data is not None)

    def _update_fold(self):
        on = self._all_open()
        self.btn_fold.set_icon_name("expand_less" if on else "expand_more")
        self.btn_fold.setToolTip(t("sys_collapse_all") if on else t("sys_expand_all"))

    def _update_summary(self):
        from ..collect import sysummary
        if not self.data:
            return
        try:
            tiles = sysummary.summary(self.data, t, sysummary.live_values())
        except Exception as e:
            log_error(f"system summary: {e!r}")
            tiles = []
        self.summary.set_tiles(tiles)
        self.summary.setVisible(bool(tiles) and not self.filter_text.strip())
        try:
            from ..collect import brands, system
            g = next((s for s in self.data.get("sections", []) if s.get("id") == "general"), {})
            rows = {r.get("k"): r.get("v") for r in g.get("rows", [])}
            mfr = rows.get("lbl_manufacturer")
            mfr = None if system.generic(mfr) else mfr
            self.summary.set_support(brands.detect(name=rows.get("lbl_model"), manufacturer=mfr))
        except Exception as e:
            log_error(f"system support: {e!r}")

    # ------------------------------------------------------------------ veri
    def on_shown(self):
        self._update_summary()
        if not self._started:
            self._started = True
            self.refresh()

    def refresh(self):
        if self._running:
            return
        self._running = True
        self.btn_refresh.setEnabled(False)
        if self.data is None:
            self._set_status(t("refreshing"))

        def work():
            from ..collect import system
            try:
                data = system.collect(progress=lambda s: self._bridge.section.emit(s))
            except Exception as e:
                log_error(f"system.collect: {e!r}")
                data = {}
            self._bridge.done.emit(data)
        threading.Thread(target=work, name="mergen-system", daemon=True).start()

    def _on_section(self, s):
        card = self.cards.get(s.get("id"))
        if card is not None:
            card.set_data(s)
            self.tiles[card.sid].set_data(s)
            self.columns.schedule()

    def _on_done(self, data):
        self._running = False
        self.btn_refresh.setEnabled(True)
        if not data.get("sections"):
            return
        self.data = data
        if not self._balanced:          # önbellek yoktu: kartlar boşken dizilmişti, bir kez dengele
            self._balanced = True
            self.columns.relayout(force=True)
        self._update_summary()
        self._set_status(t("updated_at", t=self._when(data.get("collected")),
                           s=str(data.get("seconds", "")).replace(".", ",")))
        try:
            write_json(CACHE_FILE, dict(data, cache_version=CACHE_VERSION))
        except OSError as e:
            log_error(f"system cache: {e!r}")
        self._apply_filter()

    def _apply(self, data):
        self.data = data
        for s in data.get("sections", []):
            if s.get("id") in self.cards:
                self.cards[s["id"]].set_data(s)
                self.tiles[s["id"]].set_data(s)
        self._balanced = True
        self.columns.relayout(force=True)
        self._update_summary()

    @staticmethod
    def _when(iso):
        try:
            d = datetime.datetime.fromisoformat(iso)
            return d.strftime("%d.%m.%Y %H:%M")
        except (TypeError, ValueError):
            return "—"

    # ------------------------------------------------------------------ durum satırı
    def _set_status(self, text):
        self._status_text = text
        if not self._flash_timer.isActive():
            self.status.setText(text)

    def flash(self, text):
        self.status.setText(text)
        self._flash_timer.start(1800)

    def _restore_status(self):
        self.status.setText(self._status_text)

    # ------------------------------------------------------------------ kişisel bilgiler
    def toggle_personal(self):
        self.show_personal = not self.show_personal
        prefs.set("system_show_personal", self.show_personal)
        self._update_eye()
        for c in self.cards.values():
            c.refresh_hidden()
        self._apply_filter()

    def _update_eye(self):
        on = self.show_personal
        self.btn_eye.set_icon_name("visibility_off" if on else "visibility")
        self.btn_eye.setToolTip(t("hide_personal") if on else t("show_personal"))

    # ------------------------------------------------------------------ arama
    def set_filter(self, text):
        super().set_filter(text)
        self._apply_filter()

    def _apply_filter(self):
        any_visible = False
        for c in self.cards.values():
            if c.data is None:
                c.wanted = not self.filter_text.strip()
                continue
            any_visible = c.apply_filter(self.filter_text) or any_visible
        q = bool(self.filter_text.strip())
        self.no_match.setVisible(q and not any_visible and self.data is not None)
        self.summary.setVisible(bool(self.summary.tiles) and not q)
        self.details_head.setVisible(not q)
        self.columns.relayout()
        self.columns.relayout()
        self._update_fold()

    # ------------------------------------------------------------------ dışa aktarım
    def show_export_menu(self):
        m = QMenu(self)
        for kind in ("txt", "html", "json"):
            m.addAction(t("export_" + kind)).triggered.connect(lambda _c=False, k=kind: self.export(k))
        m.addSeparator()
        strip = QAction(t("export_strip"), m)
        strip.setCheckable(True)
        strip.setChecked(bool(prefs.get("export_strip", True)))
        strip.toggled.connect(lambda on: prefs.set("export_strip", on))
        m.addAction(strip)
        b = self.btn_export
        m.exec(b.mapToGlobal(b.rect().bottomLeft()))

    def export(self, kind):
        if not self.data:
            return
        docs = os.path.join(os.path.expanduser("~"), "Documents")
        name = f"mergen-{datetime.date.today():%Y%m%d}.{kind}"
        path, _ = QFileDialog.getSaveFileName(self, t("export"), os.path.join(docs, name),
                                              f"{kind.upper()} (*.{kind})")
        if not path:
            return
        try:
            report.write(path, kind, self.data, t, strip=bool(prefs.get("export_strip", True)))
            self.flash(t("export_done", p=os.path.basename(path)))
        except OSError as e:
            self.flash(t("export_failed", e=e.strerror or str(e)))
