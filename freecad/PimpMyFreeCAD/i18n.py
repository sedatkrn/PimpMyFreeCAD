# -*- coding: utf-8 -*-
"""Pimp My FreeCAD translations, through FreeCAD's own Qt translation system.

The user interface follows FreeCAD's language (Preferences > General > Language). UI strings are written in English
and marked with translate("PimpMyFreeCAD", ...) where they are shown, or with QT_TRANSLATE_NOOP("PimpMyFreeCAD", ...)
where they are defined and translated later. Command texts use the command's name as context, as in FreeCAD's own
workbenches: QT_TRANSLATE_NOOP("PimpMyFreeCAD_RailPipe", "Rail Pipe").

The translations are Qt files in resources/translations: PimpMyFreeCAD_<language>.ts (source, edited in Qt Linguist or
by translators) compiled to PimpMyFreeCAD_<language>.qm (loaded by FreeCAD; init_gui.py registers the folder with
Gui.addLanguagePath). See resources/translations/README.md for updating them.
"""
import FreeCAD as App

CONTEXT = "PimpMyFreeCAD"

translate = App.Qt.translate
QT_TRANSLATE_NOOP = App.Qt.QT_TRANSLATE_NOOP
