# -*- coding: utf-8 -*-
# Pimp My FreeCAD - FreeCAD commands (toolbar / menu). Copyright (c) 2026 Sedat Kuran - MIT License
import os
import traceback

import FreeCAD as App
import FreeCADGui as Gui

from .i18n import translate, QT_TRANSLATE_NOOP
from . import ICONPATH

ICON = os.path.join(ICONPATH, "pda_addins.svg")
PREFIX = "PimpMyFreeCAD_"              # komut adlari: eklentinin adiyla (baska eklentilerle cakismaz)

# Komut turleri (CmdType). Araclar belgeyi degistirir ve kendi geri alma adimlarini acar; gorunum ve secenek komutlari
# belgeyi degistirmez, gorev paneli acikken de kullanilabilir.
TOOL_TYPE = "AlterDoc|Alter3DView|AlterSelection"
VIEW_TYPE = "ForEdit|NoTransaction"


def _create(doc, title, build, finish=None, keep_open=False):
    """Olusturma adimi tek bir geri alma (undo) adiminda: build() nesneyi yapar (ya da hata metni dondurur), finish(new)
    gorunurluk gibi son dokunuslari yapar. Hata metninde ya da istisnada adim tamamen geri alinir, yarim nesne kalmaz.
    keep_open: islem acik kalir, ardindan acilan gorev paneli ona devam eder ve OK / Cancel ile kapatir (FreeCAD'in
    kendi Pad'i gibi: olusturma + panel tek adim). Yeni nesne ya da None."""
    doc.openTransaction(title)
    try:
        new = build()
        if isinstance(new, str):
            doc.abortTransaction()
            App.Console.PrintWarning(translate("PimpMyFreeCAD", new) + "\n")
            return None
        doc.recompute()
        if finish is not None:
            finish(new)
    except Exception:
        doc.abortTransaction()
        App.Console.PrintError("Pimp My FreeCAD: %s failed\n%s" % (title, traceback.format_exc()))
        return None
    if not keep_open:
        doc.commitTransaction()
    return new


def _open_panel(gui_module, new):
    """Yeni nesnenin gorev panelini ac. Olusturma islemi aciktir: panel ona devam eder, OK kaydeder, Cancel (ya da panel
    acikken Ctrl+Z) yeni nesneyi tamamen geri alir (gui_module.fresh). Panel acilamazsa nesne kaydedilir."""
    doc = new.Document
    gui_module.fresh = new
    try:
        Gui.ActiveDocument.setEdit(new, 0)
    except Exception:
        App.Console.PrintError("Pimp My FreeCAD: the task panel could not be opened\n%s" % traceback.format_exc())
    finally:
        gui_module.fresh = None
    if not Gui.ActiveDocument.getInEdit() and App.getActiveTransaction():
        doc.commitTransaction()

class _Tool:
    """Modelleme araci: belgeyi degistirir, olusturma adimini _create ile tek geri alma adiminda yapar."""
    CMD_TYPE = TOOL_TYPE

    def GetResources(self):
        return dict(self.resources(), CmdType=self.CMD_TYPE)


class _ViewCommand(_Tool):
    """Gorunum / secenek komutu: belgeyi degistirmez, gorev paneli acikken de calisir."""
    CMD_TYPE = VIEW_TYPE



class _RailPipe(_Tool):
    """PartDesign Body'de Rail Pipe (ekler) / Rail Groove (oyar): secili bir ya da iki profil (duz yuz ya da kapali
    sketch) arasinda kilavuz egri boyunca supurme (railpipe)."""

    def __init__(self, subtractive):
        self.sub = subtractive

    def resources(self):
        if self.sub:
            return {"Pixmap": "pda_railgroove.svg", "MenuText": QT_TRANSLATE_NOOP("PimpMyFreeCAD_RailGroove", "Rail Groove"),
                    "ToolTip": QT_TRANSLATE_NOOP("PimpMyFreeCAD_RailGroove", "PartDesign: cut a groove along a guide curve from a flat face or closed sketch (and "
                                 "to a second one). Edit GuidePoints, Tension and EndScale in the property view")}
        return {"Pixmap": "pda_railpipe.svg", "MenuText": QT_TRANSLATE_NOOP("PimpMyFreeCAD_RailPipe", "Rail Pipe"),
                "ToolTip": QT_TRANSLATE_NOOP("PimpMyFreeCAD_RailPipe", "PartDesign: add a pipe along a guide curve from a flat face or closed sketch to a "
                             "second one or a free end. An open sketch or curve in the selection becomes the path")}

    def IsActive(self):
        return App.ActiveDocument is not None

    def Activated(self):
        from . import railpipe
        path = None             # acik sketch / egri: kesitlerin izledigi yol
        prof = []               # (nesne, "FaceN"), kapali kenarlar icin (nesne, ["EdgeN", ...]), sketch icin (sketch, None)
        for so in Gui.Selection.getSelectionEx():
            if railpipe._is_sketch(so.Object):        # sketch: kenarina tiklanmis ya da agacta secili
                faces = [s for s in so.SubElementNames if s.startswith("InternalFace")]
                inner = _sketch_inner_loops(so)
                if not faces and railpipe._closed_wire(so.Object.Shape) is None and so.Object.Shape.Edges:
                    path = path or (so.Object, [])
                    continue
                if faces:                                  # sketch'in icine tiklandi (27.1): tiklanan yuz, delikleriyle
                    prof += [(so.Object, s) for s in faces]
                elif inner:                                # ic halkaya (or. karenin icindeki daire) tiklandi
                    prof += inner
                elif all(p[0] is not so.Object for p in prof):
                    prof.append((so.Object, None))
            elif so.SubElementNames:
                prof += [(so.Object, sub) for sub in so.SubElementNames if sub.startswith("Face")]
                loops = _edge_profiles(so)
                prof += loops
                rest = [s for s in so.SubElementNames if s.startswith("Edge") and not any(s in p[1] for p in loops)]
                path = path or ((so.Object, rest) if rest else None)
            elif hasattr(so.Object, "Shape") and not so.Object.Shape.Faces and so.Object.Shape.Edges \
                    and railpipe._closed_wire(so.Object.Shape) is None:
                path = path or (so.Object, [])              # helis, Draft egrisi...
            elif hasattr(so.Object, "Shape") and len(so.Object.Shape.Faces) == 1:
                prof.append((so.Object, "Face1"))           # agacta secilen tek yuzlu nesne (or. Binder)
        if not 1 <= len(prof) <= 2:
            App.Console.PrintWarning(translate("PimpMyFreeCAD", "Rail Pipe: select one or two flat faces, closed edges or closed "
                                       "sketches of a PartDesign Body.\n"))
            return
        obj = prof[0][0]
        doc = obj.Document
        end = prof[1] if len(prof) > 1 else None
        # Part workbench'te: Body disinda kendi basina kati. PartDesign'da "own Body" secenegi acikken: yeni Body.
        part = not self.sub and _workbench() == "PartWorkbench"
        own = not self.sub and not part and own_body()
        if not (part or own):
            bodies = [p[0].getParentGeoFeatureGroup() if hasattr(p[0], "getParentGeoFeatureGroup") else None
                      for p in prof + ([path] if path else [])]
            body = bodies[0]
            if any(b is None or b.TypeId != "PartDesign::Body" or b is not body for b in bodies):
                if self.sub:
                    App.Console.PrintWarning(translate("PimpMyFreeCAD", "Rail Pipe: the faces must belong to a PartDesign Body.\n"))
                    return
                own = True                                 # profiller ayri nesnelerde: boru kendi Body'sinde

        def build():
            if part:
                return railpipe.make_part(doc, prof[0], end, path)
            if own:
                return railpipe.make_own_body(doc, prof[0], end, path)
            return railpipe.make(body, prof[0], end, self.sub, path=path)

        def finish(new):                                   # ayni geri alma adiminda: undo sketch'i de geri getirir
            for p in prof:                                 # PartDesign gibi: kullanilan sketch'ler gizlenir
                if p[1] is None or railpipe._is_sketch(p[0]):
                    p[0].ViewObject.Visibility = False
            if path and not path[1]:
                path[0].ViewObject.Visibility = False
            if "Invalid" not in new.State and getattr(new, "BaseFeature", None) is not None:
                new.BaseFeature.ViewObject.Visibility = False
                new.ViewObject.Visibility = True

        new = _create(doc, translate("PimpMyFreeCAD", "Rail Groove") if self.sub else translate("PimpMyFreeCAD", "Rail Pipe"), build, finish)
        if new is None:
            return
        if "Invalid" in new.State:
            App.Console.PrintWarning(translate("PimpMyFreeCAD", "Rail Pipe: the first sweep failed; adjust GuidePoints in the property "
                                       "view.\n"))
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(new)


class _MagicLoft(_Tool):
    """Magic Loft (ekler) / Magic Loft Cut (oyar): secili kapali kesitler arasinda temiz yuzey; acik sketch / egriler
    rehber olur (magicloft). Gorev paneli hemen acilir: sira, uc kisitlari, rehberler."""

    def __init__(self, subtractive):
        self.sub = subtractive

    def resources(self):
        if self.sub:
            return {"Pixmap": "pda_magicloftcut.svg", "MenuText": QT_TRANSLATE_NOOP("PimpMyFreeCAD_MagicLoftCut", "Magic Loft Cut"),
                    "ToolTip": QT_TRANSLATE_NOOP("PimpMyFreeCAD_MagicLoftCut", "PartDesign: cut a loft through two or more closed profiles, with selected or "
                                 "automatic guides")}
        return {"Pixmap": "pda_magicloft.svg", "MenuText": QT_TRANSLATE_NOOP("PimpMyFreeCAD_MagicLoft", "Magic Loft"),
                "ToolTip": QT_TRANSLATE_NOOP("PimpMyFreeCAD_MagicLoft", "PartDesign: add a clean loft through two or more closed profiles (also 3D edge loops), "
                             "with selected or automatic guides. Open curves in the selection become guides")}

    def IsActive(self):
        return App.ActiveDocument is not None

    def Activated(self):
        from . import magicloft
        prof, guides = magicloft.classify(Gui.Selection.getSelectionEx())
        if len(prof) < 2:
            App.Console.PrintWarning(translate("PimpMyFreeCAD", "Magic Loft: select at least two closed profiles (flat faces, closed edge "
                                       "loops or closed sketches); open curves become guides.\n"))
            return
        doc = prof[0][0].Document
        part = not self.sub and _workbench() == "PartWorkbench"
        own = not self.sub and not part and own_body("MagicLoftOwnBody")
        body = None
        if not (part or own):
            items = prof + guides
            bodies = [p[0].getParentGeoFeatureGroup() for p in items]
            body = bodies[0]
            if any(b is None or b.TypeId != "PartDesign::Body" or b is not body for b in bodies):
                if self.sub:
                    App.Console.PrintWarning(translate("PimpMyFreeCAD", "Magic Loft: the profiles must belong to a PartDesign Body.\n"))
                    return
                own = True

        def build():
            if part:
                return magicloft.make_part(doc, prof, guides)
            if own:
                return magicloft.make_own_body(doc, prof, guides)
            return magicloft.make(body, prof, guides, self.sub)

        def finish(new):
            for p in prof + guides:                        # PartDesign gibi: kullanilan sketch'ler gizlenir
                sketch = p[0].isDerivedFrom("Part::Part2DObject")   # icine tiklanmis sketch de (InternalFace)
                if (sketch or not p[1]) and getattr(p[0], "ViewObject", None) is not None:
                    p[0].ViewObject.Visibility = False
            base = getattr(new, "BaseFeature", None)      # Part: referans kati gizlenmez (degismiyor)
            if base is not None and "Invalid" not in new.State:
                base.ViewObject.Visibility = False
                new.ViewObject.Visibility = True

        new = _create(doc, translate("PimpMyFreeCAD", "Magic Loft Cut") if self.sub else translate("PimpMyFreeCAD", "Magic Loft"), build, finish, keep_open=True)
        if new is None:
            return
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(new)
        from . import magicloft_gui
        _open_panel(magicloft_gui, new)


class _MagicPad(_Tool):
    """Magic Pad: tek aracta Pad ve Pocket (magicpad). Secili kapali sketch ya da duz yuz; ok disari cekilince ekler,
    iceri itilince keser. Gorev paneli hemen acilir."""

    def resources(self):
        return {"Pixmap": "pda_magicpad.svg", "MenuText": QT_TRANSLATE_NOOP("PimpMyFreeCAD_MagicPad", "Magic Pad"),
                "ToolTip": QT_TRANSLATE_NOOP("PimpMyFreeCAD_MagicPad", "Pad and Pocket in one tool. Pull the arrow out of the solid to add, push it in to cut. "
                             "Up to body stops where the profile first meets the Body; twist and taper. In the Part "
                             "workbench it makes the pulled solid only, like Extrude")}

    def IsActive(self):
        return App.ActiveDocument is not None

    def Activated(self):
        from . import magicpad
        sel = Gui.Selection.getSelectionEx()
        prof, subs = None, []
        for so in sel:
            names = [s for s in so.SubElementNames if s.startswith("Face")]
            if names:
                prof, subs = so.Object, names               # birden cok yuz: her biri kendi normaliyle
                break
            if so.Object.isDerivedFrom("Part::Part2DObject"):
                prof = so.Object                           # sketch'in icine tiklandiysa (27.1) yalniz o bolge(ler)
                subs = [s for s in so.SubElementNames if s.startswith("InternalFace")]
                break
        if prof is None:
            App.Console.PrintWarning(translate("PimpMyFreeCAD", "Magic Pad: select a closed sketch or a flat face.\n"))
            return
        body = prof.getParentGeoFeatureGroup()
        in_body = body is not None and body.TypeId == "PartDesign::Body"
        # Part tezgahinda (ya da profil bir Body'de degilse): Body disinda, Base katisini degistiren Magic Pad
        part = _workbench() == "PartWorkbench" or not in_body
        doc = prof.Document

        def build():
            return magicpad.make_part(doc, prof, subs) if part else magicpad.make(body, prof, subs)

        def finish(new):
            sketch = prof.isDerivedFrom("Part::Part2DObject")   # icine tiklanmis sketch de (InternalFace) gizlenir
            if (sketch or not subs) and getattr(prof, "ViewObject", None) is not None:
                prof.ViewObject.Visibility = False
            base = getattr(new, "BaseFeature", None)      # Part: referans kati gizlenmez (degismiyor)
            if base is not None and "Invalid" not in new.State:
                base.ViewObject.Visibility = False
                new.ViewObject.Visibility = True

        new = _create(doc, translate("PimpMyFreeCAD", "Magic Pad"), build, finish, keep_open=True)
        if new is None:
            return
        Gui.Selection.clearSelection()
        from . import magicpad_gui
        _open_panel(magicpad_gui, new)


def _active_body():
    """Secili ya da etkin Body; ikisi de yoksa belgedeki tek Body."""
    for o in Gui.Selection.getSelection():
        g = o if o.TypeId == "PartDesign::Body" else o.getParentGeoFeatureGroup()
        if g is not None and g.TypeId == "PartDesign::Body":
            return g
    try:
        b = Gui.ActiveDocument.ActiveView.getActiveObject("pdbody")
    except Exception:
        b = None
    if b is not None:
        return b
    B = [o for o in App.ActiveDocument.Objects if o.TypeId == "PartDesign::Body"]
    return B[0] if len(B) == 1 else None


class _MagicFillet(_Tool):
    """Magic Fillet: secili kenarlara (ya da yuzun kenarlarina) sabit ya da kenar boyunca degisen yaricapli fillet
    (magicfillet). Gorev paneli hemen acilir."""

    def resources(self):
        return {"Pixmap": "pda_magicfillet.svg", "MenuText": QT_TRANSLATE_NOOP("PimpMyFreeCAD_MagicFillet", "Magic Fillet"),
                "ToolTip": QT_TRANSLATE_NOOP("PimpMyFreeCAD_MagicFillet", "PartDesign: round the selected edges, with one radius or with a radius that "
                             "changes along the edge. Put points on the edge and give each its own radius")}

    def IsActive(self):
        return App.ActiveDocument is not None

    def Activated(self):
        from . import magicfillet
        base, subs = None, []
        for so in Gui.Selection.getSelectionEx():
            names = [s for s in so.SubElementNames if s.startswith(("Edge", "Face"))]
            if names and base in (None, so.Object):
                base, subs = so.Object, subs + names
        if base is None:                                   # secim yok: panel acilir, kenarlar orada tiklanir
            body = _active_body()
            base = body.Tip if body is not None else None
        else:
            body = base.getParentGeoFeatureGroup()
        if body is None or body.TypeId != "PartDesign::Body" or base is None or not hasattr(base, "Shape") \
                or not base.Shape.Solids:
            App.Console.PrintWarning(translate("PimpMyFreeCAD", "Magic Fillet: select edges or faces of a PartDesign Body.\n"))
            return

        def finish(new):
            if "Invalid" not in new.State and new.BaseFeature is not None:
                new.BaseFeature.ViewObject.Visibility = False
                new.ViewObject.Visibility = True

        magicfillet.lazy = True                            # hesabi panel yapar: burada yapilsa sonucu hemen gizlenirdi
        try:
            new = _create(body.Document, translate("PimpMyFreeCAD", "Magic Fillet"), lambda: magicfillet.make(body, base, subs),
                          finish, keep_open=True)
        finally:
            magicfillet.lazy = False
        if new is None:
            return
        Gui.Selection.clearSelection()
        from . import magicfillet_gui
        _open_panel(magicfillet_gui, new)


class _BodySweep(_Tool):
    """Body Sweep: bir alet katisini yol boyunca supur, zarfla bir ya da birden fazla govdeyi kes (bodysweep_feature).
    Secim sirasi: alet katisi, yol (sketch / kenarlar), kesilecek govdeler; eksikler panelde secilir."""

    def resources(self):
        return {"Pixmap": "pda_bodysweep.svg", "MenuText": QT_TRANSLATE_NOOP("PimpMyFreeCAD_BodySweep", "Body Sweep"),
                "ToolTip": QT_TRANSLATE_NOOP("PimpMyFreeCAD_BodySweep", "Sweep a solid tool along a path and cut one or more Bodies with the swept volume. Select "
                             "the tool, the path (edges or a sketch) and the Bodies to cut, in this order")}

    def IsActive(self):
        return App.ActiveDocument is not None

    def Activated(self):
        from . import bodysweep_feature as bf
        missing = bf.missing_packages()
        if missing:
            App.Console.PrintWarning(translate("PimpMyFreeCAD", "Body Sweep needs the Python packages %s. Install them with the Addon "
                                       "Manager (Pimp My FreeCAD > dependencies) and restart FreeCAD.\n")
                                     % ", ".join(missing))
            return
        # Bos ya da eksik secim gecerli: eksik alet / yol / hedefler panelde secilir.
        tool, path, targets = bf.classify(Gui.Selection.getSelectionEx())
        doc = App.ActiveDocument
        new = _create(doc, translate("PimpMyFreeCAD", "Body Sweep"), lambda: bf.make(doc, tool, path, targets), keep_open=True)
        if new is None:
            return
        Gui.Selection.clearSelection()
        from . import bodysweep_gui
        _open_panel(bodysweep_gui, new)


class _SurfaceCurve(_Tool):
    """Curve on Surface: secili sketch'i (ya da kenarlarini) secili yuzlere / katiya yapisik egri yapar (surfacecurve)."""

    def resources(self):
        return {"Pixmap": "pda_surfacecurve.svg", "MenuText": QT_TRANSLATE_NOOP("PimpMyFreeCAD_SurfaceCurve", "Curve on Surface"),
                "ToolTip": QT_TRANSLATE_NOOP("PimpMyFreeCAD_SurfaceCurve", "Lay the lines and curves of a sketch onto a surface: wrapped around it at "
                             "true length, or projected onto any faces. Select the sketch, then the face or the solid")}

    def IsActive(self):
        return App.ActiveDocument is not None

    def Activated(self):
        from . import surfacecurve as sc
        curves, support = sc.classify(Gui.Selection.getSelectionEx())
        doc = App.ActiveDocument

        def finish(new):
            for o, _subs in curves:
                o.ViewObject.hide()                        # the curve takes the sketch's place on the screen
        new = _create(doc, translate("PimpMyFreeCAD", "Curve on Surface"), lambda: sc.make(doc, curves, support), finish, keep_open=True)
        if new is None:
            return
        Gui.Selection.clearSelection()
        from . import surfacecurve_gui
        _open_panel(surfacecurve_gui, new)


class _Dome(_Tool):
    """Dome: secili duz yuzden kenarlarda komsu yuzlere teget kubbe (dome). Gorev paneli hemen acilir."""

    def resources(self):
        return {"Pixmap": "pda_dome.svg", "MenuText": QT_TRANSLATE_NOOP("PimpMyFreeCAD_Dome", "Dome"),
                "ToolTip": QT_TRANSLATE_NOOP("PimpMyFreeCAD_Dome", "PartDesign: raise a flat face into a dome that meets its edges tangent to the neighbouring "
                             "faces, filleted edges and vertical walls alike")}

    def IsActive(self):
        return App.ActiveDocument is not None

    def Activated(self):
        from . import dome
        faces = [(so.Object, sub) for so in Gui.Selection.getSelectionEx()
                 for sub in so.SubElementNames if sub.split(".")[-1].startswith("Face")]
        if len(faces) != 1:
            App.Console.PrintWarning(translate("PimpMyFreeCAD", "Dome: select one flat face of a PartDesign Body.\n"))
            return
        obj, sub = faces[0]
        if obj.TypeId == "PartDesign::Body":
            obj, sub = obj.Tip, sub.split(".")[-1]
        body = obj.getParentGeoFeatureGroup() if obj is not None and hasattr(obj, "getParentGeoFeatureGroup") else None
        if body is None or body.TypeId != "PartDesign::Body":
            App.Console.PrintWarning(translate("PimpMyFreeCAD", "Dome: select one flat face of a PartDesign Body.\n"))
            return
        doc = obj.Document

        def finish(new):
            if new.BaseFeature is not None and "Invalid" not in new.State:
                new.BaseFeature.ViewObject.Visibility = False
                new.ViewObject.Visibility = True

        new = _create(doc, translate("PimpMyFreeCAD", "Dome"), lambda: dome.make(body, obj, sub), finish, keep_open=True)
        if new is None:
            return
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(new)
        from . import dome_gui
        _open_panel(dome_gui, new)


def _edge_profiles(so):
    """Secili kenarlardan profiller: her kapali halka bir profil, (nesne, ["EdgeN", ...]). Kapanmayan kenarlar
    (kare halkanin tek bir kenari gibi) profil olmaz."""
    from . import railpipe
    names = [s for s in so.SubElementNames if s.startswith("Edge")]
    if not names:
        return []
    edges = {n: so.Object.Shape.getElement(n) for n in names}
    return [(so.Object, [n for n, e in edges.items() if any(e.isSame(x) for x in w.Edges)])
            for w in railpipe.edge_loops(list(edges.values()))]


def _sketch_inner_loops(so):
    """Sketch'te tiklanan kenarlardan, sketch'in dis teli olmayan kapali halkalar: her biri ayri profil
    (sketch, ["EdgeN", ...]). Dis tele (kareye) ya da tek telli sketch'e tiklamak eskisi gibi butun sketch'tir."""
    from . import railpipe
    loops = _edge_profiles(so)
    if not loops:
        return []
    outer = railpipe._closed_wire(so.Object.Shape)
    if outer is None or len([w for w in so.Object.Shape.Wires if w.isClosed()]) < 2:
        return []
    res = []
    for o, names in loops:
        es = [so.Object.Shape.getElement(n) for n in names]
        if len(es) == len(outer.Edges) and all(any(e.isSame(x) for x in outer.Edges) for e in es):
            continue                                       # dis tel: butun sketch (delikleriyle)
        res.append((o, names))
    return res


def _workbench():
    try:
        return Gui.activeWorkbench().name()
    except Exception:
        return ""


def own_body(name="RailPipeOwnBody"):
    """Secenek: PartDesign'da her yeni Rail Pipe / Magic Loft kendi Body'sinde (Preferences/Mod/PimpMyPartDesign/...)."""
    from . import prefs
    return prefs.param().GetBool(name, False)


def set_own_body(on, name="RailPipeOwnBody"):
    from . import prefs
    prefs.param().SetBool(name, bool(on))


class _OwnBody(_ViewCommand):
    """Secenek dugmesi (isaretlenebilir): yeni Rail Pipe'lar PartDesign'da kendi Body'lerinde olussun. Ayni Body'deki
    borular her degisiklikte birlikte yeniden hesaplanmaz, boolean'a girmez (hizli)."""

    def resources(self):
        return {"Pixmap": "pda_railpipe.svg", "MenuText": QT_TRANSLATE_NOOP("PimpMyFreeCAD_RailPipeOwnBody", "Rail Pipe in its own Body"),
                "ToolTip": QT_TRANSLATE_NOOP("PimpMyFreeCAD_RailPipeOwnBody", "PartDesign: each new Rail Pipe gets its own Body (its profiles are bound with "
                             "SubShapeBinders), so pipes don't recompute and fuse together. Fuse the Bodies later "
                             "if you need one solid"),
                "Checkable": own_body()}

    def IsActive(self):
        return True

    def Activated(self, checked=None):
        set_own_body(bool(checked) if checked is not None else not own_body())


MATCAPS = (("", "off", QT_TRANSLATE_NOOP("PimpMyFreeCAD_Matcap_off", "Matcap off")),
           ("Clay", "clay", QT_TRANSLATE_NOOP("PimpMyFreeCAD_Matcap_clay", "Clay")),
           ("Plastic", "plastic", QT_TRANSLATE_NOOP("PimpMyFreeCAD_Matcap_plastic", "Plastic")),
           ("Black plastic", "black", QT_TRANSLATE_NOOP("PimpMyFreeCAD_Matcap_black", "Black plastic")),
           ("Ceramic", "ceramic", QT_TRANSLATE_NOOP("PimpMyFreeCAD_Matcap_ceramic", "Ceramic")),
           ("Metal", "metal", QT_TRANSLATE_NOOP("PimpMyFreeCAD_Matcap_metal", "Metal")),
           ("Zebra", "zebra", QT_TRANSLATE_NOOP("PimpMyFreeCAD_Matcap_zebra", "Zebra")),
           ("Draft", "draft", QT_TRANSLATE_NOOP("PimpMyFreeCAD_Matcap_draft", "Draft analysis")))


_current_matcap = ""     # yalniz bu oturum: matcap secimi saklanmaz, her acilista kapali baslar


def _matcap_setting():
    return _current_matcap


class _MatcapChoice(_ViewCommand):
    """Matcap acilir dugmesinin bir satiri: gorunum turu ya da kapali (matcap)."""

    def __init__(self, name, icon, text):
        self.name, self.icon, self.text = name, icon, text

    def resources(self):
        return {"Pixmap": "pda_matcap_%s.svg" % self.icon, "MenuText": self.text,               # FreeCAD translates it (context: command name)
                "ToolTip": translate("PimpMyFreeCAD", "Show shapes in this look; display only, the document does not change")}

    def IsActive(self):
        return True

    def Activated(self):
        global _current_matcap
        from . import matcap
        matcap.set_matcap(self.name)
        _current_matcap = matcap.current()
        if self.name == matcap.DRAFT:
            matcap.show_panel()


class _MatcapMenu(_ViewCommand):
    """Arac cubugunda acilir dugme: son secilen gorunumu gosterir."""

    def GetCommands(self):
        return tuple(PREFIX + "Matcap_" + m[1] for m in MATCAPS)

    def GetDefaultCommand(self):
        return next((i for i, m in enumerate(MATCAPS) if m[0] == _matcap_setting()), 0)

    def resources(self):
        return {"MenuText": QT_TRANSLATE_NOOP("PimpMyFreeCAD_Matcap", "Matcap"), "DropDownMenu": True, "Exclusive": False,
                "ToolTip": QT_TRANSLATE_NOOP("PimpMyFreeCAD_Matcap", "Matcap, zebra or draft view of Part and PartDesign shapes: choose one or turn it off")}

    def IsActive(self):
        return True


class _MatcapLights(_ViewCommand):
    """Secenek dugmesi (isaretlenebilir): matcap FreeCAD'in isik ayarlarini (headlight, backlight, fill light) kullansin."""

    def resources(self):
        from . import prefs
        return {"Pixmap": "pda_matcap_lights.svg", "MenuText": QT_TRANSLATE_NOOP("PimpMyFreeCAD_MatcapLights", "Matcap with FreeCAD lights"),
                "ToolTip": QT_TRANSLATE_NOOP("PimpMyFreeCAD_MatcapLights", "Light the matcap with FreeCAD's headlight, backlight and fill light (Preferences > Display > "
                             "3D View). Off: the matcap's own studio light. Zebra, Metal and Draft are not affected"),
                "Checkable": prefs.param().GetBool("MatcapFreeCADLights", False)}

    def IsActive(self):
        return True

    def Activated(self, checked=None):
        from . import prefs
        from . import matcap
        on = bool(checked) if checked is not None else not prefs.param().GetBool("MatcapFreeCADLights", False)
        matcap.set_fc_lights(on)


class _StepCheck(_ViewCommand):
    """STEP kontrolu: secili kati disa aktarmaya uygun mu (stepcheck). Sekle dokunmaz."""

    def resources(self):
        return {"Pixmap": "pda_stepcheck.svg", "MenuText": QT_TRANSLATE_NOOP("PimpMyFreeCAD_StepCheck", "STEP check"),
                "ToolTip": QT_TRANSLATE_NOOP("PimpMyFreeCAD_StepCheck", "Check the selected shapes for STEP export: valid, closed, tolerances, and what comes back "
                             "after a test export. The shapes do not change")}

    def IsActive(self):
        return App.ActiveDocument is not None

    def Activated(self):
        objs = [o for o in Gui.Selection.getSelection() if getattr(o, "Shape", None) is not None]
        if not objs:
            App.Console.PrintWarning(translate("PimpMyFreeCAD", "STEP check: select a shape first.\n"))
            return
        from . import stepcheck
        stepcheck.show(objs)


class _Relink:
    """Menu komutu: bu eklentinin nesnelerine benzeyen ama ona bagli olmayan nesneleri (eski surumle ya da SubD Modeler'in
    Rail Pipe'iyla yapilmis) listeler ve kullanici onaylarsa, tek bir geri alma adiminda bu eklentiye baglar.
    Belge acilirken kendiliginden hicbir sey yapilmaz."""

    def GetResources(self):
        return {"MenuText": QT_TRANSLATE_NOOP("PimpMyFreeCAD_Relink", "Relink objects to Pimp My FreeCAD..."), "CmdType": TOOL_TYPE,
                "ToolTip": QT_TRANSLATE_NOOP("PimpMyFreeCAD_Relink", "Find objects that look like Pimp My FreeCAD objects but are not linked to it (made with an "
                             "older version, or with SubD Modeler's Rail Pipe) and link them after you confirm")}

    def IsActive(self):
        return App.ActiveDocument is not None

    def Activated(self):
        from . import relink
        relink.run(App.ActiveDocument)


class _CoreToolbars:
    """Secenek: araclar PartDesign ve Part arac cubuklarinda da gorunsun. Varsayilan kapali (eklenti cekirdek arayuze
    kendiliginden dokunmaz); workbench ilk acildiginda kullaniciya sorulur. Workbench degisince gecerli."""

    def GetResources(self):
        return {"MenuText": QT_TRANSLATE_NOOP("PimpMyFreeCAD_CoreToolbars", "Show the tools in the PartDesign and Part toolbars"), "CmdType": VIEW_TYPE,
                "ToolTip": QT_TRANSLATE_NOOP("PimpMyFreeCAD_CoreToolbars", "Add the Pimp My FreeCAD tools to the toolbars of the PartDesign and Part workbenches. "
                             "Takes effect after switching workbenches"),
                "Checkable": core_toolbars()}

    def IsActive(self):
        return True

    def Activated(self, checked=None):
        set_core_toolbars(bool(checked) if checked is not None else not core_toolbars())


CORE_TOOLBARS = "CoreToolbars"         # tercih: araclar PartDesign / Part arac cubuklarina da eklensin (vars. kapali)
CORE_TOOLBARS_ASKED = "CoreToolbarsAsked"  # ilk acilista soruldu mu


def core_toolbars():
    from . import prefs
    return prefs.param().GetBool(CORE_TOOLBARS, False)


def set_core_toolbars(on):
    from . import prefs
    prefs.param().SetBool(CORE_TOOLBARS, bool(on))
    prefs.param().SetBool(CORE_TOOLBARS_ASKED, True)


def ask_core_toolbars():
    """Workbench ilk acildiginda bir kez: araclar PartDesign / Part arac cubuklarinda da gorunsun mu? Cevap saklanir,
    sonradan menudeki secenekle degisir."""
    from . import prefs
    if prefs.param().GetBool(CORE_TOOLBARS_ASKED, False):
        return
    from PySide import QtWidgets
    box = QtWidgets.QMessageBox(Gui.getMainWindow())
    box.setIcon(QtWidgets.QMessageBox.Question)
    box.setWindowTitle("Pimp My FreeCAD")
    box.setText(translate("PimpMyFreeCAD", "Show the Pimp My FreeCAD tools in the PartDesign and Part toolbars too?"))
    box.setInformativeText(translate("PimpMyFreeCAD", "Then you can use them without switching to this workbench. You can change this later in "
                             "the Pimp My FreeCAD menu: \"Show the tools in the PartDesign and Part toolbars\"."))
    yes = box.addButton(translate("PimpMyFreeCAD", "Yes, show them there too"), QtWidgets.QMessageBox.YesRole)
    box.addButton(translate("PimpMyFreeCAD", "No, only in this workbench"), QtWidgets.QMessageBox.NoRole)
    box.exec_() if hasattr(box, "exec_") else box.exec()
    on = box.clickedButton() is yes
    set_core_toolbars(on)
    if on:
        App.Console.PrintMessage(translate("PimpMyFreeCAD", "Pimp My FreeCAD: the tools appear in the PartDesign and Part toolbars the next time "
                                   "you switch to those workbenches.\n"))

COMMANDS = [PREFIX + n for n in ("MagicPad", "MagicFillet", "RailPipe", "RailGroove", "MagicLoft", "MagicLoftCut", "Dome", "BodySweep", "SurfaceCurve")]
OPTIONS = [PREFIX + n for n in ("RailPipeOwnBody", "Matcap", "MatcapLights", "StepCheck")]
MENU_ONLY = [PREFIX + "Relink", PREFIX + "CoreToolbars"]
PART_TOOLS = [PREFIX + n for n in ("MagicPad", "RailPipe", "MagicLoft", "BodySweep", "SurfaceCurve", "Matcap", "MatcapLights",
                                   "StepCheck")]   # Part workbench'te: Body disinda kendi basina kati yapanlar

_registered = False


def register():
    """Komutlari FreeCAD'e bir kez kaydeder (workbench Initialize'da ya da arac cubugu eklenirken)."""
    global _registered
    if _registered:
        return
    _registered = True
    Gui.addCommand(PREFIX + "RailPipe", _RailPipe(False))
    Gui.addCommand(PREFIX + "RailGroove", _RailPipe(True))
    Gui.addCommand(PREFIX + "MagicLoft", _MagicLoft(False))
    Gui.addCommand(PREFIX + "MagicLoftCut", _MagicLoft(True))
    Gui.addCommand(PREFIX + "Dome", _Dome())
    Gui.addCommand(PREFIX + "BodySweep", _BodySweep())
    Gui.addCommand(PREFIX + "SurfaceCurve", _SurfaceCurve())
    Gui.addCommand(PREFIX + "MagicPad", _MagicPad())
    Gui.addCommand(PREFIX + "MagicFillet", _MagicFillet())
    Gui.addCommand(PREFIX + "RailPipeOwnBody", _OwnBody())
    for m in MATCAPS:
        Gui.addCommand(PREFIX + "Matcap_" + m[1], _MatcapChoice(*m))
    Gui.addCommand(PREFIX + "Matcap", _MatcapMenu())
    Gui.addCommand(PREFIX + "MatcapLights", _MatcapLights())
    Gui.addCommand(PREFIX + "StepCheck", _StepCheck())
    Gui.addCommand(PREFIX + "Relink", _Relink())
    Gui.addCommand(PREFIX + "CoreToolbars", _CoreToolbars())
