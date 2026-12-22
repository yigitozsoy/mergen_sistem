"""mergen görünümü. Paletler, tema çeşitleri ve vurgular yazıt / tamga (palette.py) ile BİREBİR aynıdır;
renkleri burada değiştirme, ailenin hepsinde birlikte değiştir."""
import re
import weakref

from PyQt6.QtCore import QObject, QSize, Qt, pyqtSignal
from PyQt6.QtWidgets import QApplication

from . import icons
from .config import prefs

ACCENTS = {
    "gray": "#c4c4c4",
    "red": "#ff0033",
    "blue": "#3ea6ff",
    "green": "#2ecc71",
    "orange": "#ff8a1f",
    "pink": "#ff4fa3",
    "teal": "#1fc7b6",
}


PALETTES = {
    "dark": {
        "bg": "#000000",        # AMOLED siyah
        "bg2": "#000000",
        "surface": "#272727",
        "surface_hover": "#3f3f3f",
        "card": "#212121",
        "text": "#f1f1f1",
        "text2": "#aaaaaa",
        "text3": "#717171",
        "divider": "rgba(255,255,255,0.10)",
        "hover": "rgba(255,255,255,0.10)",
        "pressed": "rgba(255,255,255,0.18)",
        "selected": "rgba(255,255,255,0.14)",
        "chip_active_bg": "#f1f1f1",
        "chip_active_fg": "#0f0f0f",
        "input_bg": "#121212",
        "input_border": "#303030",
        "button_bg": "#f1f1f1",
        "button_fg": "#0f0f0f",
        "scroll": "rgba(255,255,255,0.22)",
        "grid": "rgba(255,255,255,0.16)",
        "dock": "rgba(33,33,33,0.96)",
    },
    "light": {
        "bg": "#ffffff",
        "bg2": "#f9f9f9",
        "surface": "#f2f2f2",
        "surface_hover": "#e5e5e5",
        "card": "#ffffff",
        "text": "#0f0f0f",
        "text2": "#606060",
        "text3": "#909090",
        "divider": "rgba(0,0,0,0.10)",
        "hover": "rgba(0,0,0,0.05)",
        "pressed": "rgba(0,0,0,0.10)",
        "selected": "rgba(0,0,0,0.07)",
        "chip_active_bg": "#0f0f0f",
        "chip_active_fg": "#ffffff",
        "input_bg": "#ffffff",
        "input_border": "#d3d3d3",
        "button_bg": "#0f0f0f",
        "button_fg": "#ffffff",
        "scroll": "rgba(0,0,0,0.25)",
        "grid": "rgba(0,0,0,0.17)",
        "dock": "rgba(255,255,255,0.97)",
    },
}

# Tema çeşitleri: yalnızca Windows 11 Mica karanlık ve aydınlık (yazıt / kamug ile birebir aynı)
VARIANTS = {
    "mica": ("Karanlık", "Dark", "dark", {
        "bg": "#202020", "bg2": "#202020", "surface": "#2b2b2b", "surface_hover": "#363636", "card": "#2b2b2b",
        "text": "#f3f3f3", "text2": "#a8a8a8", "text3": "#7c7c7c", "divider": "rgba(255,255,255,0.07)",
        "input_bg": "#1d1d1d", "input_border": "#3a3a3a", "selected": "rgba(255,255,255,0.09)",
        "hover": "rgba(255,255,255,0.06)", "pressed": "rgba(255,255,255,0.04)",
        "dock": "rgba(43,43,43,0.96)", "grid": "rgba(255,255,255,0.12)"}),
    "mica_light": ("Aydınlık", "Light", "light", {
        "bg": "#f3f3f3", "bg2": "#f3f3f3", "surface": "#fbfbfb", "surface_hover": "#eaeaea", "card": "#fbfbfb",
        "text": "#1b1b1b", "text2": "#5d5d5d", "text3": "#8a8a8a", "divider": "rgba(0,0,0,0.07)",
        "input_bg": "#ffffff", "input_border": "#e1e1e1", "hover": "rgba(0,0,0,0.045)",
        "pressed": "rgba(0,0,0,0.025)", "selected": "rgba(0,0,0,0.06)",
        "dock": "rgba(251,251,251,0.97)", "grid": "rgba(0,0,0,0.13)"}),
}
_LIGHT_LEGACY = {"light", "white", "light_gray", "cream", "ice", "mint"}


def accent() -> str:
    v = str(prefs.get("accent", "gray") or "gray")
    if re.fullmatch(r"#[0-9a-fA-F]{6}", v):
        return v.lower()
    return ACCENTS.get(v, ACCENTS["gray"])


def current_variant() -> str:
    v = prefs.get("theme", "mica")
    if v in VARIANTS:
        return v
    return "mica_light" if v in _LIGHT_LEGACY else "mica"


def fluent_style() -> bool:
    """Yeni Windows 11 (Fluent) tasarım dili (yazıt / kamug ile ortak)."""
    return True


def current_name() -> str:
    """Tema ailesi: "dark" veya "light"."""
    return VARIANTS[current_variant()][2]


def is_dark() -> bool:
    return current_name() == "dark"


def variant_label(v):
    name = VARIANTS[v]
    return name[1] if prefs.get("language", "tr") == "en" else name[0]


def pal() -> dict:
    v = VARIANTS[current_variant()]
    d = dict(PALETTES[v[2]])
    d.update(v[3])
    return d


def color(role: str) -> str:
    if role == "accent":
        return accent()
    if role == "white":
        return "#ffffff"
    return pal().get(role, role)


def qcolor(role: str):
    """Rol adını (veya #hex / rgba(...) metnini) QColor'a çevirir."""
    from PyQt6.QtGui import QColor
    c = color(role)
    m = re.match(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*([\d.]+))?\s*\)", c)
    if m:
        r, g, b = (int(m.group(i)) for i in (1, 2, 3))
        a = float(m.group(4)) if m.group(4) is not None else 1.0
        return QColor(r, g, b, int(round(a * 255 if a <= 1 else a)))
    return QColor(c)


def tinted_logo(height: int, dpr: float = 1.0, role: str = "text"):
    """Logoyu (beyaz, saydam PNG) tema metin rengine boyar."""
    from PyQt6.QtGui import QPixmap, QPainter
    from .config import asset
    pm = QPixmap(asset("logo.png"))
    if pm.isNull():
        return pm
    pm = pm.scaledToHeight(int(height * dpr), Qt.TransformationMode.SmoothTransformation)
    out = QPixmap(pm.size())
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.drawPixmap(0, 0, pm)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    p.fillRect(out.rect(), qcolor(role))
    p.end()
    out.setDevicePixelRatio(dpr)
    return out


# ---- Windows 11 (Fluent) tek tip ölçüler: 4 px denetim köşeleri, 8 px kart / menü köşeleri.
H_CTRL = 30          # düğme, çip, tek satır giriş, açılır liste
H_BIG = 32           # Pill, birincil düğme
R_CTRL = 4
R_BIG = 4
R_CARD = 8           # kart, menü, açılır panel, çok satırlı metin kutusu
R_SMALL = 4          # onay kutusu, ipucu, küçük rozet
R_BADGE = 4          # rozet


def _lum(hex_color):
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def on_accent(acc=None) -> str:
    """Vurgu renginin üstündeki yazı / tik rengi (gri vurguda koyu, renkli vurguda beyaz)."""
    return "#0f0f0f" if _lum(acc or accent()) > 0.55 else "#ffffff"


def glyph_image(kind, fg) -> str:
    """Stil sayfası için küçük simge (stil sayfası yalnızca dosya yolu kabul eder): "check" onay tiki, "down" açılır
    liste oku. Önbellekte tür + renk başına bir PNG; 2x çizilir, Qt kutuya küçülterek sığdırır."""
    import os
    from PyQt6.QtCore import QPointF
    from PyQt6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
    from .config import CACHE_DIR
    path = os.path.join(CACHE_DIR, f"{kind}_{fg.lstrip('#')}.png")
    if not os.path.exists(path):
        try:
            os.makedirs(CACHE_DIR, exist_ok=True)
            img = QImage(36, 36, QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(Qt.GlobalColor.transparent)
            p = QPainter(img)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            pen = QPen(QColor(fg), 4.2 if kind == "check" else 3.4)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            pts = [(8.5, 18.5), (15, 25), (27.5, 11)] if kind == "check" else [(9, 13), (18, 22), (27, 13)]
            path_ = QPainterPath(QPointF(*pts[0]))
            for pt in pts[1:]:
                path_.lineTo(*pt)
            p.drawPath(path_)
            p.end()
            img.save(path, "PNG")
        except Exception:
            return ""
    return path.replace("\\", "/")


def stylesheet() -> str:
    c = pal()
    dark = is_dark()
    acc = accent()
    tick = glyph_image("check", on_accent(acc))
    tick_css = f"image: url({tick});" if tick else ""
    down = glyph_image("down", c["text2"])
    stroke = "rgba(255,255,255,0.06)" if dark else "rgba(0,0,0,0.06)"
    ctrl = "rgba(255,255,255,0.055)" if dark else "rgba(255,255,255,0.72)"
    ctrl_hover = "rgba(255,255,255,0.095)" if dark else "rgba(249,249,249,0.55)"
    ctrl_border = "rgba(255,255,255,0.08)" if dark else "rgba(0,0,0,0.08)"
    card_bg = "#272727" if dark else "#fafafa"
    return f"""
* {{
    font-family: "Segoe UI Variable Text", "Segoe UI";
    font-size: 12px;
    outline: none;
}}
QMainWindow, #Root {{ background: {c['bg']}; color: {c['text']}; }}
QWidget {{ color: {c['text']}; }}
QToolTip {{
    background: rgba(97,97,97,0.92); color: #ffffff; border: none;
    padding: 5px 8px; border-radius: {R_SMALL}px; font-size: 12px;
}}
#TitleBar {{ background: {c['bg']}; border: none; }}
#TitleText {{ font-size: 12px; font-weight: 400; color: {c['text']}; background: transparent; }}
QPushButton#CommandBtn {{
    background: {ctrl}; color: {c['text']}; border: 1px solid {ctrl_border}; border-radius: {R_CTRL}px;
    padding: 0px 11px 0px 9px; min-height: 28px; max-height: 28px; font-size: 12px; font-weight: 400;
}}
QPushButton#CommandBtn:hover {{ background: {ctrl_hover}; }}
QPushButton#CommandBtn:pressed {{ background: {c['pressed']}; }}
#StatusBar {{ background: {c['bg']}; border: none; }}
QLabel#StatusText {{ color: {c['text2']}; font-size: 12px; }}

QToolButton#IconBtn {{ background: transparent; border: none; border-radius: {R_CTRL}px; padding: 0px; }}
QToolButton#IconBtn:hover {{ background: {c['hover']}; }}
QToolButton#IconBtn:pressed {{ background: {c['pressed']}; }}
QToolButton#IconBtn:checked {{ background: {c['selected']}; }}
QToolButton#WinBtn {{ background: transparent; border: none; border-radius: 0px; }}
QToolButton#WinBtn:hover {{ background: {c['hover']}; }}
QToolButton#WinClose {{ background: transparent; border: none; border-radius: 0px; }}
QToolButton#WinClose:hover {{ background: #e81123; }}

#SearchBox {{
    background: {ctrl}; border: 1px solid {ctrl_border}; border-bottom: 1px solid {c['text3']};
    border-radius: {R_CTRL}px; padding: 0px 10px; font-size: 12px; color: {c['text']};
    selection-background-color: #3ea6ff;
}}
#SearchBox:focus {{ background: {c['input_bg']}; border: 1px solid {ctrl_border}; border-bottom: 2px solid {acc}; }}

#SideBar {{ background: {card_bg}; border: 1px solid {stroke}; border-radius: 10px; }}
QToolButton#NavBtn {{
    background: transparent; border: none; border-radius: {R_CTRL}px;
    padding: 8px 0px 6px 0px; font-size: 10px; color: {c['text2']};
}}
QToolButton#NavBtn:hover {{ background: {c['hover']}; color: {c['text']}; }}
QToolButton#NavBtn:checked {{ background: transparent; color: {c['text']}; font-weight: 600; }}

#Secondary {{ color: {c['text2']}; font-size: 12px; }}
#EmptyHint {{ color: {c['text3']}; font-size: 13px; }}
#Card {{ background: {card_bg}; border: 1px solid {stroke}; border-radius: {R_CARD}px; }}
#Divider {{ background: {c['divider']}; }}
#CardTitle {{ font-size: 14px; font-weight: 600; }}
#GroupTitle {{ font-size: 12px; font-weight: 600; color: {c['text2']}; padding-top: 6px; }}
#RowTitle {{ font-size: 13px; font-weight: 600; color: {c['text']}; }}
#Badge {{
    background: {ctrl}; color: {c['text2']}; border: 1px solid {stroke}; border-radius: {R_BADGE}px;
    padding: 1px 8px; font-size: 11px; font-weight: 600;
}}
#RowLabel {{ color: {c['text2']}; }}
#RowValue {{ color: {c['text']}; selection-background-color: #3ea6ff; }}
#HiddenValue {{ color: {c['text3']}; }}
#HiddenValue:hover {{ color: {c['text2']}; }}

#PerfTile {{ background: transparent; border: none; border-radius: {R_CTRL}px; }}
#PerfTile:hover {{ background: {c['hover']}; }}
#PerfTile[selected="true"] {{ background: {c['selected']}; }}
#TileTitle {{ font-size: 13px; font-weight: 600; }}
#StatValue {{ font-size: 16px; font-weight: 500; }}
QTreeView, QListView, QTableView {{
    background: transparent; color: {c['text']}; border: none;
    selection-background-color: {c['selected']}; selection-color: {c['text']};
}}
QHeaderView::section {{
    background: transparent; color: {c['text2']}; border: none; border-bottom: 1px solid {c['divider']};
    padding: 2px 6px;
}}
QTreeView#DataView {{
    background: transparent; color: {c['text']}; border: none; font-size: 12px;
    selection-background-color: {c['selected']}; selection-color: {c['text']}; outline: 0;
}}
QTreeView#DataView::item {{ padding: 3px 4px; border: none; border-radius: {R_SMALL}px; }}
QTreeView#DataView::item:hover {{ background: {c['hover']}; }}
QTreeView#DataView::branch:selected {{ background: {c['selected']}; }}
QTreeView#DataView::item:selected {{ background: {c['selected']}; color: {c['text']}; }}
QTreeView#DataView QHeaderView {{ background: transparent; border: none; }}
QTreeView#DataView QHeaderView::section {{
    background: transparent; color: {c['text2']}; border: none; border-bottom: 1px solid {c['divider']};
    border-right: 1px solid {c['divider']}; padding: 2px 6px; font-size: 12px;
}}
QTreeView#DataView QHeaderView::section:hover {{ background: {c['hover']}; }}

QPushButton {{
    background: {ctrl}; color: {c['text']}; border: 1px solid {ctrl_border}; border-radius: {R_CTRL}px;
    padding: 5px 12px; font-weight: 400;
}}
QPushButton:hover {{ background: {ctrl_hover}; }}
QPushButton:pressed {{ background: {c['pressed']}; }}
QPushButton#Chip {{
    background: {ctrl}; color: {c['text']}; border: 1px solid {ctrl_border};
    border-radius: {R_CTRL}px; padding: 0px 11px; min-height: {H_CTRL}px; max-height: {H_CTRL}px;
    font-size: 12px; font-weight: 400;
}}
QPushButton#Chip:hover {{ background: {ctrl_hover}; }}
QPushButton#Chip:checked {{ background: {c['selected']}; color: {c['text']}; font-weight: 600; }}
QPushButton#Pill {{
    background: {ctrl}; color: {c['text']}; border: 1px solid {ctrl_border};
    border-radius: {R_BIG}px; padding: 0px 12px; min-height: {H_BIG}px; font-size: 12px; font-weight: 400;
}}
QPushButton#Pill:hover {{ background: {ctrl_hover}; }}
QPushButton#Pill:pressed {{ background: {c['pressed']}; }}
QPushButton#Primary {{
    background: {c['button_bg']}; color: {c['button_fg']}; border: none;
    border-radius: {R_BIG}px; padding: 0px 14px; min-height: {H_BIG}px; font-size: 12px; font-weight: 600;
}}
QPushButton#Primary:hover {{ background: {'#d9d9d9' if dark else '#272727'}; }}
QPushButton#JumpBtn {{
    background: transparent; color: {c['text2']}; border: none; text-align: left;
    border-radius: {R_CTRL}px; padding: 0px 10px; min-height: {H_CTRL}px; max-height: {H_CTRL}px; font-weight: 400;
}}
QPushButton#JumpBtn:hover {{ background: {c['hover']}; color: {c['text']}; }}
QPushButton#LinkBtn {{
    background: transparent; color: {c['text2']}; border: none;
    border-radius: {R_CTRL}px; padding: 0px 10px; min-height: 26px; max-height: 26px; font-weight: 600; font-size: 12px;
}}
QPushButton#LinkBtn:hover {{ background: {c['hover']}; color: {c['text']}; }}
#SecTile {{ background: {card_bg}; border: 1px solid {stroke}; border-radius: {R_CTRL}px; }}
#SecTile:hover {{ background: {c['hover']}; }}
#SecTile[open="true"] {{ border-bottom-left-radius: 0px; border-bottom-right-radius: 0px; }}
#Card[attached="true"] {{
    border-top: none; border-radius: 0px;
    border-bottom-left-radius: {R_CTRL}px; border-bottom-right-radius: {R_CTRL}px;
}}
#SetRow {{ background: {card_bg}; border: 1px solid {stroke}; border-radius: {R_CTRL}px; }}
#SetRow:focus {{ border: 1px solid {c['text2']}; }}
#SetRowHead {{ background: transparent; border: none; border-radius: {R_CTRL}px; }}
#SetRowHead[click="true"]:hover {{ background: {c['hover']}; }}
#SetRowBody {{ background: transparent; border: none; border-top: 1px solid {stroke}; }}
#RowName {{ font-size: 13px; color: {c['text']}; }}
#SectionHead {{ font-size: 14px; font-weight: 600; }}
#SumTile {{ background: {card_bg}; border: 1px solid {stroke}; border-radius: {R_CARD}px; }}
#SumValue {{ font-size: 14px; font-weight: 600; }}
QPushButton#SubNav {{
    background: transparent; color: {c['text2']}; border: none; border-radius: 6px;
    padding: 0px 13px; min-height: 26px; max-height: 26px; font-size: 12px; font-weight: 500;
}}
QPushButton#SubNav:hover {{ color: {c['text']}; }}
QPushButton#SubNav:checked {{ color: {c['text']}; }}
QPushButton#QuickBtn {{
    background: {ctrl}; color: {c['text']}; border: 1px solid {ctrl_border}; text-align: left;
    border-radius: {R_CARD}px; padding: 0px 14px; min-height: 48px; font-weight: 500;
}}
QPushButton#QuickBtn:hover {{ background: {ctrl_hover}; }}
#HomeScore {{ font-size: 40px; font-weight: 700; letter-spacing: -1px; min-width: 86px; }}
QLineEdit#PaletteEdit {{ font-size: 13px; min-height: {H_BIG}px; border-radius: {R_CTRL}px; padding: 0px 12px; }}
QListWidget#PaletteList {{ background: transparent; border: none; outline: 0; }}
QListWidget#PaletteList::item {{ border-radius: {R_SMALL}px; }}
QListWidget#PaletteList::item:selected, QListWidget#PaletteList::item:hover {{ background: {c['hover']}; }}
#ConsoleDrawer {{ background: {c['bg']}; border-top: 1px solid {stroke}; }}
QPlainTextEdit#ConsoleOut {{ background: {card_bg}; border: 1px solid {stroke}; border-radius: {R_CARD}px; padding: 8px 10px; }}
QLineEdit#ConsoleIn {{ border-radius: {R_CTRL}px; }}
QPlainTextEdit#ConsoleOut, QLineEdit#ConsoleIn, QLabel#ConsolePrompt, QPlainTextEdit#MonoBox {{
    font-family: "Cascadia Mono", "Consolas", monospace; font-size: 12px;
}}
QSplitter::handle {{ background: transparent; }}
QPushButton:disabled, QPushButton#Chip:disabled, QPushButton#Pill:disabled {{ color: {c['text3']}; }}
QPushButton#Primary:disabled {{ background: {ctrl}; color: {c['text3']}; }}
QPlainTextEdit, QTextEdit {{
    background: {c['input_bg']}; color: {c['text']}; border: 1px solid {ctrl_border};
    border-radius: {R_CARD}px; padding: 8px; selection-background-color: #3ea6ff;
}}

QLineEdit, QComboBox {{
    background: {ctrl}; color: {c['text']};
    border: 1px solid {ctrl_border}; border-bottom: 1px solid {c['text3']};
    border-radius: {R_CTRL}px; padding: 0px 10px;
    min-height: {H_CTRL - 2}px; selection-background-color: #3ea6ff;
}}
QLineEdit:focus {{ background: {c['input_bg']}; border-bottom: 2px solid {acc}; }}
QComboBox:hover {{ background: {ctrl_hover}; }}
QSpinBox {{
    background: {ctrl}; color: {c['text']};
    border: 1px solid {ctrl_border}; border-bottom: 1px solid {c['text3']};
    border-radius: {R_SMALL}px; padding: 0px 8px;
    min-height: {H_CTRL - 2}px; selection-background-color: #3ea6ff;
}}
QSpinBox:focus {{ background: {c['input_bg']}; border-bottom: 2px solid {acc}; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: url({down}); width: 11px; height: 11px; }}
QComboBox QAbstractItemView {{
    background: {c['card']}; color: {c['text']}; border: 1px solid {stroke};
    selection-background-color: {c['selected']}; selection-color: {c['text']}; padding: 4px;
    border-radius: {R_CARD}px;
}}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 15px; height: 15px; border-radius: {R_SMALL}px; border: 1.5px solid {c['text3']}; }}
QCheckBox::indicator:hover {{ border-color: {c['text2']}; }}
QCheckBox::indicator:checked {{ background: {acc}; border-color: {acc}; {tick_css} }}
QCheckBox::indicator:indeterminate {{ background: {c['surface_hover']}; border-color: {acc}; }}
QCheckBox:disabled, QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {{ color: {c['text3']}; }}
QCheckBox::indicator:disabled {{ border-color: {c['divider']}; }}
QTreeView#DataView::indicator {{ width: 13px; height: 13px; border-radius: {R_SMALL}px; border: 1.5px solid {c['text3']}; }}
QTreeView#DataView::indicator:checked {{ background: {acc}; border-color: {acc}; {tick_css} }}
QTreeView#DataView::indicator:indeterminate {{ background: {c['surface_hover']}; border-color: {acc}; }}
QTreeView#DataView QComboBox {{ padding: 0 8px; min-height: 0; border-radius: {R_SMALL}px; }}
QSlider::groove:horizontal {{ background: {c['text3']}; height: 4px; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {acc}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {acc}; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; border: none; }}
QProgressBar {{ background: {c['surface']}; border: none; border-radius: 2px; max-height: 4px; }}
QProgressBar::chunk {{ background: {acc}; border-radius: 2px; }}

QScrollBar:vertical {{ background: transparent; width: 6px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {c['scroll']}; border-radius: 3px; min-height: 30px; margin: 1px; }}
QScrollBar::handle:vertical:hover {{ background: {c['text3']}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollBar:horizontal {{ background: transparent; height: 6px; }}
QScrollBar::handle:horizontal {{ background: {c['scroll']}; border-radius: 3px; min-width: 30px; margin: 1px; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}

QMenu {{
    background: {c['card']}; color: {c['text']}; border: 1px solid {stroke};
    border-radius: {R_CARD}px; padding: 4px 0px;
}}
QMenu#GlassMenu {{ background: transparent; border: none; padding: 5px 1px; }}
QMenu::item {{ padding: 6px 30px 6px 10px; margin: 0px 4px; font-size: 12px; border-radius: {R_SMALL}px; }}
QMenu::item:selected {{ background: {c['selected']}; }}
QMenu::item:disabled {{ color: {c['text3']}; }}
QMenu::separator {{ height: 1px; background: {c['divider']}; margin: 4px 0px; }}

QMessageBox, QDialog {{ background: {c['bg']}; }}
QDialog QPushButton {{
    background: {ctrl}; color: {c['text']}; border: 1px solid {ctrl_border}; border-radius: {R_CTRL}px;
    padding: 6px 14px; min-height: {H_CTRL}px; font-weight: 400; min-width: 64px;
}}
QDialog QPushButton:hover {{ background: {ctrl_hover}; }}
QDialog QPushButton:disabled {{ color: {c['text3']}; }}
"""


class ThemeManager(QObject):
    changed = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self._bindings = []  # (weakref(widget), callable)

    def apply(self, name: str = None):
        """name: "mica" / "mica_light" ya da "dark" / "light"."""
        if name == "dark":
            name = "mica"
        elif name == "light":
            name = "mica_light"
        if name in VARIANTS:
            prefs.set("theme", name)
        app = QApplication.instance()
        if app:
            app.setStyleSheet(stylesheet())
        alive = []
        for ref, fn in self._bindings:
            w = ref()
            if w is None:
                continue
            try:
                fn(w)
                alive.append((ref, fn))
            except RuntimeError:
                pass
        self._bindings = alive
        self.changed.emit(current_name())

    def set_accent(self, key):
        prefs.set("accent", key)
        self.apply()

    def bind(self, widget, fn):
        """Tema her değiştiğinde fn(widget) çağrılır (ilk çağrı hemen yapılır)."""
        self._bindings.append((weakref.ref(widget), fn))
        fn(widget)

    def icon(self, button, name: str, role: str = "text", size: int = 20):
        """Düğmeye temaya duyarlı ikon atar; tekrar çağrılırsa ikonu günceller."""
        button._ticon = (name, role, size)

        def _apply(b):
            n, r, s = b._ticon
            b.setIcon(icons.icon(n, color(r), s))
            b.setIconSize(QSize(s, s))

        if getattr(button, "_tbound", False):
            _apply(button)
        else:
            button._tbound = True
            self.bind(button, _apply)


theme = ThemeManager()
