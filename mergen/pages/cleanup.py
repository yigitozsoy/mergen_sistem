"""Temizlik sekmesi: geçici dosyalar / önbellekler, eski sürücü paketleri, kaldırılmış programların olası artıkları.

Hiçbir şey kendiliğinden ya da varsayılan seçili silinmez: her işlem önce ne silineceğini (yollar, boyut, yönetici
betiği) gösterip onay ister. Önbellek / geçici dosya: yalnızca 24 saatten eski dosyalar (geçici klasörlerde), kilitliler
atlanır. Artık klasörler Geri Dönüşüm Kutusu'na taşınır. Mantık `collect/cleanup.py`'de."""
import threading
import time

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWidgets import QAbstractItemView, QMessageBox, QPushButton

from .. import actions
from ..i18n import t
from ..widgets.table import Col, RowRole
from .programs import ProgramsPage, SubTab, fsize


class _Done(QObject):
    done = pyqtSignal(object)


def selected(tab):
    sm = tab.table.selectionModel()
    rows = [i.data(RowRole) for i in sm.selectedRows()] if sm else []
    return [r for r in rows if r]


def _pill(text, slot, tip=None):
    b = QPushButton(text)
    b.setObjectName("Pill")
    if tip:
        b.setToolTip(tip)
    b.clicked.connect(slot)
    return b


def _ask(parent, title, text, ok, details):
    return actions.confirm(parent, title, text, ok, destructive=True, details=details)


# ================================================================================================ önbellekler
class CachesTab(SubTab):
    key = "caches"
    name = "cleanup_caches"
    default_sort = ["size", 1]

    def build_bar(self, bar):
        self._d = _Done()
        self._d.done.connect(self._cleaned)
        self.btn_safe = _pill(t("cl_clean_safe"), self.clean_safe, t("cl_clean_safe_tip"))
        self.btn_admin = _pill(t("cl_clean_admin"), self.clean_admin, t("cl_clean_admin_tip"))
        bar.addWidget(self.btn_safe)
        bar.addWidget(self.btn_admin)

    def columns(self):
        return [
            Col("name", "col_name", lambda r: t("cl_" + r["key"]), width=300, stretch=True),
            Col("size", "col_size", lambda r: fsize(r["size"]) or ("—" if not r["readable"] else "0 B"),
                sort=lambda r: r["size"], right=True, width=110),
            Col("files", "cl_files", lambda r: str(r["files"]) if r["readable"] else "—", sort=lambda r: r["files"],
                right=True, width=90),
            Col("note", "col_status", self._note, badge=lambda r: bool(self._note(r)), width=230),
            Col("path", "col_path", lambda r: "; ".join(r["paths"]), width=420),
        ]

    @staticmethod
    def _note(r):
        if r["busy"]:
            return t("cl_busy")
        if r["admin"]:
            return t("needs_admin_short")
        return t("cl_older_24h") if r.get("age") else ""

    def muted(self, r):
        return r["busy"] or not r["size"]

    def collect(self):
        from ..collect import cleanup
        return cleanup.scan()

    def update_status(self):
        rows = self.table.rows()
        user = sum(r["size"] for r in rows if not r["admin"] and not r["busy"] and r["key"] != "recycle")
        adm = sum(r["size"] for r in rows if r["admin"])
        self.status.setText(t("cl_status", user=fsize(user) or "0 B", admin=fsize(adm) or "0 B"))

    def menu(self, m, r):
        self.add(m, "cl_clean_this", lambda: self.clean([r]), r["size"] and not r["busy"])
        for p in r["paths"][:6]:
            if "*" not in p:
                self.add(m, "open_folder", lambda p=p: actions.open_folder(p, select=False))
                break

    def activate(self, r):
        if r["size"] and not r["busy"]:
            self.clean([r])

    def clean_safe(self):
        self.clean([r for r in self.table.rows() if not r["admin"] and not r["busy"] and r["size"]
                    and r["key"] != "recycle"])

    def clean_admin(self):
        self.clean([r for r in self.table.rows() if r["admin"] and r["readable"]] or
                   [r for r in self.table.rows() if r["admin"]])

    def clean(self, rows):
        from ..collect import cleanup
        rows = [r for r in rows if not r["busy"]]
        if not rows:
            return
        total = sum(r["size"] for r in rows)
        lines = [f'{t("cl_" + r["key"])}: {fsize(r["size"]) or "?"}  ' + "; ".join(r["paths"]) for r in rows]
        adm = [r for r in rows if r["admin"]]
        script = cleanup.admin_script(adm) if adm else ""
        text = t("cl_confirm", n=len(rows), size=fsize(total) or "?")
        if any(r["key"] == "recycle" for r in rows):
            text += "\n\n" + t("cl_recycle_warn")
        if adm:
            text += "\n\n" + t("cl_admin_note")
        if not _ask(self, t("cl_clean"), text, t("cl_clean"), "\n".join(lines) + ("\n\n" + script if script else "")):
            return
        self.btn_safe.setEnabled(False)
        self.btn_admin.setEnabled(False)
        self.status.setText(t("cl_cleaning"))

        def run():
            freed = 0
            for r in rows:
                if r["admin"]:
                    continue
                if r["key"] == "recycle":
                    if cleanup.empty_recycle_bin():
                        freed += r["size"]
                    continue
                f, _n = cleanup.delete_files(r["file_list"], r.get("age") or 0)
                freed += f
            ok = True
            if script:
                ok, _code = cleanup.run_admin(script)
            self._d.done.emit((freed, ok, bool(script)))
        threading.Thread(target=run, daemon=True, name="mergen-clean").start()

    def _cleaned(self, res):
        freed, ok, had_admin = res
        self.btn_safe.setEnabled(True)
        self.btn_admin.setEnabled(True)
        msg = t("cl_freed", size=fsize(freed) or "0 B")
        if had_admin:
            msg += "\n" + (t("cl_admin_done") if ok else t("cl_admin_cancel"))
        QMessageBox.information(self, "mergen", msg)
        self.load()


# ================================================================================================ eski sürücüler
class DriversTab(SubTab):
    key = "old_drivers"
    name = "cleanup_drivers"
    default_sort = ["size", 1]

    def build_bar(self, bar):
        bar.addWidget(_pill(t("cl_drv_remove_all"), lambda: self.remove(self.table.rows())))

    def columns(self):
        return [
            Col("original", "cl_drv_inf", lambda r: r["original"], width=200, stretch=True),
            Col("provider", "col_provider", lambda r: r["provider"], width=180),
            Col("class", "col_class", lambda r: r["class"], width=130),
            Col("version", "col_version", lambda r: r["version"], width=140),
            Col("newer", "cl_drv_newer", lambda r: r.get("newer"), width=140),
            Col("size", "col_size", lambda r: fsize(r["size"]), sort=lambda r: r["size"], right=True, width=90),
            Col("inf", "cl_drv_oem", lambda r: r["inf"], width=100),
        ]

    def collect(self):
        from ..collect import cleanup
        return cleanup.old_drivers(cleanup.drivers_in_use())

    def update_status(self):
        rows = self.table.rows()
        self.status.setText(t("cl_drv_status", n=len(rows), size=fsize(sum(r["size"] for r in rows)) or "0 B")
                            if rows else t("cl_drv_none"))

    def menu(self, m, r):
        self.add(m, "cl_drv_remove", lambda: self.remove([r]))
        self.add(m, "open_folder", lambda: actions.open_folder(r["folder"], select=False))

    def remove(self, rows):
        from ..collect import cleanup
        if not rows:
            return
        script = cleanup.driver_script([r["inf"] for r in rows])
        if not _ask(self, t("cl_drv_remove"), t("cl_drv_confirm", n=len(rows)), t("cl_drv_remove"), script):
            return
        ok, _code = cleanup.run_admin(script)
        if ok:
            self.load()


# ================================================================================================ artıklar
class LeftoversTab(SubTab):
    key = "leftovers"
    name = "cleanup_leftovers"
    default_sort = ["size", 1]

    def __init__(self, page):
        super().__init__(page)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)

    def build_bar(self, bar):
        bar.addWidget(_pill(t("cl_lo_recycle"), lambda: self.recycle(selected(self)), t("cl_lo_recycle_tip")))

    def columns(self):
        return [
            Col("name", "col_name", lambda r: r["name"], width=260, stretch=True),
            Col("root", "cl_lo_root", lambda r: t("cl_root_" + r["root"]), width=170),
            Col("size", "col_size", lambda r: fsize(r["size"]) or "0 B", sort=lambda r: r["size"], right=True,
                width=100),
            Col("modified", "cl_lo_modified", lambda r: r["modified"], width=110),
            Col("note", "col_status", lambda r: t("cl_lo_recent") if self._recent(r) else "",
                badge=lambda r: self._recent(r), width=170),
            Col("path", "col_path", lambda r: r["path"], width=380),
        ]

    @staticmethod
    def _recent(r):
        return bool(r.get("modified")) and r["modified"] >= time.strftime("%Y-%m-%d",
                                                                          time.localtime(time.time() - 7 * 86400))

    def collect(self):
        from ..collect import cleanup, programs
        return cleanup.leftovers(programs.collect(), cleanup.extra_known_paths())

    def update_status(self):
        rows = self.table.rows()
        self.status.setText(t("cl_lo_status", n=len(rows), size=fsize(sum(r["size"] for r in rows)) or "0 B"))

    def activate(self, r):
        actions.open_folder(r["path"], select=False)

    def menu(self, m, r):
        sel = selected(self) or [r]
        self.add(m, "open_folder", lambda: actions.open_folder(r["path"], select=False))
        self.add(m, "cl_lo_recycle", lambda: self.recycle(sel))
        self.add(m, "search_online", lambda: actions.search_online(r["name"]))
        self.copy_menu(m, [("col_path", r["path"])])

    def recycle(self, rows):
        from ..collect import cleanup
        if not rows:
            QMessageBox.information(self, "mergen", t("cl_lo_pick"))
            return
        adm = [r["path"] for r in rows if r["admin"]]
        usr = [r["path"] for r in rows if not r["admin"]]
        details = "\n".join(f'{fsize(r["size"]) or "0 B"}  {r["path"]}' for r in rows)
        if adm:
            details += "\n\n" + cleanup.recycle_script(adm)
        text = t("cl_lo_confirm", n=len(rows), size=fsize(sum(r["size"] for r in rows)) or "0 B")
        if any(self._recent(r) for r in rows):
            text += "\n\n" + t("cl_lo_recent_warn")
        if not _ask(self, t("cl_lo_recycle"), text, t("cl_lo_recycle"), details):
            return
        if usr and not cleanup.to_recycle_bin(usr):
            QMessageBox.warning(self, "mergen", t("cl_lo_failed"))
        if adm:
            cleanup.run_admin(cleanup.recycle_script(adm))
        self.load()


# ================================================================================================ sayfa
class CleanupPage(ProgramsPage):
    key = "cleanup"
    icon = "delete"
    TABS = [CachesTab, LeftoversTab, DriversTab]
    PREF_TAB = "cleanup_tab"

    def scan_folder(self, path):
        pass
