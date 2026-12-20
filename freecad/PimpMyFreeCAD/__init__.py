# -*- coding: utf-8 -*-
# Pimp My FreeCAD - extra modeling tools for PartDesign and Part. Copyright (c) 2026 Sedat Kuran - MIT License
#
# FreeCAD imports this package in every session (console included), so it stays light: no FreeCAD, numpy or tool
# modules here. The GUI part starts in init_gui.py; the tool modules load only when a tool or a saved object needs them.
import os

PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
RESOURCES = os.path.join(PACKAGE_DIR, "resources")
ICONPATH = os.path.join(RESOURCES, "icons")
TRANSLATIONSPATH = os.path.join(RESOURCES, "translations")
