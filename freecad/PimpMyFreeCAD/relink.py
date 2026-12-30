# -*- coding: utf-8 -*-
# Pimp My FreeCAD - "Relink objects" command. Copyright (c) 2026 Sedat Kuran - MIT License
#
# Nesneleri bu eklentiye yalniz kullanici isteyince ve onaylayinca baglar: belge acilirken ya da etkinlesirken hicbir
# sey yapilmaz. Adaylar ozellik adlarindan bulunur, bu yuzden liste kullaniciya gosterilir ve onay sorulur (baska bir
# eklentinin nesnesi de ayni ozellik adini tasiyabilir). Butun baglama tek bir geri alma (undo) adimidir.
import traceback

import FreeCAD as App

from .i18n import translate

_KINDS = (("railpipe", "Rail Pipe / Groove"), ("magicloft", "Magic Loft"), ("dome", "Dome"),
          ("magicpad", "Magic Pad"), ("magicfillet", "Magic Fillet"), ("bodysweep_feature", "Body Sweep"),
          ("surfacecurve", "Curve on Surface"))


def _modules():
    import importlib
    return [(importlib.import_module("." + name, __package__), label) for name, label in _KINDS]


def candidates(doc):
    """[(nesne, tur adi, modul)]: bu eklentinin nesnelerine benzeyen ama ona bagli olmayan nesneler."""
    found = []
    for mod, label in _modules():
        for o in doc.Objects:
            if mod.needs_relink(o):
                found.append((o, label, mod))
    return found


def _module_of(o):
    proxy = getattr(o, "Proxy", None)
    return type(proxy).__module__ if proxy is not None else ""


def _confirm(items):
    from PySide import QtWidgets
    import FreeCADGui as Gui
    lines = []
    for o, label, _mod in items[:30]:
        owner = _module_of(o)
        lines.append("%s (%s)%s" % (o.Label, label, " - " + owner if owner else ""))
    if len(items) > 30:
        lines.append(translate("PimpMyFreeCAD", "... and %d more") % (len(items) - 30))
    text = (translate("PimpMyFreeCAD", "These objects look like Pimp My FreeCAD objects but are not linked to it:") + "\n\n"
            + "\n".join(lines) + "\n\n"
            + translate("PimpMyFreeCAD", "Link them to Pimp My FreeCAD? If one of them belongs to another add-on, that add-on will no longer "
                "control it. You can undo this step."))
    res = QtWidgets.QMessageBox.question(Gui.getMainWindow(), translate("PimpMyFreeCAD", "Relink objects"), text,
                                         QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                                         QtWidgets.QMessageBox.No)
    return res == QtWidgets.QMessageBox.Yes


def run(doc, ask=None):
    """Adaylari bul, onay al (ask(items) -> bool; varsayilan: soru penceresi), onaylanirsa tek adimda bagla.
    Baglanan nesne sayisi."""
    if doc is None:
        return 0
    items = candidates(doc)
    if not items:
        App.Console.PrintMessage(translate("PimpMyFreeCAD", "Relink objects: nothing to relink in %s.\n") % doc.Label)
        return 0
    if not (ask or _confirm)(items):
        return 0
    doc.openTransaction(translate("PimpMyFreeCAD", "Relink objects"))
    try:
        for o, _label, mod in items:
            mod.relink(o)
        doc.recompute()
    except Exception:
        doc.abortTransaction()
        App.Console.PrintError("Pimp My FreeCAD: Relink objects failed\n%s" % traceback.format_exc())
        return 0
    doc.commitTransaction()
    App.Console.PrintMessage(translate("PimpMyFreeCAD", "Relink objects: %d object(s) linked to Pimp My FreeCAD (save the document to keep "
                               "it).\n") % len(items))
    return len(items)
