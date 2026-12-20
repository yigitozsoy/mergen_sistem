"""Windows gizli özellikleri ve tercihleri için "Önce → Sonra" QPainter görsel önizleme bileşeni.

Dış görsel dosyası taşımaz; aktif mergen temasına (AMOLED siyah / açık tema / gri vurgu) ve HiDPI'ye
anında uyum sağlayan sade vektörel diyagramlar çizer."""
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QWidget

from .. import theme
from ..i18n import t


def _round_rect(p, rect, r, fill=None, stroke=None, width=1.0):
    path = QPainterPath()
    path.addRoundedRect(rect, r, r)
    if fill is not None:
        p.fillPath(path, fill)
    if stroke is not None:
        p.setPen(QPen(stroke, width))
        p.drawPath(path)


class VisualPreview(QWidget):
    """Seçili Windows ayarının ne işe yaradığını solda 'Kapalı', sağda 'Açık' kutularıyla görsel olarak anlatır."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._kind = "generic"
        self._state = None
        self.setMinimumHeight(188)
        self.setMaximumHeight(210)

    def set_visual(self, kind, state=None):
        self._kind = kind or "generic"
        self._state = state
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        if w < 120 or h < 80:
            return

        c_bg = theme.qcolor("bg")
        c_card = theme.qcolor("card")
        c_surf = theme.qcolor("surface")
        c_text = theme.qcolor("text")
        c_text2 = theme.qcolor("text2")
        c_text3 = theme.qcolor("text3")
        c_acc = QColor(theme.accent())
        c_div = QColor(255, 255, 255, 28) if theme.is_dark() else QColor(0, 0, 0, 28)
        c_hi = c_acc if theme.is_dark() else c_text

        pal = {
            "bg": c_bg, "card": c_card, "surf": c_surf,
            "text": c_text, "text2": c_text2, "text3": c_text3,
            "acc": c_hi, "div": c_div,
        }

        # Dış çerçeve
        _round_rect(p, QRectF(0.5, 0.5, w - 1, h - 1), 12, fill=c_bg, stroke=c_div, width=1.0)

        pad = 12
        gap = 26
        box_w = (w - pad * 2 - gap) / 2.0
        lbl_h = 20
        box_h = h - pad * 2 - lbl_h - 4
        y_box = pad + lbl_h + 4
        r_left = QRectF(pad, y_box, box_w, box_h)
        r_right = QRectF(pad + box_w + gap, y_box, box_w, box_h)

        # Başlıklar ("Kapalı / Varsayılan" ve "Açık")
        f_lbl = QFont(self.font())
        f_lbl.setPointSizeF(8.5)
        f_lbl.setWeight(QFont.Weight.DemiBold)
        p.setFont(f_lbl)
        left_active = self._state is False
        right_active = self._state is True

        p.setPen(c_text if left_active else c_text2)
        p.drawText(QRectF(r_left.x(), pad, box_w, lbl_h), Qt.AlignmentFlag.AlignCenter,
                   t("tw_vis_off") + (" •" if left_active else ""))
        p.setPen(c_text if right_active else c_text2)
        p.drawText(QRectF(r_right.x(), pad, box_w, lbl_h), Qt.AlignmentFlag.AlignCenter,
                   t("tw_vis_on") + (" •" if right_active else ""))

        # Kutular
        _round_rect(p, r_left, 10, fill=c_card,
                    stroke=c_hi if left_active else c_div, width=1.6 if left_active else 1.0)
        _round_rect(p, r_right, 10, fill=c_card,
                    stroke=c_hi if right_active else c_div, width=1.6 if right_active else 1.0)

        # Ortadaki ok (→)
        cx = pad + box_w + gap / 2.0
        cy = y_box + box_h / 2.0
        p.setPen(QPen(c_text3, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawLine(QPointF(cx - 6, cy), QPointF(cx + 6, cy))
        p.drawLine(QPointF(cx + 2, cy - 4), QPointF(cx + 6, cy))
        p.drawLine(QPointF(cx + 2, cy + 4), QPointF(cx + 6, cy))

        # İçerik çizimi (her iki kutu kırpılarak)
        fn = getattr(self, "_draw_" + self._kind, self._draw_generic)
        for rect, is_on in ((r_left, False), (r_right, True)):
            p.save()
            clip = QPainterPath()
            clip.addRoundedRect(rect.adjusted(2, 2, -2, -2), 8, 8)
            p.setClipPath(clip)
            fn(p, rect.adjusted(10, 10, -10, -10), is_on, pal)
            p.restore()

    # -------------------------------------------------------------------------------------------- çizim yardımcıları
    def _small_font(self, p, pt=8.0, bold=False, mono=False):
        f = QFont("Consolas" if mono else self.font().family())
        f.setPointSizeF(pt)
        if bold:
            f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)

    def _draw_app_icon(self, p, x, y, sz, pal, arrow=False, label=None):
        _round_rect(p, QRectF(x, y, sz, sz), 8, fill=pal["surf"], stroke=pal["div"])
        # İçinde sade 𐰢 / uygulama monogramı
        self._small_font(p, pt=11.0, bold=True)
        p.setPen(pal["text"])
        p.drawText(QRectF(x, y, sz, sz), Qt.AlignmentFlag.AlignCenter, "M")
        if arrow:
            # Sol alt köşede klasik kısayol oku kutusu
            aw = sz * 0.36
            ar = QRectF(x - 1, y + sz - aw + 1, aw, aw)
            _round_rect(p, ar, 3, fill=pal["text"], stroke=pal["card"], width=1.2)
            p.setPen(QPen(pal["bg"], 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(ar.left() + 3, ar.bottom() - 3), QPointF(ar.right() - 3, ar.top() + 3))
            p.drawLine(QPointF(ar.right() - 6, ar.top() + 3), QPointF(ar.right() - 3, ar.top() + 3))
            p.drawLine(QPointF(ar.right() - 3, ar.top() + 3), QPointF(ar.right() - 3, ar.top() + 6))
        if label:
            self._small_font(p, pt=7.5)
            p.setPen(pal["text2"])
            p.drawText(QRectF(x - 24, y + sz + 5, sz + 48, 16), Qt.AlignmentFlag.AlignCenter, label)

    # -------------------------------------------------------------------------------------------- bireysel görseller
    def _draw_shortcut_arrow(self, p, r, on, pal):
        sz = min(46.0, r.height() - 26)
        cx = r.center().x() - sz / 2
        cy = r.center().y() - sz / 2 - 6
        self._draw_app_icon(p, cx, cy, sz, pal, arrow=not on, label="mergen")

    def _draw_shortcut_suffix(self, p, r, on, pal):
        sz = min(42.0, r.height() - 28)
        cx = r.center().x() - sz / 2
        cy = r.center().y() - sz / 2 - 8
        self._draw_app_icon(p, cx, cy, sz, pal, arrow=False,
                            label="mergen" if on else "mergen - Kısayol")

    def _draw_file_ext(self, p, r, on, pal):
        rows = [("rapor", ".pdf"), ("mergen", ".exe"), ("notlar", ".txt")]
        rh = 22
        y = r.center().y() - (len(rows) * (rh + 4)) / 2
        for name, ext in rows:
            box = QRectF(r.left() + 4, y, r.width() - 8, rh)
            _round_rect(p, box, 5, fill=pal["surf"])
            self._small_font(p, pt=8.0, mono=True)
            p.setPen(pal["text"])
            p.drawText(box.adjusted(8, 0, -4, 0), Qt.AlignmentFlag.AlignVCenter, name + (ext if on else ""))
            y += rh + 4

    def _draw_hidden_files(self, p, r, on, pal):
        items = [("Belgeler", False), ("Projeler", False), (".git", True), ("AppData", True)]
        rh = 18
        y = r.center().y() - (len(items) * (rh + 3)) / 2
        for name, hid in items:
            if hid and not on:
                continue
            box = QRectF(r.left() + 4, y, r.width() - 8, rh)
            col = QColor(pal["surf"])
            if hid:
                col.setAlpha(110)
            _round_rect(p, box, 4, fill=col, stroke=pal["div"] if hid else None)
            self._small_font(p, pt=7.5)
            p.setPen(pal["text3"] if hid else pal["text"])
            p.drawText(box.adjusted(8, 0, -4, 0), Qt.AlignmentFlag.AlignVCenter, name)
            y += rh + 3

    def _draw_super_hidden(self, p, r, on, pal):
        items = [("Belgeler", False), ("desktop.ini", True), ("hiberfil.sys", True)]
        rh = 20
        y = r.center().y() - (len(items) * (rh + 4)) / 2
        for name, sysf in items:
            if sysf and not on:
                continue
            box = QRectF(r.left() + 4, y, r.width() - 8, rh)
            col = QColor(pal["surf"])
            if sysf:
                col.setAlpha(105)
            _round_rect(p, box, 4, fill=col, stroke=pal["div"])
            self._small_font(p, pt=7.5, mono=sysf)
            p.setPen(pal["text2"] if sysf else pal["text"])
            p.drawText(box.adjusted(8, 0, -4, 0), Qt.AlignmentFlag.AlignVCenter, name)
            y += rh + 4

    def _draw_icon_spacing(self, p, r, on, pal):
        cols, rows = (3, 2) if on else (2, 2)
        sz = 20.0
        gap_x = 10.0 if on else 26.0
        gap_y = 10.0 if on else 22.0
        tw = cols * sz + (cols - 1) * gap_x
        th = rows * sz + (rows - 1) * gap_y
        sx = r.center().x() - tw / 2
        sy = r.center().y() - th / 2
        for rr in range(rows):
            for cc in range(cols):
                _round_rect(p, QRectF(sx + cc * (sz + gap_x), sy + rr * (sz + gap_y), sz, sz),
                            5, fill=pal["surf"], stroke=pal["div"])

    def _draw_window_anim(self, p, r, on, pal):
        ww, wh = min(84.0, r.width() * 0.62), min(52.0, r.height() * 0.56)
        if not on:
            # 3 soluk geçiş izi (animasyonlu açılış)
            for i, alpha in enumerate((45, 95, 220)):
                off = (2 - i) * 9
                rc = QRectF(r.center().x() - ww / 2 - 8 + off, r.center().y() - wh / 2 + 8 - off * 0.7, ww, wh)
                fill = QColor(pal["surf"])
                fill.setAlpha(alpha)
                st = QColor(pal["text2"])
                st.setAlpha(alpha)
                _round_rect(p, rc, 6, fill=fill, stroke=st)
        else:
            # Tek keskin pencere + anlık (0 ms) etiketi
            rc = QRectF(r.center().x() - ww / 2, r.center().y() - wh / 2 - 6, ww, wh)
            _round_rect(p, rc, 6, fill=pal["surf"], stroke=pal["acc"], width=1.4)
            p.fillRect(QRectF(rc.left() + 6, rc.top() + 6, rc.width() - 12, 6), pal["text3"])
            self._small_font(p, pt=7.5, bold=True)
            p.setPen(pal["text"])
            p.drawText(QRectF(r.left(), rc.bottom() + 4, r.width(), 16), Qt.AlignmentFlag.AlignCenter, "Anlık")

    def _draw_taskbar_anim(self, p, r, on, pal):
        bar = QRectF(r.left() + 4, r.center().y() + 6, r.width() - 8, 22)
        _round_rect(p, bar, 6, fill=pal["surf"], stroke=pal["div"])
        cx = bar.center().x()
        if not on:
            for dx, a in ((-14, 55), (-7, 110), (0, 230)):
                c = QColor(pal["text"])
                c.setAlpha(a)
                _round_rect(p, QRectF(cx + dx - 6, bar.top() + 5, 12, 12), 3, fill=c)
        else:
            _round_rect(p, QRectF(cx - 6, bar.top() + 5, 12, 12), 3, fill=pal["acc"])

    def _draw_menu_delay(self, p, r, on, pal):
        # Menü + alt menü + gecikme çubuğu
        m1 = QRectF(r.left() + 6, r.top() + 8, r.width() * 0.42, 46)
        m2 = QRectF(m1.right() + 4, r.top() + 18, r.width() * 0.42, 36)
        _round_rect(p, m1, 5, fill=pal["surf"], stroke=pal["div"])
        c2 = QColor(pal["surf"])
        c2.setAlpha(255 if on else 100)
        _round_rect(p, m2, 5, fill=c2, stroke=pal["acc"] if on else pal["div"])
        # Gecikme çubuğu
        by = r.bottom() - 18
        full_w = r.width() - 16
        _round_rect(p, QRectF(r.left() + 8, by, full_w, 6), 3, fill=pal["surf"])
        _round_rect(p, QRectF(r.left() + 8, by, full_w * (0.12 if on else 0.85), 6), 3, fill=pal["acc"])
        self._small_font(p, pt=7.5, mono=True)
        p.setPen(pal["text2"])
        p.drawText(QRectF(r.left(), by - 14, r.width(), 14), Qt.AlignmentFlag.AlignCenter,
                   "20 ms" if on else "400 ms")

    def _draw_hover_delay(self, p, r, on, pal):
        prev = QRectF(r.center().x() - 32, r.top() + 8, 64, 34)
        c = QColor(pal["surf"])
        c.setAlpha(255 if on else 100)
        _round_rect(p, prev, 6, fill=c, stroke=pal["acc"] if on else pal["div"])
        bar = QRectF(r.left() + 6, r.bottom() - 22, r.width() - 12, 16)
        _round_rect(p, bar, 5, fill=pal["surf"])
        _round_rect(p, QRectF(bar.center().x() - 6, bar.top() + 3, 12, 10), 2, fill=pal["acc"])
        self._small_font(p, pt=7.5, mono=True)
        p.setPen(pal["text2"])
        p.drawText(prev, Qt.AlignmentFlag.AlignCenter, "50 ms" if on else "400 ms")

    def _draw_transparency(self, p, r, on, pal):
        # Arka desen çizgileri
        p.setPen(QPen(pal["div"], 2))
        for x in range(int(r.left()), int(r.right()), 10):
            p.drawLine(QPointF(x, r.top() + 4), QPointF(x + 12, r.bottom() - 4))
        win = r.adjusted(14, 12, -14, -12)
        fill = QColor(pal["surf"])
        fill.setAlpha(255 if on else 155)
        _round_rect(p, win, 8, fill=fill, stroke=pal["acc"] if on else pal["div"], width=1.2)
        self._small_font(p, pt=7.5, bold=True)
        p.setPen(pal["text"])
        p.drawText(win, Qt.AlignmentFlag.AlignCenter, "Net" if on else "Saydam")

    def _draw_fast_shutdown(self, p, r, on, pal):
        self._small_font(p, pt=14.0, bold=True, mono=True)
        p.setPen(pal["text"] if on else pal["text2"])
        p.drawText(r.adjusted(0, 0, 0, -14), Qt.AlignmentFlag.AlignCenter, "2 sn" if on else "5 sn")
        self._small_font(p, pt=7.5)
        p.setPen(pal["text3"])
        p.drawText(QRectF(r.left(), r.bottom() - 18, r.width(), 16), Qt.AlignmentFlag.AlignCenter,
                   "Hızlı kapanış" if on else "Varsayılan bekleme")

    def _draw_explorer_thispc(self, p, r, on, pal):
        _round_rect(p, r.adjusted(2, 2, -2, -2), 6, fill=pal["surf"], stroke=pal["div"])
        self._small_font(p, pt=7.5, bold=True)
        p.setPen(pal["text"])
        p.drawText(QRectF(r.left() + 8, r.top() + 6, r.width() - 16, 14),
                   Qt.AlignmentFlag.AlignLeft, "Bu Bilgisayar" if on else "Giriş")
        if on:
            # C: ve D: sürücü çubukları
            for i, drv in enumerate(("C:", "D:")):
                y = r.top() + 28 + i * 22
                self._small_font(p, pt=7.5, mono=True)
                p.setPen(pal["text2"])
                p.drawText(QRectF(r.left() + 10, y, 18, 14), Qt.AlignmentFlag.AlignVCenter, drv)
                _round_rect(p, QRectF(r.left() + 30, y + 3, r.width() - 44, 8), 3, fill=pal["card"])
                _round_rect(p, QRectF(r.left() + 30, y + 3, (r.width() - 44) * (0.62 - i * 0.2), 8),
                            3, fill=pal["acc"])
        else:
            # Son dosyalar satırları
            for i in range(3):
                y = r.top() + 28 + i * 15
                _round_rect(p, QRectF(r.left() + 10, y, r.width() - 20, 9), 3, fill=pal["card"])

    def _draw_explorer_path(self, p, r, on, pal):
        _round_rect(p, r.adjusted(2, 6, -2, -6), 6, fill=pal["surf"], stroke=pal["div"])
        bar = QRectF(r.left() + 8, r.top() + 14, r.width() - 16, 20)
        _round_rect(p, bar, 4, fill=pal["card"], stroke=pal["div"])
        self._small_font(p, pt=7.2, mono=True)
        p.setPen(pal["text"])
        p.drawText(bar.adjusted(6, 0, -4, 0), Qt.AlignmentFlag.AlignVCenter,
                   r"C:\...\apps\mergen" if on else "mergen")

    def _draw_hide_gallery(self, p, r, on, pal):
        items = [("Giriş", False), ("Galeri", True), ("Bu Bilgisayar", False)]
        y = r.top() + 10
        for name, is_gal in items:
            if is_gal and on:
                continue
            box = QRectF(r.left() + 6, y, r.width() - 12, 18)
            _round_rect(p, box, 4, fill=pal["surf"], stroke=pal["acc"] if is_gal else None)
            self._small_font(p, pt=7.5)
            p.setPen(pal["text"] if not is_gal else pal["text2"])
            p.drawText(box.adjusted(8, 0, -4, 0), Qt.AlignmentFlag.AlignVCenter, name)
            y += 22

    def _draw_taskbar_seconds(self, p, r, on, pal):
        bar = QRectF(r.left() + 4, r.center().y() - 14, r.width() - 8, 28)
        _round_rect(p, bar, 6, fill=pal["surf"], stroke=pal["div"])
        self._small_font(p, pt=9.5, bold=True, mono=True)
        p.setPen(pal["text"])
        p.drawText(bar.adjusted(0, 0, -10, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                   "21:09:42" if on else "21:09")

    def _draw_taskbar_lastclick(self, p, r, on, pal):
        if not on:
            w = (r.width() - 18) / 2
            _round_rect(p, QRectF(r.left() + 4, r.top() + 10, w, 34), 5, fill=pal["surf"], stroke=pal["div"])
            _round_rect(p, QRectF(r.left() + 12 + w, r.top() + 10, w, 34), 5, fill=pal["surf"], stroke=pal["div"])
        else:
            _round_rect(p, QRectF(r.left() + 14, r.top() + 8, r.width() - 28, 38),
                        6, fill=pal["surf"], stroke=pal["acc"], width=1.4)
        bar = QRectF(r.left() + 6, r.bottom() - 20, r.width() - 12, 14)
        _round_rect(p, bar, 4, fill=pal["surf"])
        _round_rect(p, QRectF(bar.center().x() - 8, bar.top() + 3, 16, 8), 2, fill=pal["acc"])

    def _draw_taskbar_align(self, p, r, on, pal):
        bar = QRectF(r.left() + 4, r.center().y() - 12, r.width() - 8, 24)
        _round_rect(p, bar, 6, fill=pal["surf"], stroke=pal["div"])
        start_x = (bar.center().x() - 24) if on else (bar.left() + 8)
        for i in range(4):
            _round_rect(p, QRectF(start_x + i * 13, bar.top() + 6, 9, 12), 2,
                        fill=pal["acc"] if i == 0 else pal["text3"])

    def _draw_taskbar_search(self, p, r, on, pal):
        bar = QRectF(r.left() + 4, r.center().y() - 12, r.width() - 8, 24)
        _round_rect(p, bar, 6, fill=pal["surf"], stroke=pal["div"])
        x = bar.left() + 8
        _round_rect(p, QRectF(x, bar.top() + 6, 10, 12), 2, fill=pal["text2"])
        x += 15
        if on:
            _round_rect(p, QRectF(x, bar.top() + 5, 36, 14), 7, fill=pal["card"], stroke=pal["acc"])
            x += 41
        for i in range(2):
            _round_rect(p, QRectF(x + i * 13, bar.top() + 6, 10, 12), 2, fill=pal["text3"])

    def _draw_taskbar_view(self, p, r, on, pal):
        bar = QRectF(r.left() + 4, r.center().y() - 12, r.width() - 8, 24)
        _round_rect(p, bar, 6, fill=pal["surf"], stroke=pal["div"])
        x = bar.center().x() - 22
        _round_rect(p, QRectF(x, bar.top() + 6, 10, 12), 2, fill=pal["text2"])
        if on:
            _round_rect(p, QRectF(x + 14, bar.top() + 6, 12, 12), 2, fill=pal["acc"])
        _round_rect(p, QRectF(x + 30, bar.top() + 6, 10, 12), 2, fill=pal["text3"])

    def _draw_battery_pct(self, p, r, on, pal):
        bar = QRectF(r.left() + 8, r.center().y() - 14, r.width() - 16, 28)
        _round_rect(p, bar, 6, fill=pal["surf"], stroke=pal["div"])
        bx = bar.right() - 26
        by = bar.center().y() - 5
        _round_rect(p, QRectF(bx, by, 16, 10), 2, stroke=pal["text"])
        p.fillRect(QRectF(bx + 2, by + 2, 10, 6), pal["acc"])
        if on:
            self._small_font(p, pt=8.5, bold=True, mono=True)
            p.setPen(pal["text"])
            p.drawText(QRectF(bar.left(), bar.top(), bx - bar.left() - 5, bar.height()),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, "84%")

    def _draw_dark_mode(self, p, r, on, pal):
        bg = QColor("#121212") if on else QColor("#f2f2f2")
        fg = QColor("#f1f1f1") if on else QColor("#181818")
        win = r.adjusted(10, 8, -10, -8)
        _round_rect(p, win, 8, fill=bg, stroke=pal["div"])
        p.fillRect(QRectF(win.left() + 8, win.top() + 10, win.width() * 0.5, 6), fg)
        p.fillRect(QRectF(win.left() + 8, win.top() + 22, win.width() * 0.72, 4), QColor(fg.red(), fg.green(), fg.blue(), 130))

    def _draw_classic_alttab(self, p, r, on, pal):
        if on:
            strip = QRectF(r.left() + 6, r.center().y() - 16, r.width() - 12, 32)
            _round_rect(p, strip, 6, fill=pal["surf"], stroke=pal["acc"])
            for i in range(4):
                _round_rect(p, QRectF(strip.left() + 8 + i * 20, strip.top() + 8, 14, 16), 3,
                            fill=pal["acc"] if i == 1 else pal["text3"])
        else:
            w = (r.width() - 16) / 2
            for i in range(2):
                _round_rect(p, QRectF(r.left() + 4 + i * (w + 8), r.top() + 12, w, r.height() - 24),
                            6, fill=pal["surf"], stroke=pal["div"])

    def _draw_scrollbars(self, p, r, on, pal):
        win = r.adjusted(12, 6, -12, -6)
        _round_rect(p, win, 6, fill=pal["surf"], stroke=pal["div"])
        sw = 7 if on else 2
        _round_rect(p, QRectF(win.right() - sw - 3, win.top() + 8, sw, win.height() * 0.45),
                    sw / 2, fill=pal["acc"] if on else pal["text3"])

    def _draw_window_snap(self, p, r, on, pal):
        scr = r.adjusted(4, 6, -4, -6)
        _round_rect(p, scr, 6, fill=pal["bg"], stroke=pal["div"])
        if on:
            hw = (scr.width() - 10) / 2
            _round_rect(p, QRectF(scr.left() + 3, scr.top() + 3, hw, scr.height() - 6), 4, fill=pal["surf"], stroke=pal["acc"])
            _round_rect(p, QRectF(scr.left() + 7 + hw, scr.top() + 3, hw, scr.height() - 6), 4, fill=pal["surf"], stroke=pal["div"])
        else:
            _round_rect(p, QRectF(scr.left() + 14, scr.top() + 10, scr.width() * 0.6, scr.height() * 0.65),
                        4, fill=pal["surf"], stroke=pal["div"])

    def _draw_mouse_accel(self, p, r, on, pal):
        p.setPen(QPen(pal["div"], 1.0))
        p.drawLine(QPointF(r.left() + 10, r.bottom() - 10), QPointF(r.right() - 10, r.bottom() - 10))
        p.drawLine(QPointF(r.left() + 10, r.bottom() - 10), QPointF(r.left() + 10, r.top() + 10))
        path = QPainterPath()
        x0, y0 = r.left() + 10, r.bottom() - 10
        x1, y1 = r.right() - 10, r.top() + 10
        path.moveTo(x0, y0)
        if on:
            path.quadTo((x0 + x1) * 0.55, y0, x1, y1)
        else:
            path.lineTo(x1, y1)
        p.setPen(QPen(pal["acc"], 2.0))
        p.drawPath(path)

    def _draw_login_blur(self, p, r, on, pal):
        self._draw_transparency(p, r, not on, pal)

    def _draw_lockscreen(self, p, r, on, pal):
        win = r.adjusted(10, 6, -10, -6)
        _round_rect(p, win, 6, fill=pal["surf"], stroke=pal["div"])
        self._small_font(p, pt=8.5, bold=True)
        p.setPen(pal["text"])
        if on:
            _round_rect(p, QRectF(win.center().x() - 26, win.center().y() - 7, 52, 14), 4, fill=pal["card"], stroke=pal["acc"])
            p.drawText(win, Qt.AlignmentFlag.AlignCenter, "••••")
        else:
            p.drawText(win, Qt.AlignmentFlag.AlignCenter, "21:09")

    def _draw_bing_search(self, p, r, on, pal):
        win = r.adjusted(8, 6, -8, -6)
        _round_rect(p, win, 6, fill=pal["surf"], stroke=pal["div"])
        _round_rect(p, QRectF(win.left() + 6, win.top() + 6, win.width() - 12, 13), 4, fill=pal["card"])
        self._small_font(p, pt=7.0)
        p.setPen(pal["text2"])
        p.drawText(QRectF(win.left() + 8, win.top() + 24, win.width() - 16, 14), Qt.AlignmentFlag.AlignLeft, "Yerel")
        if on:
            p.setPen(pal["text3"])
            p.drawText(QRectF(win.left() + 8, win.top() + 40, win.width() - 16, 14), Qt.AlignmentFlag.AlignLeft, "+ Web (Bing)")

    def _draw_start_rec(self, p, r, on, pal):
        win = r.adjusted(10, 6, -10, -6)
        _round_rect(p, win, 6, fill=pal["surf"], stroke=pal["div"])
        for i in range(3):
            _round_rect(p, QRectF(win.left() + 8 + i * 22, win.top() + 8, 16, 14), 3, fill=pal["text3"])
        if on:
            _round_rect(p, QRectF(win.left() + 8, win.bottom() - 22, win.width() - 16, 14), 3, fill=pal["card"])

    def _draw_numlock(self, p, r, on, pal):
        key = QRectF(r.center().x() - 26, r.center().y() - 20, 52, 40)
        _round_rect(p, key, 7, fill=pal["surf"], stroke=pal["acc"] if on else pal["div"], width=1.4 if on else 1.0)
        self._small_font(p, pt=8.0, bold=True)
        p.setPen(pal["text"])
        p.drawText(key, Qt.AlignmentFlag.AlignCenter, "Num")
        if on:
            p.setBrush(pal["acc"])
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(key.right() - 8, key.top() + 8), 3, 3)

    def _draw_bsod(self, p, r, on, pal):
        win = r.adjusted(10, 8, -10, -8)
        _round_rect(p, win, 6, fill=pal["surf"], stroke=pal["div"])
        self._small_font(p, pt=7.5, mono=True)
        p.setPen(pal["text"])
        p.drawText(win.adjusted(8, 6, -6, -6), Qt.AlignmentFlag.AlignTop,
                   ":(\n0x0000001E\n0xFFFFF800" if on else ":(\nHata")

    def _draw_verbose_logon(self, p, r, on, pal):
        win = r.adjusted(8, 8, -8, -8)
        _round_rect(p, win, 6, fill=pal["surf"], stroke=pal["div"])
        self._small_font(p, pt=7.2, mono=on)
        p.setPen(pal["text2"])
        p.drawText(win.adjusted(6, 6, -6, -6), Qt.AlignmentFlag.AlignCenter,
                   "Servisler\nbaşlatılıyor..." if on else "Hoş geldiniz")

    def _draw_generic(self, p, r, on, pal):
        # Temiz açma/kapama anahtarı diyagramı
        tw, th = 48.0, 26.0
        tr = QRectF(r.center().x() - tw / 2, r.center().y() - th / 2, tw, th)
        _round_rect(p, tr, th / 2, fill=pal["acc"] if on else pal["surf"], stroke=pal["div"])
        knob_x = tr.right() - th + 3 if on else tr.left() + 3
        p.setBrush(pal["bg"] if on else pal["text2"])
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QRectF(knob_x, tr.top() + 3, th - 6, th - 6))


class ContextMenuPreview(QWidget):
    """Sağ tık menüsünün canlı görsel önizlemesi: solda öğeler açılıp kapandıkça menüye anında eklenip çıkar."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._loc = ""
        self._items = []
        self._classic = True
        self._selected = None
        self.setMinimumSize(260, 320)

    def set_menu(self, location_label, items, classic=True, selected_id=None):
        self._loc = location_label or ""
        self._items = list(items or [])
        self._classic = bool(classic)
        self._selected = selected_id
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        if w < 160 or h < 160:
            return

        c_bg = theme.qcolor("bg")
        c_card = theme.qcolor("card")
        c_surf = theme.qcolor("surface")
        c_text = theme.qcolor("text")
        c_text2 = theme.qcolor("text2")
        c_text3 = theme.qcolor("text3")
        c_acc = QColor(theme.accent()) if theme.is_dark() else c_text
        c_div = QColor(255, 255, 255, 28) if theme.is_dark() else QColor(0, 0, 0, 28)

        # Dış masaüstü / arka plan çerçevesi
        _round_rect(p, QRectF(0.5, 0.5, w - 1, h - 1), 12, fill=c_bg, stroke=c_div, width=1.0)

        # Üst durum satırı (konum + kip)
        f_sm = QFont(self.font())
        f_sm.setPointSizeF(8.5)
        f_sm.setWeight(QFont.Weight.DemiBold)
        p.setFont(f_sm)
        p.setPen(c_text2)
        mode_lbl = t("ctx_preview_classic") if self._classic else t("ctx_preview_win11")
        hdr = (self._loc + " · " + mode_lbl) if self._loc else mode_lbl
        p.drawText(QRectF(14, 10, w - 28, 18), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, hdr)

        # Menü penceresi boyutu
        active = [it for it in self._items if it.get("enabled")]
        max_rows = 10 if self._classic else 6
        shown = active[:max_rows]
        extra_n = max(0, len(active) - len(shown))

        row_h = 24
        menu_w = min(w - 36, 268)
        mx = (w - menu_w) / 2.0
        my = 38.0

        # Satır listesini hesapla
        entries = []
        if self._classic:
            entries.append(("std", t("ctx_preview_open"), False, False))
            entries.append(("sep", "", False, False))
        for it in shown:
            entries.append(("item", it["label"], it["id"] == self._selected, it.get("changed", False)))
        if extra_n:
            entries.append(("dim", f"+{extra_n} …", False, False))
        if not shown:
            entries.append(("dim", t("ctx_preview_empty"), False, False))
        entries.append(("sep", "", False, False))
        if self._classic:
            entries.append(("std", t("ctx_preview_props"), False, False))
        else:
            entries.append(("std", t("ctx_preview_more"), False, False))

        toolbar_h = 0 if self._classic else 36
        content_h = toolbar_h + 12
        for kind, *_ in entries:
            content_h += 9 if kind == "sep" else row_h
        menu_h = min(h - my - 14, content_h)

        # Gölge + menü gövdesi
        _round_rect(p, QRectF(mx + 2, my + 4, menu_w, menu_h), 10,
                    fill=QColor(0, 0, 0, 90 if theme.is_dark() else 28))
        menu_rect = QRectF(mx, my, menu_w, menu_h)
        _round_rect(p, menu_rect, 10, fill=c_card, stroke=c_div, width=1.2)

        p.save()
        clip = QPainterPath()
        clip.addRoundedRect(menu_rect.adjusted(1, 1, -1, -1), 9, 9)
        p.setClipPath(clip)

        y = my + 6
        # Windows 11 üst eylem şeridi (Kes / Kopyala / Ad / Sil)
        if not self._classic:
            bw = (menu_w - 28) / 4.0
            for i, sym in enumerate(("✂", "❐", "✎", "✕")):
                br = QRectF(mx + 8 + i * (bw + 4), y, bw, 24)
                _round_rect(p, br, 6, fill=c_surf)
                f_ic = QFont(self.font())
                f_ic.setPointSizeF(9.5)
                p.setFont(f_ic)
                p.setPen(c_text2)
                p.drawText(br, Qt.AlignmentFlag.AlignCenter, sym)
            y += 30
            p.setPen(QPen(c_div, 1.0))
            p.drawLine(QPointF(mx + 10, y + 2), QPointF(mx + menu_w - 10, y + 2))
            y += 6

        f_row = QFont(self.font())
        f_row.setPointSizeF(8.5)
        for kind, text, is_sel, is_chg in entries:
            if y + 10 > my + menu_h:
                break
            if kind == "sep":
                p.setPen(QPen(c_div, 1.0))
                p.drawLine(QPointF(mx + 10, y + 4), QPointF(mx + menu_w - 10, y + 4))
                y += 9
                continue
            rr = QRectF(mx + 6, y, menu_w - 12, row_h - 2)
            if is_sel:
                _round_rect(p, rr, 6, fill=c_surf, stroke=c_acc, width=1.0)
            elif is_chg:
                _round_rect(p, rr, 6, fill=c_surf)
            f_row.setWeight(QFont.Weight.DemiBold if (is_sel or is_chg) else QFont.Weight.Normal)
            p.setFont(f_row)
            if kind == "dim":
                p.setPen(c_text3)
            elif kind == "std":
                p.setPen(c_text2)
            else:
                p.setPen(c_text)
            elided = p.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, int(rr.width() - 22))
            p.drawText(rr.adjusted(10, 0, -14, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided)
            if is_chg:
                p.setBrush(c_acc)
                p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(QPointF(rr.right() - 7, rr.center().y()), 2.8, 2.8)
            y += row_h
        p.restore()

