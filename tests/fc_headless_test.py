# -*- coding: utf-8 -*-
"""Headless FreeCAD test of the add-on (no GUI needed). Run it with FreeCAD's console, the add-on installed (copied, not
symlinked) in the user Mod folder:

    freecadcmd tests/fc_headless_test.py

Checks:
  1. start-up: FreeCAD imports only the small package, no tool module or numpy for the add-on
  2. a document saved with version 0.5.x (flat pda_* modules) opens through the compatibility modules, recomputes
     to the same volumes and is saved with the new module paths
  3. Rail Pipe, Magic Pad, Magic Loft and Dome build valid objects
  4. a failing tool leaves nothing behind: no object, no open transaction, no undo step
  5. "Relink objects" finds objects whose proxy is missing

Writes a report next to this file (fc_headless_test.log) and exits with 1 if a check fails.
"""
import os
import re
import sys
import tempfile
import traceback
import zipfile

import FreeCAD as App

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
REPORT = os.path.join(HERE, "fc_headless_test.log")
FIXTURE = os.path.join(HERE, "data", "objects_0.5.FCStd")
VOLUMES_05 = {"Dome": 15200.0, "RailPipe": 15668.109, "RailPipe001": 2828.427, "MagicPad": 640.0,
              "MagicLoft": 9333.333}

lines, failed = [], []


def check(name, ok, detail=""):
    lines.append("%s  %s %s" % ("PASS" if ok else "FAIL", name, detail))
    if not ok:
        failed.append(name)


def saved_modules(path):
    xml = zipfile.ZipFile(path).read("Document.xml").decode("utf-8")
    return sorted(set(re.findall(r'module="([^"]+)"', xml)))


def rect_sketch(doc, body, name, w, h, z=0.0):
    import Part
    import Sketcher
    V = App.Vector
    sk = body.newObject("Sketcher::SketchObject", name) if body else doc.addObject("Sketcher::SketchObject", name)
    sk.Placement = App.Placement(V(0, 0, z), App.Rotation())
    pts = [V(-w / 2, -h / 2, 0), V(w / 2, -h / 2, 0), V(w / 2, h / 2, 0), V(-w / 2, h / 2, 0)]
    for i in range(4):
        sk.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % 4]))
    for i in range(4):
        sk.addConstraint(Sketcher.Constraint("Coincident", i, 2, (i + 1) % 4, 1))
    return sk


def valid(o):
    return o is not None and not isinstance(o, str) and not o.Shape.isNull() and o.Shape.isValid() \
        and "Invalid" not in o.State


def run():
    # 1. start-up
    loaded = sorted(m for m in sys.modules if "PimpMyFreeCAD" in m or m.startswith("pda_"))
    check("start-up loads only the package", loaded == ["freecad.PimpMyFreeCAD"], str(loaded))

    # 2. a 0.5.x document
    doc = App.openDocument(FIXTURE)
    mods = {o.Name: type(o.Proxy).__module__ for o in doc.Objects if "Proxy" in o.PropertiesList}
    check("0.5.x objects get the new classes", all(m.startswith("freecad.PimpMyFreeCAD.") for m in mods.values()),
          str(mods))
    for o in doc.Objects:
        o.touch()
    doc.recompute()
    vols = {n: round(doc.getObject(n).Shape.Volume, 3) for n in VOLUMES_05}
    check("0.5.x objects recompute to the same volumes",
          all(abs(vols[n] - v) < 1e-3 for n, v in VOLUMES_05.items()), str(vols))
    out = os.path.join(tempfile.mkdtemp(), "resaved.FCStd")
    doc.saveAs(out)
    App.closeDocument(doc.Name)
    check("resaved with the new module paths", all(m.startswith("freecad.") for m in saved_modules(out)),
          str(saved_modules(out)))

    # 3. the tools build valid objects
    from freecad.PimpMyFreeCAD import dome, magicloft, magicpad, railpipe
    doc = App.newDocument("PMFTest")
    body = doc.addObject("PartDesign::Body", "Body")
    base = rect_sketch(doc, body, "Base", 40, 30)
    doc.recompute()
    pad = body.newObject("PartDesign::Pad", "Pad")
    pad.Profile = base
    pad.Length = 10
    doc.recompute()
    top = [i + 1 for i, f in enumerate(pad.Shape.Faces) if abs(f.CenterOfMass.z - 10) < 1e-6][0]
    d = dome.make(body, pad, "Face%d" % top)
    doc.recompute()
    check("Dome", valid(d), getattr(d, "Name", str(d)))
    s = rect_sketch(doc, None, "SkPipe", 10, 10, 50)
    doc.recompute()
    rp = railpipe.make_part(doc, (s, None), None)
    doc.recompute()
    check("Rail Pipe (Part)", valid(rp), getattr(rp, "Name", str(rp)))
    s = rect_sketch(doc, None, "SkPad", 8, 8, 80)
    doc.recompute()
    mp = magicpad.make_part(doc, s, [])
    doc.recompute()
    check("Magic Pad (Part)", valid(mp), getattr(mp, "Name", str(mp)))
    a, b = rect_sketch(doc, None, "SkL1", 10, 10, 120), rect_sketch(doc, None, "SkL2", 20, 20, 160)
    doc.recompute()
    ml = magicloft.make_part(doc, [(a, None), (b, None)], [])
    doc.recompute()
    check("Magic Loft (Part)", valid(ml), getattr(ml, "Name", str(ml)))

    # 4. a failing tool leaves nothing behind
    from freecad.PimpMyFreeCAD import commands
    doc.UndoMode = 1
    before = len(doc.Objects)

    def broken():
        doc.addObject("Part::Box", "HalfBuilt")
        raise RuntimeError("test failure")
    res = commands._create(doc, "Broken tool", broken)
    check("failed tool is rolled back", res is None and len(doc.Objects) == before
          and not doc.HasPendingTransaction and "Broken tool" not in doc.UndoNames)

    # 5. relink finds objects whose proxy is missing
    from freecad.PimpMyFreeCAD import relink
    rp2 = doc.getObject(rp.Name)
    rp2.Proxy = None
    names = [o.Name for o, _label, _mod in relink.candidates(doc)]
    check("relink finds an unlinked Rail Pipe", rp.Name in names, str(names))
    App.closeDocument(doc.Name)


try:
    run()
except Exception:
    failed.append("exception")
    lines.append("FAIL  exception\n" + traceback.format_exc())
lines.append("%d check(s) failed" % len(failed) if failed else "all checks passed")
with open(REPORT, "w", encoding="utf-8") as f:
    f.write("\n".join(lines) + "\n")
App.Console.PrintMessage("\n".join(lines) + "\n")
os._exit(1 if failed else 0)
