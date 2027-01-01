# -*- coding: utf-8 -*-
# Pimp My FreeCAD - Body Sweep: tek supurme nesnesi, birden fazla kesilen govde. Copyright (c) 2026 Sedat Kuran - MIT License
#
# BodySweep (Part::FeaturePython, belgenin kokunde): bir alet katisi (herhangi bir Body / Part katisi) yol boyunca
# supurulur; sekli supurulmus zarftir (dunya koordinatinda). Zarf aletin kopyalarinin boolean'i ile degil kesin
# kesitlerden dogrudan kurulur (bodysweep.run). Hesap dakikalar surebildiginden kati saklanir (SweptShape) ve
# yalniz girdiler degisince yeniden kurulur (InputKey); panel bunu arka planda yapar.
# Kesilen govdeler (Targets): her PartDesign Body'de zarfi kullanan bir BodySweepCut adimi (PartDesign
# FeatureSubtractivePython, yalniz kesme: hizli), Body olmayan katida Part Cut. Zarf bir kez hesaplanir.
import hashlib
import os

import FreeCAD as App
import Part

from . import railpipe as rp
from .i18n import translate, QT_TRANSLATE_NOOP
from . import ICONPATH

ORIENT = ["Follow path", "World Z"]
# Raytraced: experimental (bodysweep_raytraced), falls back to Exact;
# Analytic: 2D (planar) paths: arcs + exact revolve (bodysweep_arcs); 3D paths, and what that cannot do: closed-form
# envelope of prisms along the path and of turned solids (bodysweep_analytic3d)
METHODS = ["Raytraced", "Exact", "Analytic"]
LAST_NOTES = []                   # notes of the last compute (method used, fall-backs), shown in the panel
TWIST_MAX = 360.0
ICONS = ICONPATH


# --- girdiler (supurme nesnesinin kendi koordinatinda: bir Part icinde degilse dunya) ---
def _frame_of(o):
    """Placement of the coordinates an object's shape is given in: the Part / Body it lies in; identity outside."""
    g, p = App.Placement(), o.getParentGeoFeatureGroup()
    while p is not None:
        g = p.Placement.multiply(g)
        p = p.getParentGeoFeatureGroup()
    return g


def _local(sh, o, obj):
    """The shape sh of the object o in the coordinates of the sweep object obj: both may lie in moved Parts."""
    d = _frame_of(obj).inverse().multiply(_frame_of(o))
    if d.isIdentity(1e-9):
        return sh
    sh = sh.copy()
    sh.Placement = d.multiply(sh.Placement)
    return sh


def part_of(o):
    """The App::Part an object lies in (through its Body, if any), or None."""
    p = o.getParentGeoFeatureGroup() if o is not None else None
    if p is not None and p.TypeId == "PartDesign::Body":
        p = p.getParentGeoFeatureGroup()
    return p if p is not None and p.TypeId == "App::Part" else None


def settle(obj):
    """Tool, path and targets in one and the same Part: the sweep belongs there too, so that it moves with them and the
    cuts are made in one coordinate system. A sweep that lies in a Part already stays."""
    objs = [o for o in [obj.Tool] + [o for o, _ in (obj.Path or [])] + list(obj.Targets) if o is not None]
    if not objs or part_of(obj) is not None:
        return
    p = part_of(objs[0])
    if p is not None and all(part_of(o) is p for o in objs):
        p.addObject(obj)


def tool_shape(obj, offset=True):
    """The tool solid or error text; offset=False: the tool itself, without the clearance."""
    o = obj.Tool
    if o is None:
        return QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Body Sweep: select the tool solid")
    try:
        sh = Part.getShape(o)
    except Exception:
        sh = None
    if sh is None or sh.isNull() or not sh.Solids:
        return QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Body Sweep: the tool has no solid")
    if len(sh.Solids) != 1:
        return QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Body Sweep: the tool must be one solid")
    sol = _local(sh, o, obj).Solids[0]
    off = float(getattr(obj, "Offset", 0.0))
    if not offset or getattr(obj, "Method", "Exact") == "Analytic":
        off = 0.0                        # Analytic: the sweep is offset afterwards (sweep(offset tool) = offset(sweep))
    if abs(off) > 1e-9:
        # bosluk: aletin ofseti supurulur. Supurmenin ofseti, ofsetin supurmesidir (alet her yonde off kadar buyur):
        # kanal aletten off kadar genis, kesin. Yuvarlak: kenar / koseler off yaricapla (gercek esit uzaklik);
        # keskin: yuzler kaydirilip kesistirilir (koseler sivri kalir, koselerde bosluk off'tan biraz fazla)
        join = 0 if getattr(obj, "OffsetJoin", "Round") == "Round" else 2
        try:
            o2 = sol.makeOffsetShape(off, 1e-4 * max(sol.BoundBox.DiagonalLength, 1.0), join=join, fill=False)
            o2 = o2.Solids[0] if o2.Solids else Part.Solid(Part.Shell(o2.Faces))
        except Exception:
            o2 = None
        if o2 is None or o2.isNull() or not o2.isValid() or o2.Volume <= 0:
            return translate("PimpMyFreeCAD", "Body Sweep: the tool could not be offset by %.3f mm") % off
        sol = o2
    return sol


def path_edges(obj):
    """Yol kenarlari ya da hata metni. Sketch / tel: butun kenarlari; alt eleman: secilenler."""
    edges = []
    for o, subs in obj.Path:
        subs = [subs] if isinstance(subs, str) else list(subs or [])
        subs = [s for s in subs if s]
        try:
            if subs:
                edges += [_local(Part.getShape(o, s, needSubElement=True), o, obj)
                          for s in subs if s.split(".")[-1].startswith("Edge")]
            else:
                edges += _local(Part.getShape(o), o, obj).Edges
        except Exception:
            return QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Body Sweep: the path could not be read")
    if not edges:
        return QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Body Sweep: select the path (edges or a sketch)")
    if len(Part.sortEdges(edges)) != 1:
        return QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Body Sweep: the path edges must form one chain")
    return edges


def _path_points(edges):
    import numpy as np
    ch = Part.sortEdges(edges)
    if len(ch) != 1:
        return None
    pts = []
    for e in ch[0]:
        q = [(v.x, v.y, v.z) for v in e.discretize(Number=60)]
        if pts and np.linalg.norm(np.array(q[0]) - np.array(pts[-1])) > np.linalg.norm(np.array(q[-1]) - np.array(pts[-1])):
            q.reverse()
        pts += q
    return np.array(pts)


def analytic_fits(obj, edges):
    """True when the Analytic method can sweep this tool along this path: a 2D (planar) path with a constant-section
    solid, or any smooth open path with a prism that points along it or a turned solid."""
    tool = tool_shape(obj)
    p = params(obj)
    roll = p["orient"] != "path" or abs(p["twist_deg"]) > 1e-9
    return (not roll and _fits_2d(tool, edges)) or \
        (not isinstance(tool, str) and _fits_3d(tool, edges, p["orient"], -p["twist_deg"]))


def _fits_3d(tool, edges, orient="path", twist_deg=0.0):
    try:
        from . import bodysweep_analytic3d as a3
        return a3.fits(tool, edges, orient, twist_deg)
    except Exception:
        return False


def _fits_2d(tool, edges):
    try:
        from . import bodysweep_arcs as arcs
        pts = _path_points(edges)
        if pts is None:
            return False
        fr = arcs.path_frame(pts)
        if isinstance(fr, str):
            return False
        if isinstance(tool, str):
            return True                                    # no tool yet: the path alone decides
        tl = tool.copy()
        tl.transformShape(arcs._matrix(*fr), True)
        return not isinstance(arcs.tool_layers(tl), str)
    except Exception:
        return False


def auto_method(obj):
    """When a path (or tool) is chosen: a path and tool the Analytic method can do select it; if they do not fit, Analytic
    is taken off again. Returns the method."""
    edges = path_edges(obj)
    if isinstance(edges, str) or not hasattr(obj, "Method"):
        return None
    if analytic_fits(obj, edges):
        if obj.Method != "Analytic":
            obj.Method = "Analytic"
    elif obj.Method == "Analytic":
        obj.Method = "Raytraced"
    return obj.Method


def support_face(obj):
    if obj.SupportFace is None:
        return None
    o, subs = obj.SupportFace
    subs = [subs] if isinstance(subs, str) else list(subs or [])
    try:
        f = Part.getShape(o, subs[0], needSubElement=True) if subs and subs[0] else Part.getShape(o).Faces[0]
    except Exception:
        return None
    return f if f is not None and not f.isNull() else None


def method_prop(obj):
    """Eski dosyalar: Method ozelligi Exact ile eklenir (kayitli zarf gecerli kalir); yeni nesnede varsayilan Fast."""
    if "Method" not in obj.PropertiesList:
        obj.addProperty("App::PropertyEnumeration", "Method", "Body Sweep",
                        "Raytraced (experimental): works for most solids, falls back to Exact. Exact: exact sections and "
                        "corner tracks (convex tools, minutes). Analytic: exact and fast (seconds); 2D (planar) paths, and "
                        "3D paths with a prism along the path or a turned tool")
        obj.Method = METHODS
        obj.Method = "Exact"
    elif list(obj.getEnumerationsOfProperty("Method")) != METHODS:       # older file: Fast was removed
        cur = obj.Method
        obj.Method = METHODS
        obj.Method = cur if cur in METHODS else "Raytraced"
    if "MergeWalls" not in obj.PropertiesList:
        obj.addProperty("App::PropertyBool", "MergeWalls", "Body Sweep",
                        "Analytic method: merge the narrow arc strips of every smooth wall into one B-spline face "
                        "(within the Tolerance). Fewer faces, smoother look; the volume stays the same")
        obj.MergeWalls = False
    if "Offset" not in obj.PropertiesList:
        obj.addProperty("App::PropertyDistance", "Offset", "Body Sweep",
                        "Clearance: the swept volume grows by this much on every side (e.g. a channel wider than the "
                        "part that runs through it); negative shrinks it")
        obj.addProperty("App::PropertyEnumeration", "OffsetJoin", "Body Sweep",
                        "Round: edges and corners of the clearance are rounded (exact distance everywhere). Sharp: the "
                        "faces are moved and intersected (sharp corners)")
        obj.OffsetJoin = ["Round", "Sharp"]


def params(obj):
    m = getattr(obj, "Method", "Exact")
    d = dict(method={"Exact": "exact", "Analytic": "analytic"}.get(m, "raytraced"),
             orient="path" if obj.Orientation == ORIENT[0] else "z",
             twist_deg=max(-TWIST_MAX, min(TWIST_MAX, float(obj.Twist))),
             sec_tol=max(float(obj.Tolerance), 1e-3), fit_tol=max(float(obj.Tolerance), 1e-3))
    if m == "Analytic":                  # (the other methods' keys stay as they were: stored sweeps remain valid)
        d["offset"] = float(getattr(obj, "Offset", 0.0))
        d["join"] = getattr(obj, "OffsetJoin", "Round")
        if getattr(obj, "MergeWalls", False):
            d["merge"] = True
    return d


def _geo_key(sh):
    """Seklin geometrisinin ozeti (BREP metni degil: belge yeniden acilinca ayni sekil farkli metin veriyordu)."""
    r = lambda x: "%.5f" % x
    out = [sh.ShapeType, r(sh.Volume if sh.Solids else 0.0), r(sh.Area if sh.Faces else 0.0), r(sh.Length)]
    out += sorted(",".join(r(c) for c in v.Point) for v in sh.Vertexes)
    for e in sh.Edges:
        if e.Degenerated:                                  # the pole of a ball, the tip of a cone: a point, no curve to sample
            continue
        out.append(";".join(",".join(r(c) for c in q) for q in e.discretize(Number=17)))
    return "|".join(out)


def inputs(obj):
    """(alet, yol kenarlari, destek yuzu, parametreler, anahtar) ya da hata metni. Anahtar: girdilerin ozeti; saklanan
    supurulmus kati ancak ayni anahtarla gecerli."""
    tool = tool_shape(obj)
    if isinstance(tool, str):
        return tool
    edges = path_edges(obj)
    if isinstance(edges, str):
        return edges
    sup = support_face(obj)
    p = params(obj)
    h = _input_hash()
    key_tool = tool
    if p["method"] != "analytic" and abs(float(getattr(obj, "Offset", 0.0))) > 1e-9:
        # the offset solid is not built the same to the last digit every time: the tool itself and the numbers are the key
        key_tool = tool_shape(obj, offset=False)
        h.update(repr((float(obj.Offset), obj.OffsetJoin)).encode())
    for s in [key_tool] + edges + ([sup] if sup is not None else []):
        h.update(_geo_key(s).encode())
    h.update(repr(sorted(p.items())).encode())
    return tool, edges, sup, p, h.hexdigest()


def compute(tool, edges, sup, p, progress=None, cancel=None):
    """Supurulmus kati ya da hata metni (iptalde "cancelled"). Arka plan is parcaciginda da cagrilabilir."""
    p = dict(p)
    del LAST_NOTES[:]
    meth = p.pop("method", "exact")
    if meth == "analytic":
        return compute_analytic(tool, edges, sup, p, cancel=cancel, progress=progress)
    if meth == "raytraced":
        r = compute_raytraced(tool, edges, p, cancel=cancel, progress=progress)
        if not isinstance(r, str) or r == "cancelled" or (cancel is not None and cancel.is_set()):
            return r
        App.Console.PrintWarning("Body Sweep: the ray-traced method failed (%s); continuing with the Exact method\n" % r)
        first = r
        LAST_NOTES.append(QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Ray-traced failed, made with the Exact method"))
        if progress:
            progress(translate("PimpMyFreeCAD", "Ray-traced failed, using the Exact method..."))
        r = _compute_exact(tool, edges, sup, p, progress, cancel)
        if isinstance(r, str) and r != "cancelled":        # its reason ("the tool must be convex, use Ray-traced") would mislead
            del LAST_NOTES[:]
            return first
        return r
    return _compute_exact(tool, edges, sup, p, progress, cancel)


def _compute_exact(tool, edges, sup, p, progress=None, cancel=None):
    """The method has lengths of its own (steps, shortest strips) made for tools of some centimetres; a tool of a millimetre lost up
    to 40 % of its sweep. Small ones are therefore calculated enlarged. A result that is not the sweep, or in pieces, is tried once more, larger."""
    b = tool.BoundBox
    size = max(b.XLength, b.YLength, b.ZLength)
    notes = len(LAST_NOTES)
    k = max(1.0, 20.0 / size)
    r = _exact_at(k, size, tool, edges, sup, p, progress, cancel)
    if r is None or k > 1.0 and not isinstance(r, str) and len(r.Solids) > 1:      # (an end that did not join: a notch at its seam)
        first, kept = r, LAST_NOTES[notes:]
        del LAST_NOTES[notes:]
        r = _exact_at(max(4.0 * k, 100.0 / size), size, tool, edges, sup, p, progress, cancel)
        if first is not None and r != "cancelled" and (r is None or isinstance(r, str) or len(r.Solids) > 1):
            LAST_NOTES[notes:] = kept
            return first
    if r is None:
        del LAST_NOTES[notes:]
        return translate("PimpMyFreeCAD", "Body Sweep (Exact): the result is not the right shape; use another method")
    return r


def _exact_at(k, size, tool, edges, sup, p, progress, cancel):
    """The Exact method with everything enlarged k times; solid in the real size, error text, or None: not the right shape."""
    from . import bodysweep as bs
    import time
    t0 = time.time()
    # (the method's own log is for developers; the panel shows the seconds, in the user's language)
    say = None if progress is None else (lambda _s: progress(translate("PimpMyFreeCAD", "Exact sweep... %d s") % (time.time() - t0)))
    t, E, face, q = tool, edges, sup, dict(p)
    if k > 1.0:
        o = App.Vector()
        t, E = tool.scaled(k, o).Solids[0], [e.scaled(k, o).Edges[0] for e in edges]
        face = None if sup is None else sup.scaled(k, o).Faces[0]
        for n in ("sec_tol", "fit_tol"):
            if n in q:
                q[n] *= k
    out = bs.run(None, t, E, None, face, show=False, verify=False, progress=say, cancel=cancel, **q) or {}
    if "error" in out:
        return out["error"]
    res = out.get("res")
    if res is None or res.isNull() or not res.Solids:
        return QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Body Sweep: the sweep gave no solid")
    if k > 1.0:
        res = res.scaled(1.0 / k, App.Vector())
    if len(res.Solids) > 1:
        LAST_NOTES.append(translate("PimpMyFreeCAD", "Exact: the ends could not be joined, the result is in %d pieces") % len(res.Solids))
        return res
    return None if _not_the_sweep(tool, edges, sup, p, res.Solids[0], size) else res.Solids[0]


def _not_the_sweep(tool, edges, sup, p, sol, size):
    """The solid against the moving tool (bodysweep_check): with curved turned tools the Exact method can close a valid solid
    that lacks up to a fifth of the volume."""
    from .bodysweep_ball import radius
    from .bodysweep_check import wrong
    from .bodysweep_motion import ToolMotion
    if radius(tool) is not None and len(sol.Faces) <= 3:    # one pipe and two half balls: its radius is measured while it is made
        return False
    try:
        m = ToolMotion(tool, edges, orient=p.get("orient", "z"), support=sup, twist_deg=p.get("twist_deg", 0.0))
        if m.jump:                                         # closed path, twist not a whole turn: nothing to compare with
            return False

        def pose(s):
            o, M = m._frame(s)
            return M @ m.M0.T, o
        limit = max(0.02, 1.5 * p.get("fit_tol", 0.0) / size)       # of the tool's size; a coarse Tolerance is the user's choice
        return wrong(tool, sol, pose, m.L, min(limit, 0.1)) is not None
    except Exception as e:                                 # the check itself could not be made: the result stays as before
        App.Console.PrintLog("Body Sweep: the shape check did not run (%s)\n" % e)
        return False


def compute_analytic(tool, edges, sup, p, cancel=None, progress=None):
    """Analytic method. 2D (planar) paths: the path is split into circular arcs and every arc is swept by an exact revolve
    (bodysweep_arcs). 3D paths, and planar ones that cannot be done that way: the envelope from formulas
    (bodysweep_analytic3d). Solid or error text; no fall-back, the panel shows why it does not apply."""
    import numpy as np
    from . import bodysweep as bs
    from . import bodysweep_arcs as arcs
    c = tool.CenterOfMass
    total = sum(e.Length for e in edges)
    try:
        pts, _ = bs.guide_points(edges, np.array([c.x, c.y, c.z]), step=max(0.25, total / 4000))
    except Exception:
        return translate("PimpMyFreeCAD", "Body Sweep: the path could not be read")
    q = dict(p)
    q["has_support"] = sup is not None
    off = float(q.pop("offset", 0.0))
    q["offset"] = 0.0
    if abs(off) > 1e-9:
        if off < 0:
            return translate("PimpMyFreeCAD", "Body Sweep (Analytic): a negative offset is not supported; use a positive offset or another method")
        q["merge"] = False
    r = None
    if q.get("orient") != "path" and abs(q.get("twist_deg", 0.0)) < 1e-9 and np.ptp(pts[:, 2]) < 1e-6:
        q["orient"] = "path"                               # a level path: World Z and Follow path are the same motion
    from .bodysweep_ball import radius
    planar = radius(tool) is None and not isinstance(arcs.path_frame(pts), str)        # (a ball: bodysweep_ball)
    if planar and _slanted(tool, pts):
        # walls neither level nor upright would become a staircase of thin layers in the 2D method; the envelope from
        # formulas gives them as smooth surfaces, if the tool fits
        from . import bodysweep_analytic3d as a3
        if a3.fits(tool, edges, q.get("orient", "path"), -q.get("twist_deg", 0.0)):
            planar = False
    elif planar and any(type(e.Curve).__name__ not in ("Line", "LineSegment", "Circle", "ArcOfCircle") for e in edges) \
            and q.get("orient", "path") == "path" and abs(q.get("twist_deg", 0.0)) < 1e-9:
        from .bodysweep_level import level_sweep           # a free curve would become dozens of arcs, each with its own strip
        planar = level_sweep(edges, tool) is None
    if planar:
        r = arcs.sweep(tool, pts, q, cancel=cancel, progress=progress)
        if not isinstance(r, str) and arcs.sweep.notes:
            LAST_NOTES.append(arcs.sweep.notes)
    if r is None or (isinstance(r, str) and r != "cancelled"):
        why = _analytic3d_options(q)
        if why is None:
            from . import bodysweep_analytic3d as a3
            t3 = _offset_sharp(tool, off, p.get("join", "Round")) if off > 1e-9 else tool
            r3 = t3 if isinstance(t3, str) else a3.sweep(
                t3, edges, cancel=cancel, progress=progress, orient=q.get("orient", "path"),
                twist_deg=-q.get("twist_deg", 0.0))        # a positive twist turns as with the Ray-traced method
            if not isinstance(r3, str):
                if a3.sweep.notes:
                    LAST_NOTES.append(a3.sweep.notes)
                if off > 1e-9:
                    LAST_NOTES.append("offset %.3f" % off)
                return r3                                  # the offset is already in it
            if r is None and radius(tool) is None and _flat_path(pts) and r3 != "cancelled":        # it fitted, but no solid came of it: the 2D method
                r = arcs.sweep(tool, pts, q, cancel=cancel, progress=progress)
                if isinstance(r, str) and r != "cancelled" and arcs.sweep.sliced:
                    r = r3
                if not isinstance(r, str) and arcs.sweep.notes:
                    LAST_NOTES.append(arcs.sweep.notes)
            elif r is None or arcs.sweep.sliced or r3 == "cancelled" or q.get("orient") != "path" or abs(q.get("twist_deg", 0.0)) > 1e-9:
                r = r3
        elif r is None:
            r = why
    if isinstance(r, str) or abs(off) <= 1e-9:
        return r
    # Minkowski sums are associative: sweep(tool offset by d) == (sweep of the tool) offset by d
    join = 0 if p.get("join", "Round") == "Round" else 2
    try:
        o2 = r.makeOffsetShape(off, 1e-4 * max(r.BoundBox.DiagonalLength, 1.0), join=join, fill=False)
        o2 = o2.Solids[0] if o2.Solids else Part.Solid(Part.Shell(o2.Faces))
    except Exception:
        o2 = None
    if o2 is None or o2.isNull() or not o2.isValid() or o2.Volume <= 0:
        return translate("PimpMyFreeCAD", "Body Sweep: the tool could not be offset by %.3f mm") % off
    LAST_NOTES.append("offset %.3f" % off)
    return o2


def _flat_path(pts):
    from . import bodysweep_arcs as arcs
    return not isinstance(arcs.path_frame(pts), str)


def _slanted(tool, pts):
    """True when the 2D method would cut the tool into thin layers."""
    from . import bodysweep_arcs as arcs
    try:
        tl = tool.copy()
        tl.transformShape(arcs._matrix(*arcs.path_frame(pts)), True)
        return isinstance(arcs.tool_layers(tl), str) or bool(arcs.tool_layers.approx)
    except Exception:
        return False


def _offset_sharp(tool, off, join):
    """The tool grown by off with sharp corners: a prism stays a prism and a turned solid a turned one, so the envelope
    formulas still apply (with round corners they would not). Solid or error text."""
    from .bodysweep_ball import radius, grown
    if radius(tool) is not None:
        return grown(tool, off)                            # the same for both kinds of corners: a ball has none
    if join != "Sharp":
        return QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Body Sweep (Analytic): on 3D paths the offset works with Sharp corners only")
    try:
        o = tool.makeOffsetShape(off, 1e-4 * max(tool.BoundBox.DiagonalLength, 1.0), join=2, fill=False)
        o = o.Solids[0] if o.Solids else Part.Solid(Part.Shell(o.Faces))
        if o.isValid() and o.Volume > tool.Volume:
            return o
    except Exception:
        pass
    return translate("PimpMyFreeCAD", "Body Sweep: the tool could not be offset by %.3f mm") % off


def _analytic3d_options(p):
    """The settings the closed-form envelope needs (as the 2D method): error text or None."""
    if p.get("has_support"):
        return QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Body Sweep (Analytic): a support face is not supported; remove it or use another method")
    return None


def _freecadcmd():
    import sys
    base = os.path.dirname(sys.executable)
    for n in ("freecadcmd", "FreeCADCmd", "FreeCADCmd.exe", "freecadcmd.exe", "freecadcmd-python"):
        q = os.path.join(base, n)
        if os.path.exists(q):
            return q
    return None


def compute_raytraced(tool, edges, p, cancel=None, progress=None, timeout=900):
    """EXPERIMENTAL ray-traced sweep, in a separate freecadcmd process (a long OCC call cannot freeze the GUI, can be
    cancelled and killed). Tries shadow caps, then fused ends, then a coarse sweep. Solid or error text."""
    import json, shutil, tempfile, time
    # subprocess: runs FreeCAD's own freecadcmd on the worker script next to this file, argument list, no shell
    import subprocess  # nosec B404
    exe = _freecadcmd()
    if exe is None:
        return translate("PimpMyFreeCAD", "Body Sweep (experimental): freecadcmd was not found next to FreeCAD's Python")
    work = tempfile.mkdtemp(prefix="pda_rt_")
    try:
        tool.exportBrep(os.path.join(work, "tool.brep"))
        Part.Compound(edges).exportBrep(os.path.join(work, "path.brep"))
        with open(os.path.join(work, "in.json"), "w", encoding="utf-8") as f:
            json.dump({"twist_deg": p.get("twist_deg", 0.0),
                       "mode": "rmf" if p.get("orient") == "path" else "zup"}, f)
        worker = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bodysweep_rt_worker.py")
        env = dict(os.environ, PDA_RT_WORK=work)
        proc = subprocess.Popen([exe, worker], env=env, cwd=work,  # nosec B603
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        t0 = time.time()
        while proc.poll() is None:
            if cancel is not None and cancel.is_set():
                proc.kill()
                return "cancelled"
            if time.time() - t0 > timeout:
                proc.kill()
                return translate("PimpMyFreeCAD", "Body Sweep (experimental): time limit exceeded; the shape is outside the tool's limits")
            if progress:
                progress(translate("PimpMyFreeCAD", "Ray-traced sweep (experimental)... %d s") % (time.time() - t0))
            time.sleep(0.3)
        try:
            with open(os.path.join(work, "out.json"), encoding="utf-8") as f:
                res = json.load(f)
        except Exception:
            return translate("PimpMyFreeCAD", "Body Sweep (experimental): the calculation stopped without a result")
        if not res.get("ok"):
            if res.get("code") == "outside_limits":
                App.Console.PrintWarning("Body Sweep (experimental): %s\n" % res.get("error", ""))
                return translate("PimpMyFreeCAD", "Body Sweep (experimental): this shape is outside the tool's limits, the operation could not be completed")
            return res.get("error") or translate("PimpMyFreeCAD", "Body Sweep (experimental): failed")
        for w in res.get("warnings", []):
            App.Console.PrintWarning("Body Sweep (experimental): %s\n" % w)
        notes = {"fast": QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Ray-traced: shadow caps"),     # tam metinler: cevrilebilir
                 "standard": QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Ray-traced: fused ends (slower)"),
                 "coarse": QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Ray-traced: coarse fused ends"),
                 "closed": QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Ray-traced: closed path, no caps")}
        LAST_NOTES.append(notes.get(res.get("method"), "Ray-traced: %s" % (res.get("method") or "?")))
        return Part.read(os.path.join(work, "out.brep"))
    finally:
        shutil.rmtree(work, ignore_errors=True)


def is_stale(obj):
    """Saklanan zarf girdilere uymuyor mu (hesap gerekir)."""
    got = inputs(obj)
    return isinstance(got, str) or got[4] != obj.InputKey or obj.SweptShape.isNull()


# --- supurme nesnesi ---
class BodySweep:
    """BodySweep (Part::FeaturePython): supurulmus zarf."""

    def __init__(self, obj):
        obj.addProperty("App::PropertyLinkGlobal", "Tool", "Body Sweep", "The solid swept along the path (any Body / Part)")
        obj.addProperty("App::PropertyLinkSubListGlobal", "Path", "Body Sweep", "Path: edges, a wire or a sketch")
        obj.addProperty("App::PropertyEnumeration", "Orientation", "Body Sweep",
                        "Follow path: the tool turns with the path (rotation-minimizing frame, also on vertical and 3D "
                        "paths). World Z: the tool's up stays toward Z")
        obj.Orientation = ORIENT
        obj.addProperty("App::PropertyLinkSubGlobal", "SupportFace", "Body Sweep",
                        "Optional face: the tool stays normal to it (overrides Orientation)")
        obj.addProperty("App::PropertyAngle", "Twist", "Body Sweep",
                        "Total turn of the tool about the path along its length, -360 to 360 degrees")
        obj.addProperty("App::PropertyLength", "Tolerance", "Body Sweep",
                        "Largest deviation of the envelope: smaller is more exact and slower (0.2 mm for a quick draft)")
        obj.Tolerance = 0.02
        method_prop(obj)
        obj.Method = "Raytraced"
        obj.addProperty("App::PropertyLinkListGlobal", "Targets", "Body Sweep",
                        "Bodies / solids cut by the sweep (managed by the panel)")
        obj.setPropertyStatus("Targets", "ReadOnly")
        obj.addProperty("Part::PropertyPartShape", "SweptShape", "Body Sweep", "Stored swept solid")
        obj.addProperty("App::PropertyString", "InputKey", "Body Sweep", "Inputs the stored swept solid was made from")
        obj.addProperty("App::PropertyBool", "Pending", "Body Sweep", "Not computed yet (new object, panel open)")
        for n in ("SweptShape", "InputKey", "Pending"):
            obj.setPropertyStatus(n, ["Hidden", "Output"])
        obj.Proxy = self

    def execute(self, obj):
        if obj.Pending:                                    # yeni nesne: panel arka planda hesaplar
            obj.Shape = obj.SweptShape.copy() if not obj.SweptShape.isNull() else Part.Shape()
            return
        got = inputs(obj)
        if isinstance(got, str):
            raise RuntimeError(translate("PimpMyFreeCAD", got))
        tool, edges, sup, p, key = got
        if key != obj.InputKey or obj.SweptShape.isNull():
            App.Console.PrintMessage(translate("PimpMyFreeCAD", "Body Sweep: the inputs changed, computing the sweep (this can take minutes)...\n"))
            swept = compute(tool, edges, sup, p)
            if isinstance(swept, str):
                raise RuntimeError(translate("PimpMyFreeCAD", "Body Sweep: the sweep failed (%s)") % swept)
            obj.SweptShape = swept
            obj.InputKey = key
        obj.Shape = obj.SweptShape.copy()

    def onDocumentRestored(self, obj):
        method_prop(obj)

    def dumps(self):
        return None

    def loads(self, state):
        return None


class ViewProviderBodySweep:
    def __init__(self, vobj):
        vobj.Proxy = self

    def attach(self, vobj):
        self.Object = vobj.Object

    def claimChildren(self):
        """Yol sketch'i agacta Body Sweep'in altinda (Pipe gibi). Arac kati (ayri Body) alinmaz: kendi yerinde kalir."""
        obj = getattr(self, "Object", None)
        if obj is None:
            return []
        objs = []
        try:
            objs = [o for o, _ in (obj.Path or [])]
            if obj.SupportFace:
                objs.append(obj.SupportFace[0])
        except Exception:
            pass
        return rp.claim_inputs(obj, objs)

    def doubleClicked(self, vobj):
        import FreeCADGui as Gui
        Gui.ActiveDocument.setEdit(vobj.Object, 0)
        return True

    def setEdit(self, vobj, mode=0):
        if mode != 0:
            return None
        from . import bodysweep_gui
        bodysweep_gui.start(vobj.Object)
        return True

    def unsetEdit(self, vobj, mode=0):
        if mode != 0:
            return None
        from . import bodysweep_gui
        bodysweep_gui.stop()
        return True

    def getIcon(self):
        return os.path.join(ICONS, "pda_bodysweep.svg")

    def dumps(self):
        return None

    def loads(self, state):
        return None


# --- Body'deki kesme adimi ---
class BodySweepCut:
    """BodySweepCut (PartDesign FeatureSubtractivePython): zarfi kendi Body'sinden keser."""

    def __init__(self, obj):
        obj.addProperty("App::PropertyLinkGlobal", "Sweep", "Body Sweep", "The Body Sweep whose envelope is cut")
        if "Refine" not in obj.PropertiesList:
            obj.addProperty("App::PropertyBool", "Refine", "Base", "Merge coplanar faces of the result")
        obj.Refine = True
        obj.Proxy = self

    def execute(self, obj):
        base = rp._base(obj)
        sw = obj.Sweep
        if base is None:
            raise RuntimeError(translate("PimpMyFreeCAD", "Body Sweep: the Body has no solid to cut"))
        if sw is None or sw.Shape.isNull() or not sw.Shape.Solids:
            obj.Shape = base                               # zarf henuz hesaplanmadi: govde degismez
            return
        swept = sw.Shape.copy()
        body = obj.getParentGeoFeatureGroup()
        if body is not None:                               # zarftan Body'nin kendi koordinatina
            swept.transformShape(_frame_of(obj).inverse().multiply(_frame_of(sw)).toMatrix())
        # dogrudan kesme: rp._combine'in hacim denetimi burada kullanilmaz, cunku hizli yontemin yogun B-spline
        # katisinda OCC Volume %5'e kadar yanlis cikiyor ve dogru kesimi reddediyordu (3d-sweep-box: 2.4 s, None)
        res = None
        for fuzzy in (0.0, 1e-3, 0.01):
            try:
                r = base.copy().cut(swept.copy(), fuzzy) if fuzzy else base.copy().cut(swept.copy())
                if obj.Refine:
                    try:
                        r = r.removeSplitter()
                    except Exception:
                        pass
            except Exception:
                continue
            if r.isValid() and r.Solids:
                res = r.Solids[0] if len(r.Solids) == 1 else r
                break
        if res is None:
            raise RuntimeError(translate("PimpMyFreeCAD", "Body Sweep: the cut from the Body failed"))
        obj.AddSubShape = swept
        obj.Shape = res

    def dumps(self):
        return None

    def loads(self, state):
        return None


class ViewProviderBodySweepCut:
    def __init__(self, vobj):
        vobj.Proxy = self

    def attach(self, vobj):
        self.Object = vobj.Object

    def doubleClicked(self, vobj):                         # duzenleme supurme nesnesinde
        import FreeCADGui as Gui
        sw = vobj.Object.Sweep
        if sw is not None:
            Gui.ActiveDocument.setEdit(sw, 0)
        return True

    def getIcon(self):
        return os.path.join(ICONS, "pda_bodysweepcut.svg")

    def dumps(self):
        return None

    def loads(self, state):
        return None


# --- hedefler ---
def _display(obj):
    """Ekran ucgenlemesi orta incelikte: hizli yontemin yogun B-spline yuzeyi 0.05 mm sapmayla cizilirken FreeCAD
    dakikalarca donuyordu (3d-sweep-box, 128 x 330 kontrol noktasi)."""
    obj.ViewObject.Deviation = 0.2
    obj.ViewObject.AngularDeflection = 12.0


def body_of(o):
    """Nesnenin PartDesign Body'si (Body'nin kendisi de olabilir) ya da None."""
    if o is None:
        return None
    if o.TypeId == "PartDesign::Body":
        return o
    b = o.getParentGeoFeatureGroup() if hasattr(o, "getParentGeoFeatureGroup") else None
    return b if b is not None and b.TypeId == "PartDesign::Body" else None


def cuts_of(sweep):
    """Supurmeyi kullanan kesme nesneleri: BodySweepCut adimlari ve Part Cut'lar."""
    out = []
    for o in sweep.InList:
        if "Sweep" in o.PropertiesList and getattr(o, "Sweep", None) is sweep:
            out.append(o)
        elif o.TypeId == "Part::Cut" and o.Tool is sweep:
            out.append(o)
    return out


def target_of(cut):
    return cut.Base if cut.TypeId == "Part::Cut" else body_of(cut)


def sync_targets(sweep):
    """Targets listesine gore kesme nesnelerini kur / sil: Body'ye BodySweepCut adimi (ucuna), katiya Part Cut."""
    doc = sweep.Document
    want = []
    for t in sweep.Targets:                                # ayni govde iki kez kesilmez
        if t is not None and t not in want:
            want.append(t)
    have = {}
    for c in cuts_of(sweep):
        have.setdefault(target_of(c), []).append(c)
    for t, cs in list(have.items()):
        if t in want:
            continue
        for c in cs:
            if c.TypeId == "Part::Cut":
                if c.Base is not None and App.GuiUp:
                    c.Base.ViewObject.Visibility = True
            else:
                b = body_of(c)
                if b is not None:
                    b.removeObject(c)
            doc.removeObject(c.Name)
    made = []
    for t in want:
        if t in have:
            continue
        b = body_of(t)
        if b is not None:
            c = b.newObject("PartDesign::FeatureSubtractivePython", "BodySweepCut")
            BodySweepCut(c)
            c.Sweep = sweep
            if App.GuiUp:
                ViewProviderBodySweepCut(c.ViewObject)
                _display(c)
        else:
            c = doc.addObject("Part::Cut", "BodySweepCut")
            p = part_of(t)
            if p is not None and p is part_of(sweep):
                p.addObject(c)
            c.Base, c.Tool = t, sweep
        made.append(c)
    return made


OPTIONAL_PACKAGES = ("scipy", "shapely")   # package.xml'de opsiyonel: yalniz Body Sweep kullanir


def missing_packages():
    """Body Sweep'in ihtiyac duydugu ama kurulu olmayan Python paketleri (ice aktarmadan bakar)."""
    import importlib.util
    return [n for n in OPTIONAL_PACKAGES if importlib.util.find_spec(n) is None]


def _input_hash():
    """Girdi anahtari icin hash (degisiklik tespiti, guvenlik amacli degil). MD5 korunur: kayitli belgelerdeki InputKey
    degerleri ayni kalir, eski Body Sweep'ler bosuna yeniden hesaplanmaz."""
    try:
        return hashlib.md5(usedforsecurity=False)
    except TypeError:                                      # Python < 3.9
        return hashlib.md5()  # nosec B324


def make(doc, tool=None, path=None, targets=None):
    """Yeni Body Sweep (hesaplanmamis: panel hesaplar ve hedefleri baglar)."""
    obj = doc.addObject("Part::FeaturePython", "BodySweep")
    BodySweep(obj)
    obj.Pending = True
    if tool is not None:
        obj.Tool = tool
    if path:
        obj.Path = path
        auto_method(obj)
    if targets:
        obj.Targets = targets
    settle(obj)
    if App.GuiUp:
        ViewProviderBodySweep(obj.ViewObject)
        _display(obj)
        obj.ViewObject.Visibility = not targets            # kesilecek govde varsa zarf gizli
    return obj


def classify(selection):
    """Secimden alet, yol ve kesilecekler. Sira: once alet katisi, sonra yol (sketch / kenarlar), sonra kesilecek
    govdeler. (alet ya da None, yol listesi, hedef listesi)."""
    tool, path, targets = None, [], []
    for so in selection:
        o = so.Object
        edges = [s for s in so.SubElementNames if s.split(".")[-1].startswith("Edge")]
        if rp._is_sketch(o) or (hasattr(o, "Shape") and not o.Shape.Faces and o.Shape.Edges):
            path.append((o, ""))
        elif edges:
            path += [(o, s) for s in edges]
        elif hasattr(o, "Shape") and o.Shape.Solids:
            o = body_of(o) or o
            if tool is None:
                tool = o
            elif o is not tool and o not in targets:
                targets.append(o)
    return tool, path, targets


def _is_sweep(o):
    props = getattr(o, "PropertiesList", [])
    return "SweptShape" in props and "InputKey" in props


def _is_sweep_cut(o):
    return "Sweep" in getattr(o, "PropertiesList", []) and o.TypeId == "PartDesign::FeatureSubtractivePython"


def needs_relink(o):
    """Body Sweep (Cut) ozellikleri olan ama bu eklentiye bagli olmayan nesne ("Relink objects" komutu, onayla)."""
    if _is_sweep(o):
        return not isinstance(getattr(o, "Proxy", None), BodySweep)
    return _is_sweep_cut(o) and not isinstance(getattr(o, "Proxy", None), BodySweepCut)


def relink(o):
    """Saklanan zarf (SweptShape) korunur: yeniden hesap gerekmez, nesne dokunulmadan kalir."""
    if _is_sweep(o):
        o.Proxy = BodySweep.__new__(BodySweep)
        if App.GuiUp:
            o.ViewObject.Proxy = ViewProviderBodySweep.__new__(ViewProviderBodySweep)
    else:
        o.Proxy = BodySweepCut.__new__(BodySweepCut)
        if App.GuiUp:
            o.ViewObject.Proxy = ViewProviderBodySweepCut.__new__(ViewProviderBodySweepCut)
