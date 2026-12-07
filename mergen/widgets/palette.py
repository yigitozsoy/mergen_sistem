"""Komut paleti (Ctrl+K): tüm sayfa, alt sekme ve eylemlerde arar; Enter açar, Esc kapatır.

Girdiler nav.entries() (sayfa / sekme) + pencerenin verdiği eylemler; eşleştirme nav.search()."""
from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                             QVBoxLayout, QWidget)

from .. import nav
from ..i18n import t
from . import IconLabel

KIND_ICON = {"page": "apps", "tab": "chevron_right", "action": "bolt"}


class CommandPalette(QDialog):
    def __init__(self, parent, items, run):
        """items: [{kind, title, sub, words, …}]; run(item) seçileni uygular."""
        super().__init__(parent)
        self.items = items
        self.run = run
        self.chosen = None
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Popup)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        box = QFrame()
        box.setObjectName("Palette")
        box.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        outer.addWidget(box)
        v = QVBoxLayout(box)
        v.setContentsMargins(10, 10, 10, 10)
        v.setSpacing(8)
        self.edit = QLineEdit()
        self.edit.setObjectName("PaletteEdit")
        self.edit.setPlaceholderText(t("palette_hint"))
        self.edit.textChanged.connect(self.refilter)
        self.edit.installEventFilter(self)
        v.addWidget(self.edit)
        self.list = QListWidget()
        self.list.setObjectName("PaletteList")
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.itemActivated.connect(self._activate)
        self.list.itemClicked.connect(self._activate)
        v.addWidget(self.list, 1)
        self.empty = QLabel(t("palette_none"))
        self.empty.setObjectName("EmptyHint")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.hide()
        v.addWidget(self.empty)
        self.setFixedWidth(600)
        self.refilter("")

    def place(self):
        p = self.parentWidget()
        if p is not None:
            g = p.geometry()
            w = min(640, max(420, g.width() - 120))
            self.setFixedWidth(w)
            self.adjustSize()
            self.move(g.x() + (g.width() - w) // 2, g.y() + 70)

    def refilter(self, text):
        self.list.clear()
        found = nav.search(self.items, text)
        for it in found:
            li = QListWidgetItem()
            li.setData(Qt.ItemDataRole.UserRole, it)
            w = QWidget()
            h = QHBoxLayout(w)
            h.setContentsMargins(10, 6, 10, 6)
            h.setSpacing(10)
            h.addWidget(IconLabel(it.get("icon") or KIND_ICON.get(it["kind"], "info"), 18, "text2"))
            title = QLabel(it["title"])
            title.setObjectName("RowValue")
            h.addWidget(title)
            h.addStretch(1)
            if it.get("sub"):
                sub = QLabel(it["sub"])
                sub.setObjectName("Secondary")
                h.addWidget(sub)
            li.setSizeHint(w.sizeHint())
            self.list.addItem(li)
            self.list.setItemWidget(li, w)
        self.empty.setVisible(not found)
        self.list.setVisible(bool(found))
        if found:
            self.list.setCurrentRow(0)
        rows = sum(self.list.sizeHintForRow(i) for i in range(min(self.list.count(), 10)))
        self.list.setFixedHeight(max(40, rows + 4))
        self.adjustSize()

    def eventFilter(self, obj, e):
        if obj is self.edit and e.type() == QEvent.Type.KeyPress:
            k = e.key()
            if k in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                n = self.list.count()
                if n:
                    r = self.list.currentRow() + (1 if k == Qt.Key.Key_Down else -1)
                    self.list.setCurrentRow(max(0, min(n - 1, r)))
                return True
            if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                it = self.list.currentItem()
                if it is not None:
                    self._activate(it)
                return True
            if k == Qt.Key.Key_Escape:
                self.reject()
                return True
        return super().eventFilter(obj, e)

    def _activate(self, li):
        self.chosen = li.data(Qt.ItemDataRole.UserRole)
        self.accept()
        try:
            self.run(self.chosen)
        except Exception as e:
            from ..config import log_error
            log_error(f"palette: {e!r}")
