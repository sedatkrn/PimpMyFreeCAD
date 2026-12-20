# -*- coding: utf-8 -*-
# Pimp My FreeCAD - add-on preferences (FreeCAD parameters). Kept light: no numpy / pivy, safe at GUI start-up.
import FreeCAD as App

PARAM = "User parameter:BaseApp/Preferences/Mod/PimpMyPartDesign"   # eski ad korunur: kullanicinin ayarlari kaybolmaz


def param():
    return App.ParamGet(PARAM)
