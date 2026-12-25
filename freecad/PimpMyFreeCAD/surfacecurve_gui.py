# -*- coding: utf-8 -*-
# Pimp My FreeCAD - Curve on Surface: task panel. Copyright (c) 2026 Sedat Kuran - MIT License
#
# The curve is quick to compute, so every change shows at once. OK keeps everything as one undo step, Cancel takes it back;
# a new object goes away with it.
import FreeCADGui as Gui
from PySide import QtWidgets

from .i18n import translate

_panel = None
fresh = None                                               # the object the command has just made: Cancel removes it


def start(obj):
    global _panel
    stop()
    _panel = Panel(obj)
    Gui.Control.showDialog(_panel)


def stop():
    global _panel
    if _panel is not None:
        p, _panel = _panel, None
        p.close()


class Panel(object):
    def __init__(self, obj):
        self.obj, self.doc = obj, obj.Document
        self.fresh = obj.Name if fresh is obj else None
        self.finished = False
        from . import common
        common.edit_transaction(self.fresh, translate("PimpMyFreeCAD", "Edit Curve on Surface"), self.doc)
        self.keys = common.UndoKeys(lambda: common.click_task_cancel(self.reject))   # Ctrl+Z with the panel open = Cancel
        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle(translate("PimpMyFreeCAD", "Curve on Surface"))
        lay = QtWidgets.QVBoxLayout(self.form)
        self.wrap = QtWidgets.QRadioButton(translate("PimpMyFreeCAD", "Wrap around the solid (lengths stay as drawn)"))
        self.project = QtWidgets.QRadioButton(translate("PimpMyFreeCAD", "Project straight onto the faces"))
        self.section = QtWidgets.QRadioButton(translate("PimpMyFreeCAD", "Trace of a cut through the solid (closed curve)"))
        self.modes = {"Wrap": self.wrap, "Project": self.project, "Section": self.section}
        self.modes[obj.Mode].setChecked(True)
        self.rev = QtWidgets.QCheckBox(translate("PimpMyFreeCAD", "Other side of the solid"))
        self.rev.setChecked(bool(obj.Reversed))
        self.status = QtWidgets.QLabel()
        self.status.setWordWrap(True)
        for w in (self.wrap, self.project, self.section, self.rev, self.status):
            lay.addWidget(w)
        lay.addStretch(1)
        for w in self.modes.values():
            w.toggled.connect(lambda v: v and self.changed())
        self.rev.toggled.connect(lambda v: self.changed())
        self.show_status()

    def changed(self):
        self.obj.Mode = next(m for m, w in self.modes.items() if w.isChecked())
        self.obj.Reversed = self.rev.isChecked()
        self.doc.recompute()
        self.show_status()

    def show_status(self):
        self.rev.setEnabled(not self.section.isChecked())   # the trace goes round both sides
        bad = "Invalid" in self.obj.State
        self.status.setText(str(self.obj.getStatusString()) if bad else
                            "\n".join([translate("PimpMyFreeCAD", "Length: %.2f mm") % self.obj.Shape.Length]
                                      + [translate("PimpMyFreeCAD", t) for t in self.obj.Notes.split("\n") if t]))
        self.status.setStyleSheet("color: #e8a33d;" if bad or self.obj.Notes else "")

    def getStandardButtons(self):
        from . import common
        B = QtWidgets.QDialogButtonBox
        return common.btn_flags(B.Ok, B.Cancel)

    def accept(self):
        if "Invalid" in self.obj.State:                    # the reason is in the panel
            return False
        self.finish(True)
        return True

    def reject(self):
        self.finish(False)
        return True

    def finish(self, ok):
        global _panel
        self.finished = True
        _panel = None
        self.keys.remove()
        if ok:
            self.doc.commitTransaction()
        else:
            self.doc.abortTransaction()                    # resetEdit closes an open transaction: taken back first
        Gui.ActiveDocument.resetEdit()
        Gui.Control.closeDialog()
        while not ok and self.fresh and self.doc.getObject(self.fresh) is not None and self.doc.UndoCount:
            self.doc.undo()                                # a new object: its creation goes too
        self.doc.recompute()

    def close(self):
        if self.finished:
            return
        self.finished = True
        self.keys.remove()
        self.doc.commitTransaction()
        Gui.Control.closeDialog()
