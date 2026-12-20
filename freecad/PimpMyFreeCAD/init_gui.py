# -*- coding: utf-8 -*-
# Pimp My FreeCAD - GUI start-up. Copyright (c) 2026 Sedat Kuran - MIT License
#
# FreeCAD imports this module once when the GUI starts. It only registers the icon path, the workbench and the toolbar
# manipulator; the commands are registered when they are first needed and the tool modules (numpy, geometry code) load
# only when a tool runs or a saved object is opened. No document observer stays installed.
import os

import FreeCAD as App
import FreeCADGui as Gui

from . import ICONPATH, TRANSLATIONSPATH
from .i18n import translate, QT_TRANSLATE_NOOP

Gui.addIconPath(ICONPATH)
Gui.addLanguagePath(TRANSLATIONSPATH)      # resources/translations/PimpMyFreeCAD_<dil>.qm, FreeCAD'in diline gore
Gui.updateLocale()


class PimpMyPartDesignWorkbench(Gui.Workbench):
    MenuText = translate("Workbench", "Pimp My FreeCAD")
    ToolTip = translate("Workbench", "Extra modeling tools for PartDesign and Part: Rail Pipe / Rail Groove along an "
                                     "editable guide curve, Magic Pad, Magic Loft, Dome, Body Sweep")
    Icon = os.path.join(ICONPATH, "pda_addins.svg")

    def Initialize(self):
        from . import commands
        commands.register()
        self.appendToolbar(QT_TRANSLATE_NOOP("Workbench", "Pimp My FreeCAD"), commands.COMMANDS + commands.OPTIONS)
        self.appendMenu(QT_TRANSLATE_NOOP("Workbench", "Pimp My FreeCAD"),
                        commands.COMMANDS + ["Separator"] + commands.OPTIONS + ["Separator"] + commands.MENU_ONLY)

    def Activated(self):
        from PySide import QtCore
        from . import commands
        QtCore.QTimer.singleShot(0, commands.ask_core_toolbars)   # ilk acilista bir kez sorulur

    def Deactivated(self):
        pass

    def GetClassName(self):
        return "Gui::PythonWorkbench"


class _CoreToolbars:
    """Kullanici isterse araclar PartDesign'in "Part Design Modeling Features" ve Part workbench'in Part Tools arac
    cubugunda da gorunsun (FreeCAD 1.0+ workbench manipulator). Varsayilan kapali; Pimp My FreeCAD workbench'i ilk
    acildiginda sorulur, menudeki "Show the tools in the PartDesign and Part toolbars" ile degisir."""

    def modifyToolBars(self):
        from . import commands
        if not commands.core_toolbars():                  # varsayilan kapali: kullanici acarsa eklenir
            return []
        commands.register()                                # dugmeler gorunsun diye komutlar kayitli olmali
        # Workbench'e bakilmaz: ilk etkinlesmede activeWorkbench() hata veriyor (olculdu). Arac cubugu adlari tek
        # workbench'te var, olmayan cubuga ekleme atlanir.
        return ([{"append": c, "toolBar": "Part Design Modeling Features"}
                 for c in commands.COMMANDS + commands.OPTIONS]
                + [{"append": c, "toolBar": "Part Tools"} for c in commands.PART_TOOLS])


class _MatcapRestore:
    """Son secilen matcap gorunumunu, ilk belge etkinlesince bir kez geri yukler ve kendini kaldirir. Sonrasini matcap
    modulunun kendi gozlemcisi yapar (yalniz matcap acikken kurulu). Matcap kapaliyken hic kurulmaz."""

    def __init__(self):
        self.done = False

    def slotActivateDocument(self, doc):
        if self.done:
            return
        self.done = True
        from PySide import QtCore
        QtCore.QTimer.singleShot(0, lambda: _restore_matcap(self))   # gozlemci kendi olayinin icinde kaldirilmaz


def _restore_matcap(observer):
    App.removeDocumentObserver(observer)
    try:
        from . import matcap
        matcap.restore()
    except Exception as e:
        App.Console.PrintWarning("Pimp My FreeCAD: matcap could not be restored: %s\n" % e)


def _setup():
    from . import prefs
    Gui.addWorkbench(PimpMyPartDesignWorkbench())
    if hasattr(Gui, "addWorkbenchManipulator"):
        Gui.addWorkbenchManipulator(_CoreToolbars())
    if prefs.param().GetString("Matcap", ""):
        App.addDocumentObserver(_MatcapRestore())


_setup()
