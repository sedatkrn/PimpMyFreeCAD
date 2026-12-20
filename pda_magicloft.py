# -*- coding: utf-8 -*-
# Compatibility module for documents saved with Pimp My FreeCAD 0.5.x and older: their objects refer to
# "pda_magicloft.<Class>". The code now lives in freecad.PimpMyFreeCAD.magicloft; this name points to that module, so the
# objects open as before and are saved with the new module path from then on. Nothing else imports this file.
import sys

from freecad.PimpMyFreeCAD import magicloft as _module

sys.modules[__name__] = _module
