"""Ortak küçük arayüz parçaları."""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QLabel, QPushButton, QToolButton

from ..theme import theme


class IconButton(QToolButton):
    def __init__(self, name, tip="", size=40, icon_size=22, role="text", parent=None, checkable=False):
        super().__init__(parent)
        self.setObjectName("IconBtn")
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCheckable(checkable)
        self.setToolTip(tip)
        self._icon_size = icon_size
        self._role = role
        theme.icon(self, name, role, icon_size)

    def set_icon_name(self, name, role=None):
        theme.icon(self, name, role or self._role, self._icon_size)


class Chip(QPushButton):
    def __init__(self, text, parent=None, checkable=True):
        super().__init__(text, parent)
        self.setObjectName("Chip")
        self.setCheckable(checkable)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)


class IconLabel(QLabel):
    """Temaya duyarlı küçük simge (kart / grup başlıklarında)."""

    def __init__(self, name, size=18, role="text2", parent=None):
        super().__init__(parent)
        self._spec = (name, size, role)
        self.setFixedSize(size, size)

        def _apply(w):
            from .. import icons
            from ..theme import color
            n, sz, r = w._spec
            w.setPixmap(icons.pixmap(n, color(r), sz))
        theme.bind(self, _apply)
