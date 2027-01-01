# -*- coding: utf-8 -*-
# Pimp My FreeCAD - Magic Fillet: ekranda duzenleme ve gorev paneli. Copyright (c) 2026 Sedat Kuran - MIT License
#
# Kenar sari cizgi, yaricap noktalari tutamak. Secili noktada Magic Pad'in oku yaricapi degistirir; noktanin kendisi
# kenar boyunca suruklenir. Onizleme hafif bir serittir (OCCT yok); gercek fillet OK'e basinca hesaplanir.
import time

import numpy as np

import FreeCAD as App
import FreeCADGui as Gui
from pivy import coin
from PySide import QtCore, QtGui, QtWidgets

from . import common as sm
from . import magicfillet as mf
from . import magicfillet_worker
from .i18n import translate
from .magicpad_gui import Gizmo, has_expression, sm_graphics_view
from .railpipe_gui import _points, _set

V = App.Vector
RGB = (0.15, 0.85, 0.5)
BAD = (0.9, 0.25, 0.2)
fresh = None                              # yeni nesne: Cancel onu tamamen geri alir (commands._open_panel)
_editor = None


def start(obj):
    global _editor
    stop()
    _editor = Editor(obj)


def stop():
    global _editor
    if _editor is not None:
        e, _editor = _editor, None
        e.close()


def length_text(v):
    try:
        return App.Units.Quantity(float(v), App.Units.Length).UserString
    except Exception:
        return "%.2f mm" % v


class Arrow(Gizmo):
    """Yaricap oku. Kenarin iki yuzunde birer tane var; ust uste gelirlerse fareyi yalniz biri tutar."""

    def _btn(self, cb):
        if cb.isHandled() and cb.getEvent().getState() == coin.SoButtonEvent.DOWN:
            return
        super(Arrow, self)._btn(cb)


class LoopButton(QtWidgets.QPushButton):
    """Tiklanan kenarin yaninda duran kucuk yari saydam dugme: her tik siradaki secime gecer (bakana donuk yuzun
    halkasi, oteki yuzun halkasi, tek kenar). Uzerine gelince secilecek kenarlar gorunur; dokunulmazsa kaybolur."""
    WAIT = 5.0                                             # saniye

    def __init__(self, ed):
        self.gv = sm_graphics_view(ed.view)                # elde tutulur: FreeCAD 1.0 / 1.1'de birakilinca viewport da silinir
        self.vp = self.gv.viewport()
        super(LoopButton, self).__init__(self.vp)
        self.ed = ed
        self.steps, self.at, self.edge, self.mine = [], 0, None, []
        self.setFocusPolicy(QtCore.Qt.NoFocus)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setToolTip(translate("PimpMyFreeCAD", "Selects the whole loop of edges. Click again for the loop of the other face, "
                                  "then for the single edge"))
        self.setStyleSheet("QPushButton { background: rgba(24, 24, 28, 150); color: rgba(255, 170, 80, 220); border: 1px solid "
                           "rgba(255, 140, 40, 130); border-radius: 9px; padding: 2px 9px; font-weight: bold; } "
                           "QPushButton:hover { background: rgba(24, 24, 28, 235); color: #ffc85a; border-color: #ff8c28; }")
        self.clicked.connect(self._next)
        self.hide()

    def offer(self, i, point):
        """Kenar i (0..) icin dugmeyi dunya noktasinin yaninda goster."""
        ed = self.ed
        toward = ed.gp.inverse().Rotation.multVec(V(ed.view.getViewDirection()) * -1)
        L = mf.loops(ed.shape, i, toward)
        if not L:
            self.away()
            return
        one = "Edge%d" % (i + 1)
        self.steps = [(translate("PimpMyFreeCAD", "Loop"), L[0])] \
            + [(translate("PimpMyFreeCAD", "Other loop"), x) for x in L[1:]] + [(translate("PimpMyFreeCAD", "Single edge"), [one])]
        self.edge, self.at, self.mine, self.point = one, 0, [], point
        self.last = time.monotonic()
        self._label()
        self.show()
        self.raise_()

    def _label(self):
        self.setText(self.steps[self.at][0])
        self.adjustSize()
        self.follow()

    def follow(self):
        """Kamera donunce kenarin yaninda kalir; sure dolunca gider."""
        if self.ed.closed_():
            return
        if self.underMouse():
            self.last = time.monotonic()
        elif time.monotonic() - self.last > self.WAIT:
            self.away()
            return
        x, y = sm.screen_point(self.ed.view, self.point)
        r = self.vp.devicePixelRatioF()
        h = self.ed.view.getSize()[1]
        px = min(max(int(x / r) + 18, 2), self.vp.width() - self.width() - 2)
        py = min(max(int((h - y) / r) - self.height() - 12, 2), self.vp.height() - self.height() - 2)
        if self.pos() != QtCore.QPoint(px, py):
            self.move(px, py)

    def away(self):
        self.hide()
        self.steps = []
        self.ed.show_loop([])

    def enterEvent(self, ev):
        if self.steps:
            self.ed.show_loop(self.steps[self.at][1])
        super(LoopButton, self).enterEvent(ev)

    def leaveEvent(self, ev):
        self.ed.show_loop([])
        super(LoopButton, self).leaveEvent(ev)

    def _next(self):
        if not self.steps:
            return
        names = self.steps[self.at][1]
        have = mf.edge_names(self.ed.obj)
        drop = [n for n in self.mine if n not in names and n != self.edge]   # onceki tikin ekledikleri
        add = [n for n in names if n not in have]
        self.mine = [n for n in self.mine if n not in drop] + add
        self.at = (self.at + 1) % len(self.steps)
        self.last = time.monotonic()
        self._label()
        self.ed.take(add, drop, self.edge)
        self.ed.show_loop(self.steps[self.at][1] if self.underMouse() else [])


class EdgeList(QtWidgets.QListWidget):
    """Secili kenarlar, her biri kendi satirinda; Delete tusu secili satirlari cikarir."""

    def __init__(self, remove):
        super(EdgeList, self).__init__()
        self.remove = remove
        self.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.setMinimumHeight(110)

    def names(self):
        return [i.data(QtCore.Qt.UserRole) for i in self.selectedItems()]

    def keyPressEvent(self, ev):
        if ev.key() in (QtCore.Qt.Key_Delete, QtCore.Qt.Key_Backspace):
            self.remove()
            return
        super(EdgeList, self).keyPressEvent(ev)


class _Watcher(object):
    """Panel acikken FreeCAD'in secimini dinler: secilen kenarin yaninda Loop dugmesi cikar. Panelle birlikte kalkar."""

    def __init__(self, ed):
        self.ed = ed

    def addSelection(self, doc, obj, sub, pnt):
        if self.ed.picking:                                # panelde Pick plane basili: yuz ya da duzlem bekleniyor
            QtCore.QTimer.singleShot(0, self.ed.picked_plane)
        elif "Edge" in sub:
            QtCore.QTimer.singleShot(0, lambda: self.ed.picked(sub.split(".")[-1], pnt))


class Editor(object):
    def __init__(self, obj):
        self.obj, self.doc = obj, obj.Document
        self.view = Gui.ActiveDocument.ActiveView
        self.gp = obj.getGlobalPlacement() if hasattr(obj, "getGlobalPlacement") else App.Placement()
        self.fresh = obj.Name if fresh is obj else None
        sm.edit_transaction(self.fresh, translate("PimpMyFreeCAD", "Edit Magic Fillet"), self.doc)
        mf.add_cut_properties(obj)
        self.picking = False                               # kesme duzlemi secimi bekleniyor
        self.shape = mf.base_shape(obj)
        self.cur = 0                                       # etkin zincir
        self.sel = None                                    # secili noktanin zincirdeki yeri (s) ya da None
        self.click = None                                  # kenarda tiklanan yer (s): Add point buraya koyar
        self.drag = None
        self.last = None
        self.jobs, self.frames, self.key, self.largest = [], [], None, None
        self.names = self.chains = None                    # kurulu zincirler: kenarlar ayni kaldikca yeniden kullanilir
        self.strips, self.lines = [], []
        self._nodes()
        # Gizmo'dan once: nokta, kucuk yaricapta onu orten okun altindan da tutulabilsin
        self.cb_btn = self.view.addEventCallbackPivy(coin.SoMouseButtonEvent.getClassTypeId(), self.on_btn)
        self.cb_mov = self.view.addEventCallbackPivy(coin.SoLocation2Event.getClassTypeId(), self.on_move)
        self.arrows = [Arrow(self.view, self.parent, lambda y, j=j: self.on_gizmo(y, j), self.end_gizmo, self.set_value,
                             self.arrow_double) for j in (0, 1)]
        self.pull = None                                   # surukleme basladiginda (degme yeri, yaricap)
        self._preview_on()
        self.timer = QtCore.QTimer()
        self.timer.timeout.connect(self._tick)
        self.timer.start(50)
        self.loop = LoopButton(self)
        self.watcher = _Watcher(self)
        Gui.Selection.addObserver(self.watcher)
        magicfillet_worker.client.warm()
        self.waiting = False                               # gercek yuzler baska surecte hesaplaniyor
        self.exact = QtCore.QTimer()
        self.exact.setSingleShot(True)
        self.exact.setInterval(150)
        self.exact.timeout.connect(self._exact)
        self.panel = Panel(self)
        self.refresh()
        Gui.Control.closeDialog()
        Gui.Control.showDialog(self.panel)
        self.keys = sm.UndoKeys(lambda: sm.click_task_cancel(self._cancel))

    def _cancel(self):
        if self.panel.reject():
            Gui.Control.closeDialog()

    # --- cizim ---
    def _nodes(self):
        self.parent = sm._scene_parent(self.view)
        self.root = coin.SoSeparator()
        self.root.ref()
        for f in ("renderCaching", "boundingBoxCaching", "renderCulling", "pickCulling"):
            setattr(self.root, f, coin.SoSeparator.OFF)
        ps = coin.SoPickStyle()
        ps.style = coin.SoPickStyle.UNPICKABLE             # arkadaki kenarlar secilebilsin
        self.root.addChild(ps)
        mat = self.mat = coin.SoMaterial()
        mat.diffuseColor = RGB
        mat.transparency = 0.25
        mat.specularColor = (0.75, 0.85, 0.8)
        mat.shininess = 0.55
        hints = coin.SoShapeHints()
        hints.vertexOrdering = coin.SoShapeHints.UNKNOWN_ORDERING
        hints.creaseAngle = 0.7                            # yumusak golge: seridin dilimleri gorunmesin
        self.t_coord, self.t_mesh = coin.SoCoordinate3(), coin.SoIndexedFaceSet()
        strip = coin.SoAnnotation()                        # dis kosede serit katinin icinde kalir: derinlik testi yok
        for n in (hints, mat, self.t_coord, self.t_mesh):
            strip.addChild(n)
        self.root.addChild(strip)
        ann = coin.SoAnnotation()
        self.c_coord, self.c_line = coin.SoCoordinate3(), coin.SoLineSet()
        self.a_coord, self.a_line = coin.SoCoordinate3(), coin.SoLineSet()
        self.e_coord, self.e_pts = coin.SoCoordinate3(), coin.SoPointSet()
        self.m_coord, self.m_pts = coin.SoCoordinate3(), coin.SoPointSet()
        self.s_coord, self.s_pts = coin.SoCoordinate3(), coin.SoPointSet()
        self.k_coord, self.k_pts = coin.SoCoordinate3(), coin.SoPointSet()
        self.l_coord, self.l_line = coin.SoCoordinate3(), coin.SoLineSet()
        self.o_coord, self.o_line = coin.SoCoordinate3(), coin.SoLineSet()   # seridin siniri
        self.p_coord, self.p_line = coin.SoCoordinate3(), coin.SoLineSet()   # kesme duzlemleri
        for n in (_points((0.80, 1.0, 0.88), 2, self.o_coord, self.o_line),
                  _points((0.6, 0.5, 0.15), 1.5, self.c_coord, self.c_line),
                  _points((0.98, 0.80, 0.15), 3, self.a_coord, self.a_line),
                  _points((0.4, 0.8, 1.0), 4, self.l_coord, self.l_line),
                  _points((1.0, 0.45, 0.75), 2, self.p_coord, self.p_line),
                  _points((0.95, 0.95, 0.95), 9, self.e_coord, self.e_pts),
                  _points((0.98, 0.80, 0.15), 10, self.m_coord, self.m_pts),
                  _points((0.4, 0.8, 1.0), 8, self.k_coord, self.k_pts),
                  _points((1.0, 0.30, 0.0), 14, self.s_coord, self.s_pts)):
            ann.addChild(n)
        self.l_line.numVertices.setNum(0)
        self.o_line.numVertices.setNum(0)
        self.p_line.numVertices.setNum(0)
        self.root.addChild(ann)
        self.parent.addChild(self.root)

    def world(self, p):
        return self.gp.multVec(V(p))

    def _read(self):
        """Nesneden zincirler; geometri yalniz kenarlar degisince yeniden olculur."""
        if not mf.edge_names(self.obj):
            self.jobs, self.frames, self.key, self.largest = [], [], None, None
            return None
        names = (tuple(mf.edge_names(self.obj)), tuple(tuple(v) for v in self.obj.EdgeDirections), mf.only_selected(self.obj))
        jobs = mf.read(self.obj, self.shape, self.chains if names == self.names else None)
        if isinstance(jobs, str):
            self.jobs, self.frames, self.key, self.largest = [], [], None, None
            return translate("PimpMyFreeCAD", jobs)
        self.jobs, self.names, self.chains = jobs, names, [j[0] for j in jobs]
        key = (mf.only_selected(self.obj), tuple(tuple(x[0] for x in j[0].items) for j in jobs))
        if key != self.key:
            self.key = key
            self.frames = [mf.frames(self.shape, j[0], 72) for j in jobs]
            mf.pair(self.frames)
            mf.corners(self.frames, [j[0] for j in jobs])
            self.strips = [mf.Strip(fr) for fr in self.frames]
            self.lines = [[tuple(self.world(f.p)) for f in fr] for fr in self.frames]
            try:
                self.largest = mf.largest(self.shape, [j[0] for j in jobs])
            except Exception:                              # olculemeyen yuz: satir cizgi gosterir
                self.largest = None
        self.cur = min(self.cur, len(jobs) - 1)
        return None

    def handles(self):
        """Etkin zincirin noktalari: [(s, r, RadiusPoints sirasi ya da None)]; uclar her zaman vardir."""
        if not self.jobs:
            return []
        ch, law, mine = self.jobs[self.cur]
        H = [(s, self.obj.RadiusPoints[k].z, k) for k, s in mine]
        for s in (0.0,) if ch.closed else (0.0, ch.L):
            if not any(abs(h[0] - s) < 1e-4 * ch.L or ch.closed and abs(h[0] - ch.L) < 1e-4 * ch.L for h in H):
                H.append((s, law(s), None))
        return sorted(H)

    def selected(self):
        if self.sel is None or not self.jobs:
            return None
        H = self.handles()
        h = min(H, key=lambda x: abs(x[0] - self.sel)) if H else None
        return h if h and abs(h[0] - self.sel) < 1e-3 * self.jobs[self.cur][0].L else None

    def _mesh(self, P, F, rgb=RGB, lines=()):
        """P noktalar, F yuz sirasi (-1 ile biter), lines: sinir cizgileri. Hepsi dunya koordinatinda listeler."""
        self.mat.diffuseColor = rgb
        self.mat.emissiveColor = tuple(0.12 * x for x in rgb)
        self.t_mesh.coordIndex.setNum(0)
        self.t_coord.point.setValues(0, max(len(P), 1), P or [(0.0, 0.0, 0.0)])
        self.t_coord.point.setNum(max(len(P), 1))
        self.t_mesh.coordIndex.setValues(0, len(F), F)
        self.t_mesh.coordIndex.setNum(len(F))
        L = [q for x in lines for q in x]
        self.o_line.numVertices.setNum(0)
        self.o_coord.point.setValues(0, max(len(L), 1), L or [(0.0, 0.0, 0.0)])
        self.o_coord.point.setNum(max(len(L), 1))
        self.o_line.numVertices.setValues(0, len(lines), [len(x) for x in lines])
        self.o_line.numVertices.setNum(len(lines))

    def _strips(self, rgb=RGB):
        """Hafif onizleme: her kenarin seridi, komsulariyla ve karsi kenarla kesistigi yerde kesilmis (OCCT yok)."""
        M = np.array(self.gp.toMatrix().A).reshape(4, 4)
        P, F, lines, n = [], [], [], 0
        laws = [j[1] for j in self.jobs]
        for (ch, law, _m), fr, strip in zip(self.jobs, self.frames, self.strips):
            rows = mf.stepped(self.shape, ch, law, fr)     # yuz bitti: kurala uyan kesit, iki uctaki yay
            if rows is None:
                rows = strip.rows(law, laws)
            if rows[0] is not None and rows[-1] is not None and not ch.closed:
                turn = (V(*rows[0][8]) - fr[0].p).dot(fr[0].t) > ch.L / 2   # stepped satirlari ters olabilir
                a, b = (mf.to_wall(self.shape, ch, fr, [V(*q) for q in r], last)
                        for r, last in ((rows[0], turn), (rows[-1], not turn)))
                # secili parcanin durdugu uc duvara uzatilmaz
                rows = ([a] if a and not ch.stops[int(turn)] else []) + list(rows) + ([b] if b and not ch.stops[int(not turn)] else [])
            runs = [[]]                                    # kesilmemis parcalar
            for row in rows:
                if row is None:
                    runs.append([])
                else:
                    runs[-1].append([tuple(q) for q in row])
            if ch.cut:                                     # kesme duzlemleri: serit onlarda biter
                runs = [x for run in runs if len(run) > 1 for x in mf.cut_rows(run, ch.cut, ch.closed and len(runs) == 1)]
            for run in runs:
                if len(run) < 2:
                    continue
                Q = np.array(run) @ M[:3, :3].T + M[:3, 3]
                k, m = Q.shape[:2]
                a = n + (np.arange(k - 1)[:, None] * m + np.arange(m - 1)[None]).ravel()
                F.append(np.stack([a, a + 1, a + m + 1, a + m, np.full(len(a), -1)], 1).ravel())
                P.append(Q.reshape(-1, 3))
                n += k * m
                lines += [Q[:, 0].tolist(), Q[:, -1].tolist()] + ([] if ch.closed and not ch.cut else [Q[0].tolist(), Q[-1].tolist()])
        self._mesh(np.concatenate(P).tolist() if P else [], np.concatenate(F).tolist() if F else [], rgb, lines)

    def _exact(self):
        """El durunca: gercek fillet yuzleri (kose yamalariyla). Hesap ayri surecte: panel beklemez, _tick yeniden sorar."""
        self.waiting = False
        if getattr(self, "closed", False) or not self.jobs or self.dragging() or self.drag is not None:
            return
        if self.doc.Recomputing:                           # hesap icinde ikinci hesap FreeCAD'i kilitliyordu (olculdu)
            self.exact.start()
            return
        try:
            faces = mf.blend_faces(self.shape, [j[:2] for j in self.jobs], wait=False)
        except Exception:
            faces = []
        if faces is None:
            self.waiting = True
            try:
                faces = mf.early_faces(self.shape, [j[:2] for j in self.jobs])
            except Exception:
                faces = None
            if faces:                                      # siki denetim surerken fillet ekranda
                self._show(faces)
            return
        R = sorted({r for j in self.jobs for r in j[1].R})
        size = length_text(R[0]) if R[-1] - R[0] < 1e-6 else "%s \u2013 %s" % (length_text(R[0]), length_text(R[-1]))
        if not faces:
            self._strips(BAD)
            why = translate("PimpMyFreeCAD", "This radius does not work here")
            if R[-1] - R[0] > 1e-6 and self.largest is not None and R[-1] > self.largest:
                why = translate("PimpMyFreeCAD", "With a changing radius no point may be larger than the largest smooth radius (%s) "
                                "for now") % length_text(self.largest)
            self.panel.status("%s: %s" % (size, why))
            return
        self.panel.good(translate("PimpMyFreeCAD", "%s: works") % size)
        if faces is True:                                  # kusurlu ama gecerli: hesaplanan serit ekranda kalir
            return
        self._show(faces)

    def _show(self, faces):
        """Gercek fillet yuzleri ve kenarlari ekranda."""
        P, F = [], []
        for f in faces:
            V_, T = f.tessellate(0.05)
            o = len(P)
            P += [tuple(self.world(q)) for q in V_]
            for tri in T:
                F += [o + tri[0], o + tri[1], o + tri[2], -1]
        lines, seen = [], []
        for e in [e for f in faces for e in f.Edges if not e.Degenerated and not e.isSeam(f)]:
            if not any(e.isSame(x) for x in seen):
                seen.append(e)
                Q = e.discretize(2) if "Line" in e.Curve.TypeId else e.discretize(QuasiDeflection=0.02)
                lines.append([tuple(self.world(q)) for q in Q])
        self._mesh(P, F, RGB, lines)

    def refresh(self):
        self.waiting = False
        err = self._read()
        L = []
        self._planes()
        self._strips()
        self.exact.start()                                 # el durunca gercek yuzler
        num = []
        for i, fr in enumerate(self.frames):
            if i != self.cur:
                L += self.lines[i]
                num.append(len(fr))
        self.c_coord.point.setValues(0, max(len(L), 1), L or [(0.0, 0.0, 0.0)])
        self.c_line.numVertices.setValues(0, len(num), num)
        self.c_line.numVertices.setNum(len(num))
        _set(self.a_coord, self.a_line, self.lines[self.cur] if self.jobs else [], False)
        H = self.handles()
        at = (lambda s: self.world(self.jobs[self.cur][0].at(s)[0]))
        h = self.selected()
        _set(self.e_coord, self.e_pts, [at(x[0]) for x in H if x[2] is None])
        _set(self.m_coord, self.m_pts, [at(x[0]) for x in H if x[2] is not None])
        _set(self.s_coord, self.s_pts, [at(h[0])] if h else [])
        _set(self.k_coord, self.k_pts, [at(self.click)] if self.click is not None and self.jobs and not h else [])
        self._arrow(h)
        self.panel.sync(err)

    def dragging(self):
        return any(g.drag is not None for g in self.arrows)

    def _arrow(self, h):
        """Oklar: secili noktanin yaricapi; secim yokken ve yaricap sabitken zincirin ortasinda ana yaricap. Her yuzde
        bir ok, topun o yuze degdigi yerde; deger yazisi ilkinin yaninda."""
        s = None
        if self.jobs:
            ch, law, _m = self.jobs[self.cur]
            if h is not None:
                s, r = h[0], h[1]
            elif law.constant and not has_expression(self.obj, "Radius"):
                s, r = ch.L / 2, self.obj.Radius.Value
        if s is None:
            for g in self.arrows:
                g.show(False)
            return
        fr = min(self.frames[self.cur], key=lambda f: abs(f.s - s))
        self.at = (fr, r)
        p = self.world(ch.at(s)[0])
        for j, g in enumerate(self.arrows):
            g.value_for_edit = r
            g.place(p, self.gp.Rotation.multVec((fr.d1, fr.d2)[j]), mf.contact(fr, r, j)[0], RGB, "" if j else length_text(r))
            g.show(True)

    def _preview_on(self):
        vo, base = self.obj.ViewObject, self.obj.BaseFeature
        self.saved = (vo.Visibility, base.ViewObject.Visibility if base is not None else None)
        if base is not None:
            base.ViewObject.Visibility = True
        vo.Visibility = False

    def _preview_off(self):
        base = self.obj.BaseFeature
        if base is not None and self.saved[1] is not None:
            base.ViewObject.Visibility = self.saved[1]
        self.obj.ViewObject.Visibility = self.saved[0]

    # --- yaricap ---
    def set_radius(self, h, r):
        """h noktasinin yaricapi; uctaki sanal nokta gercek noktaya donusur."""
        r = max(float(r), 0.01)
        pts = list(self.obj.RadiusPoints)
        if h[2] is None:
            k, t = mf.place(self.obj, self.jobs[self.cur][0], h[0])
            pts.append(V(k, t, r))
        else:
            p = pts[h[2]]
            pts[h[2]] = V(p.x, p.y, r)
        self.obj.RadiusPoints = pts

    def set_value(self, r):
        h = self.selected()
        if h is not None:
            self.set_radius(h, r)
        elif not has_expression(self.obj, "Radius"):
            self.obj.Radius = max(float(r), 0.01)
        self.refresh()

    def apply_largest(self):
        """Paneldeki dugme: iki yuze teget kalan en buyuk yaricap, secili noktaya ya da ana yaricapa."""
        if self.largest is not None:
            self.set_value(self.largest)

    def _snap(self, r):
        """Yaricap en buyuk teget degere ya da karsi kenarla tam yarim daireye yakinsa oraya yapisir."""
        if not self.jobs:
            return r
        h = self.selected()
        if self.largest is not None and abs(r - self.largest) < 0.02 * self.largest:
            return self.largest
        s = h[0] if h else self.jobs[self.cur][0].L / 2
        fr = min(self.frames[self.cur], key=lambda f: abs(f.s - s))
        for o, j, w in fr.mates:
            law = self.jobs[j][1]
            half = w / (fr.k + o.k) if h is None and law.constant else (w - o.k * law(o.s)) / fr.k
            if half > 0 and abs(r - half) < 0.03 * half:
                return half
        return r

    def on_gizmo(self, y, j=0):
        """j. ok y yerine cekildi. Sabit kenarda duran ucta yer degismez: orada fare yolu dogrudan yaricapa eklenir."""
        fr, r0 = self.at
        if self.pull is None:
            self.pull = (self.arrows[j].drag[1] if self.arrows[j].drag is not None else y, r0) + mf.contact(fr, r0, j)[1:]
        t0, r0, held = self.pull
        r = None if held else mf.radius_at(fr, j, max(y, 1e-6))
        if r is None:
            x = t0 if held else (fr.x1, fr.x2)[j]          # yuzun sonu gecildi: kalan yol eklenir
            r = (r0 if held else mf.radius_at(fr, j, x * (1 - 1e-6))) + (y - x) / fr.k
        r = max(r, 0.01)
        q = self._snap(r)
        self.set_value(q if q != r else round(r, 2))

    def arrow_double(self):
        """Ana yaricapin okuna cift tiklama (ok kenarin ortasini orter): oraya nokta konur."""
        if self.jobs and self.selected() is None:
            self.add_point(self.jobs[self.cur][0].L / 2)

    def end_gizmo(self):
        self.pull = None
        self.refresh()

    # --- noktalar ---
    def add_point(self, s=None):
        """Yeni nokta: verilen yere, yoksa tiklanan yere, yoksa en genis araligin ortasina."""
        if not self.jobs:
            return
        ch, law, _m = self.jobs[self.cur]
        S = [h[0] for h in self.handles()] + ([ch.L] if ch.closed else [])
        if s is None:
            s = self.click
        if s is None or min(abs(s - x) for x in S) < 0.01 * ch.L:
            a, b = max(zip(S, S[1:]), key=lambda x: x[1] - x[0])
            s = (a + b) / 2
        r = round(law(s), 2)
        k, t = mf.place(self.obj, ch, s)
        self.obj.RadiusPoints = list(self.obj.RadiusPoints) + [V(k, t, r)]
        self.sel, self.click = s, None
        self.refresh()

    def delete_point(self):
        h = self.selected()
        if h is None or h[2] is None:
            return
        pts = list(self.obj.RadiusPoints)
        del pts[h[2]]
        self.obj.RadiusPoints = pts
        self.sel = None
        self.refresh()

    def move_point(self, h, s):
        """Nokta kenar boyunca s'ye; komsusunu gecemez."""
        if h[2] is None or not self.jobs:
            return
        ch = self.jobs[self.cur][0]
        o = [x[0] for x in self.handles() if x[2] != h[2]] + ([ch.L] if ch.closed else [])
        lo = max([x for x in o if x < h[0]] or [0.0]) + 0.01 * ch.L
        hi = min([x for x in o if x > h[0]] or [ch.L]) - 0.01 * ch.L
        if not 0.0 < h[0] < ch.L or hi <= lo:
            return
        s = min(max(s, lo), hi)
        k, t = mf.place(self.obj, ch, s)
        pts = list(self.obj.RadiusPoints)
        pts[h[2]] = V(k, t, h[1])
        self.obj.RadiusPoints = pts
        self.sel = s
        self.refresh()

    # --- kesme duzlemleri ---
    def _planes(self):
        """Her duzlem, kenari kestigi yerde bir cerceve ve fillet'in kaldigi yana bakan kisa bir cizgiyle gorunur."""
        P, N = [], []
        links = mf.cut_links(self.obj)
        box = self.shape.BoundBox.DiagonalLength
        size = min(max([2.5 * max(j[1].R) for j in self.jobs] + [0.03 * box]), 0.12 * box)
        cut = self.jobs[0][0].cut if self.jobs else ()
        for o, sub in links:
            x = mf.plane_of(self.obj, o, sub)
            if x is None:
                continue
            p, n = x
            at = []
            for fr in self.frames:
                d = [(f.p - p).dot(n) for f in fr]
                at += [f.p + (g.p - f.p) * (a / (a - b)) for f, g, a, b in zip(fr, fr[1:], d, d[1:]) if a * b < 0 or a == 0 and b]
                at += [fr[-1].p] if d[-1] == 0 else []
            if not at:
                c = self.shape.BoundBox.Center
                at = [c - n * (c - p).dot(n)]
            rot = App.Rotation(V(0, 0, 1), n)
            a, b = rot.multVec(V(size, 0, 0)), rot.multVec(V(0, size, 0))
            sides = [V(*h[3:]) for r in cut for h in r if abs((V(*h[:3]) - p).dot(n)) < 1e-6 and abs(V(*h[3:]).dot(n)) > 1 - 1e-6]
            for c in at[:12]:
                P += [tuple(self.world(c + q)) for q in (a + b, b - a, (a + b) * -1, a - b, a + b)]
                N.append(5)
                if sides:
                    P += [tuple(self.world(q)) for q in (c, c + sides[0] * size)]
                    N.append(2)
        self.p_line.numVertices.setNum(0)
        self.p_coord.point.setValues(0, max(len(P), 1), P or [(0.0, 0.0, 0.0)])
        self.p_coord.point.setNum(max(len(P), 1))
        self.p_line.numVertices.setValues(0, len(N), N)
        self.p_line.numVertices.setNum(len(N))

    def pick_plane(self, on):
        """Pick plane dugmesi. Once secilmis bir yuz / duzlem varsa hemen alinir."""
        self.picking = bool(on)
        self.loop.away()
        if on:
            self.picked_plane()
        if self.picking:
            self.panel.say(translate("PimpMyFreeCAD", "Click a flat face, or a datum or origin plane (also in the tree)."), "#e0a040")
        self.panel.pick.setChecked(self.picking)

    def picked_plane(self):
        if self.closed_() or not self.picking:
            return
        sel = [(so.Object, sub) for so in Gui.Selection.getSelectionEx() for sub in (so.SubElementNames or ("",))]
        if not sel:
            return
        Gui.Selection.clearSelection()
        o, sub = sel[-1]
        sub = sub.split(".")[-1]
        sub = sub if sub.startswith("Face") else ""
        links = mf.cut_links(self.obj)
        if o is self.obj or self.obj in o.OutListRecursive or mf.plane_of(self.obj, o, sub) is None:
            self.panel.say(translate("PimpMyFreeCAD", "This is not a flat face or a plane that can be used here."), "#ff6b60")
            return
        if any(o is a and sub == b for a, b in links):
            return
        self.picking = False
        self.panel.pick.setChecked(False)
        self.set_planes(links[-1:] + [(o, sub)] if len(links) > 1 else links + [(o, sub)])

    def set_planes(self, links):
        """Duzlemleri yaz. Tek duzlemde, etkin kenarda tiklanan yerin (yoksa kenarin uzun parcasinin) yani secilir."""
        self.obj.CutPlanes = [(o, (sub,)) for o, sub in links]
        self.obj.CutOtherSide = False
        if len(links) == 1 and self.jobs:
            p, n = mf.plane_of(self.obj, *links[0])
            ch = self.jobs[self.cur][0]
            s = self.sel if self.sel is not None else self.click
            d = [(f.p - p).dot(n) for f in mf.frames(self.shape, ch, 24)] if s is None else [(ch.at(s)[0] - p).dot(n)]
            self.obj.CutOtherSide = sum(x > 0 for x in d) < sum(x < 0 for x in d)
        self.refresh()

    def set_only(self, on):
        """Yalniz secili parca: teget komsular zincire girmez. Etkin zincir tiklanan kenarinkidir."""
        edge = next(iter(self.jobs[self.cur][0].edges), None) if self.jobs else None
        mine = [i for i in (int(n[4:]) - 1 for n in mf.edge_names(self.obj)) if self.jobs and i in self.jobs[self.cur][0].edges]
        self.obj.OnlySelected = bool(on)
        self.panel.long.setEnabled(bool(on))
        self._read()
        edge = mine[0] if mine else edge
        self.cur = next((k for k, j in enumerate(self.jobs) if edge in j[0].edges), 0)
        self.sel = self.click = None
        self.refresh()

    def set_long(self, on):
        self.obj.Extended = bool(on)
        self.refresh()

    def other_side(self):
        if mf.cut_links(self.obj):
            self.obj.CutOtherSide = not self.obj.CutOtherSide
            self.refresh()

    def remove_plane(self, k):
        links = mf.cut_links(self.obj)
        if links:
            del links[k if 0 <= k < len(links) else -1]
            self.set_planes(links)

    # --- loop dugmesi ---
    def closed_(self):
        return getattr(self, "closed", False)

    def _tick(self):
        for g in self.arrows:
            g.update_scale()
        if self.loop.isVisible():
            self.loop.follow()
        if self.waiting:
            self._exact()

    def picked(self, name, pnt):
        """FreeCAD'in secimiyle tiklanan kenar: fillet'e eklenir, yaninda Loop dugmesi cikar."""
        if self.closed_():
            return
        for so in Gui.Selection.getSelectionEx():
            if so.Object is self.base() and name in so.SubElementNames and mf.expand(self.shape, [name]):
                if self.chain_of(name) is not None:        # zaten fillet'te: ok / nokta tiklamasi FreeCAD'e de dusmus
                    Gui.Selection.clearSelection()
                    return
                self.take([name], [], name)
                self.loop.offer(int(name[4:]) - 1, V(*pnt))
                return

    def chain_of(self, name):
        i = int(name[4:]) - 1
        return next((k for k, j in enumerate(self.jobs) if i in j[0].edges), None)

    def base(self):
        return self.obj.Edges[0] if self.obj.Edges else self.obj.BaseFeature

    def show_loop(self, names):
        P, N = [], []
        for n in names:
            e = self.shape.getElement(n)
            Q = [self.world(q) for q in e.discretize(2 if "Line" in e.Curve.TypeId else 40)]
            P += [tuple(q) for q in Q]
            N.append(len(Q))
        self.l_coord.point.setValues(0, max(len(P), 1), P or [(0.0, 0.0, 0.0)])
        self.l_line.numVertices.setValues(0, len(N), N)
        self.l_line.numVertices.setNum(len(N))

    def take(self, add, drop, edge):
        """Loop dugmesi: kenarlari ekle / geri al; tiklanan kenarin zinciri etkin olur."""
        if (add or drop) and mf.change_edges(self.obj, add=add, remove=drop):
            Gui.Selection.clearSelection()
            self._read()
            i = int(edge[4:]) - 1
            self.cur = next((k for k, j in enumerate(self.jobs) if i in j[0].edges), 0)
            self.sel = self.click = None
            self.refresh()

    # --- kenarlar ---
    def selection(self):
        out = []
        for so in Gui.Selection.getSelectionEx():
            if so.Object is self.base():
                out += mf.expand(self.shape, so.SubElementNames)
        return out

    def add_edges(self):
        if mf.change_edges(self.obj, add=self.selection()):
            Gui.Selection.clearSelection()
            self._read()
            self.cur, self.sel, self.click = max(len(self.jobs) - 1, 0), None, None
            self.refresh()

    def remove_edges(self, names=None):
        """Listede secili kenarlari cikar; secim yoksa etkin zinciri."""
        if not self.jobs:
            return
        self.loop.away()
        names = names or ["Edge%d" % (x[0] + 1) for x in self.jobs[self.cur][0].items]
        if mf.change_edges(self.obj, remove=names):
            self.show_loop([])
            self.sel = self.click = None
            self.refresh()

    # --- fare ---
    def _pick_handle(self, pos):
        best = None
        for h in self.handles():
            q = sm.screen_point(self.view, self.world(self.jobs[self.cur][0].at(h[0])[0]))
            d = ((q[0] - pos[0]) ** 2 + (q[1] - pos[1]) ** 2) ** 0.5
            if d < 12 and (best is None or d < best[0]):
                best = (d, h)
        return best and best[1]

    def _pick_chain(self, pos, only=None, radius=9.0):
        """Imlecin altindaki zincir ve yeri: (zincir, s) ya da None."""
        best = None
        for i, fr in enumerate(self.frames):
            if only is not None and i != only:
                continue
            S = [sm.screen_point(self.view, self.world(f.p)) for f in fr]
            for k in range(len(S) - 1):
                (ax, ay), (bx, by) = S[k], S[k + 1]
                L2 = (bx - ax) ** 2 + (by - ay) ** 2
                t = 0.0 if L2 < 1e-9 else min(max(((pos[0] - ax) * (bx - ax) + (pos[1] - ay) * (by - ay)) / L2, 0), 1)
                d = ((pos[0] - ax - t * (bx - ax)) ** 2 + (pos[1] - ay - t * (by - ay)) ** 2) ** 0.5
                if (radius is None or d < radius) and (best is None or d < best[0]):
                    best = (d, i, fr[k].s + t * (fr[k + 1].s - fr[k].s))
        return best and best[1:]

    def on_btn(self, cb):
        ev = cb.getEvent()
        if ev.getButton() != coin.SoMouseButtonEvent.BUTTON1 or cb.isHandled():
            return
        if self.picking:                                   # yuz seciliyor: tiklama FreeCAD'in
            return
        if ev.wasCtrlDown() or ev.wasShiftDown():          # Ctrl + tiklama: FreeCAD'in coklu secimi
            return
        pos = ev.getPosition().getValue()
        if ev.getState() != coin.SoButtonEvent.DOWN:
            if self.drag is not None:
                cb.setHandled()
                self.drag = None
                self.refresh()
            return
        if not self.jobs or any(g._label_hit(pos) for g in self.arrows):
            return
        h = self._pick_handle(pos)
        if h is None and any(g._hit(pos) for g in self.arrows):
            return
        if h is not None:
            cb.setHandled()
            self.sel, self.click, self.drag = h[0], None, h
            self.refresh()
            return
        c = self._pick_chain(pos)
        self.loop.away()
        if c is None:
            return                                         # bosluk ya da baska kenar: secim FreeCAD'e kalsin
        cb.setHandled()
        now, last = time.monotonic(), self.last
        self.last = (now, c[0])
        self.cur, self.click, self.sel = c[0], c[1], None
        if last and last[1] == c[0] and (now - last[0]) * 1000 <= QtWidgets.QApplication.doubleClickInterval():
            self.last = None
            self.add_point(c[1])                           # cift tiklama: noktayi hemen koy
            return
        self.refresh()
        ch = self.jobs[self.cur][0]
        self.loop.offer(ch.edge_at(c[1])[0], self.world(ch.at(c[1])[0]))

    def on_move(self, cb):
        if self.drag is None:
            return
        if not sm._left_held():
            self.drag = None
            self.refresh()
            return
        cb.setHandled()
        c = self._pick_chain(cb.getEvent().getPosition().getValue(), self.cur, None)
        h = self.selected()
        if c is not None and h is not None:
            self.move_point(h, c[1])

    # --- bitis ---
    def finish(self, ok):
        self.finished = True
        self.close()
        global _editor
        _editor = None
        if ok:
            self.doc.commitTransaction()
        else:
            self.doc.abortTransaction()
        Gui.ActiveDocument.resetEdit()
        while not ok and self.fresh and self.doc.getObject(self.fresh) is not None and self.doc.UndoCount:
            self.doc.undo()
        self.doc.recompute()

    def close(self):
        if getattr(self, "closed", False):
            return
        self.closed = True
        if getattr(self, "keys", None) is not None:
            self.keys.remove()
        if not getattr(self, "finished", False):
            self.doc.commitTransaction()
            self.obj.touch()
            self.doc.recompute()
        self.timer.stop()
        self.exact.stop()
        Gui.Selection.removeObserver(self.watcher)
        self.loop.hide()
        self.loop.deleteLater()
        for g in self.arrows:
            g.remove()
        try:
            self.view.removeEventCallbackPivy(coin.SoMouseButtonEvent.getClassTypeId(), self.cb_btn)
            self.view.removeEventCallbackPivy(coin.SoLocation2Event.getClassTypeId(), self.cb_mov)
            self.parent.removeChild(self.root)
        except Exception:
            pass
        self.root.unref()
        self._preview_off()
        Gui.Control.closeDialog()


class Panel(object):
    def __init__(self, ed):
        self.ed = ed
        self.syncing = False
        self.form = w = QtWidgets.QWidget()
        w.setWindowTitle(translate("PimpMyFreeCAD", "Magic Fillet"))
        lay = QtWidgets.QVBoxLayout(w)
        tip = QtWidgets.QLabel(translate("PimpMyFreeCAD", "Drag the arrow to change the radius. Double-click the edge to put a radius "
                                         "point there, then drag its arrow. Drag the point itself to slide it along the "
                                         "edge."))
        tip.setWordWrap(True)
        lay.addWidget(tip)
        f = QtWidgets.QFormLayout()
        self.radius = self._qspin()
        self.radius.setToolTip(translate("PimpMyFreeCAD", "Radius of every edge without points, and of the ends you have not changed"))
        f.addRow(translate("PimpMyFreeCAD", "Radius"), self.radius)
        self.most, self.most_row = QtWidgets.QLabel(), QtWidgets.QWidget()
        row = QtWidgets.QHBoxLayout(self.most_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.most, 1)
        b = QtWidgets.QPushButton(translate("PimpMyFreeCAD", "Apply"))
        b.setSizePolicy(QtWidgets.QSizePolicy.Maximum, QtWidgets.QSizePolicy.Fixed)
        b.clicked.connect(lambda checked=False: ed.apply_largest())
        row.addWidget(b)
        self.most_row.setToolTip(translate("PimpMyFreeCAD", "Up to this radius the ball touches both faces smoothly. A larger ball "
                                           "rests on the edge where the shorter face ends and stays smooth on the other"))
        f.addRow(translate("PimpMyFreeCAD", "Largest smooth radius"), self.most_row)
        self.most_form = f
        lay.addLayout(f)
        g = QtWidgets.QGroupBox(translate("PimpMyFreeCAD", "Radius points"))
        v = QtWidgets.QVBoxLayout(g)
        self.table = QtWidgets.QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels([translate("PimpMyFreeCAD", "Place (%)"), translate("PimpMyFreeCAD", "Radius")])
        self.table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.table.setMinimumHeight(150)
        self.table.itemChanged.connect(self._cell)
        self.table.currentCellChanged.connect(self._row)
        v.addWidget(self.table)
        v.addLayout(self._buttons(((translate("PimpMyFreeCAD", "Add point"), lambda: ed.add_point()),
                                   (translate("PimpMyFreeCAD", "Delete point"), ed.delete_point))))
        lay.addWidget(g)
        g = QtWidgets.QGroupBox(translate("PimpMyFreeCAD", "Edges"))
        v = QtWidgets.QVBoxLayout(g)
        self.edges = EdgeList(self._remove)
        self.edges.setToolTip(translate("PimpMyFreeCAD", "Edges that run smoothly into each other count as one"))
        self.edges.itemSelectionChanged.connect(self._picked)
        v.addWidget(self.edges)
        v.addLayout(self._buttons(((translate("PimpMyFreeCAD", "Add selection"), ed.add_edges),
                                   (translate("PimpMyFreeCAD", "Remove"), self._remove))))
        self.only = QtWidgets.QCheckBox(translate("PimpMyFreeCAD", "Only the selected segment"))
        self.only.setToolTip(translate("PimpMyFreeCAD", "Rounds only the edges in the list. Off: the fillet also follows the edges that "
                                       "run smoothly on from them"))
        self.only.setChecked(mf.only_selected(ed.obj))
        self.only.toggled.connect(ed.set_only)
        self.long = QtWidgets.QCheckBox(translate("PimpMyFreeCAD", "Extended"))
        self.long.setToolTip(translate("PimpMyFreeCAD", "The fillet of an outer edge runs straight on past both ends of the segment "
                                       "and cuts the sides too, until the body ends or a wall comes"))
        self.long.setChecked(ed.obj.Extended)
        self.long.setEnabled(mf.only_selected(ed.obj))
        self.long.toggled.connect(ed.set_long)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.only)
        row.addWidget(self.long)
        row.addStretch(1)
        v.addLayout(row)
        lay.addWidget(g)
        g = QtWidgets.QGroupBox(translate("PimpMyFreeCAD", "Cutting planes"))
        g.setToolTip(translate("PimpMyFreeCAD", "The fillet is made only between two planes, or on one side of a single plane. "
                                                "Outside them the edge stays sharp"))
        v = QtWidgets.QVBoxLayout(g)
        self.planes = QtWidgets.QListWidget()
        self.planes.setFixedHeight(48)
        v.addWidget(self.planes)
        row = QtWidgets.QHBoxLayout()
        self.pick = QtWidgets.QPushButton(translate("PimpMyFreeCAD", "Pick plane"))
        self.pick.setCheckable(True)
        self.pick.clicked.connect(lambda on=False: ed.pick_plane(on))
        row.addWidget(self.pick)
        self.flip = QtWidgets.QPushButton(translate("PimpMyFreeCAD", "Other side"))
        self.flip.setToolTip(translate("PimpMyFreeCAD", "One plane: the fillet goes to its other side. Two planes: outside them "
                                                        "instead of between them"))
        self.flip.clicked.connect(lambda checked=False: ed.other_side())
        row.addWidget(self.flip)
        self.unplane = QtWidgets.QPushButton(translate("PimpMyFreeCAD", "Remove"))
        self.unplane.clicked.connect(lambda checked=False: ed.remove_plane(self.planes.currentRow()))
        row.addWidget(self.unplane)
        v.addLayout(row)
        lay.addWidget(g)
        self.log = QtWidgets.QPlainTextEdit()              # iletiler altta, yeri sabit: ustteki araclar kaymaz
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(200)
        self.log.setFixedHeight(110)
        self.log.setFocusPolicy(QtCore.Qt.ClickFocus)
        self.log.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        self.log.setStyleSheet("QPlainTextEdit { background: #16181c; color: #c8ccd4; border: 1px solid #6a6e76; padding: 3px; }")
        self.said, self.failed = None, False
        lay.addWidget(self.log)
        lay.addStretch(1)
        self.set_radius_box()
        try:
            self.radius.valueChanged.connect(lambda *a: self._radius())
        except Exception:
            self.radius.editingFinished.connect(self._radius)

    @staticmethod
    def _buttons(items):
        row = QtWidgets.QHBoxLayout()
        for text, fn in items:
            b = QtWidgets.QPushButton(text)
            b.clicked.connect(lambda checked=False, fn=fn: fn())
            row.addWidget(b)
        return row

    def _qspin(self):
        try:
            w = Gui.UiLoader().createWidget("Gui::QuantitySpinBox")
            w.setProperty("unit", "mm")
            w.setProperty("minimum", 0.0)
            w.setProperty("singleStep", 0.5)
            Gui.ExpressionBinding(w).bind(self.ed.obj, "Radius")
            w._qty = True
        except Exception:
            w = QtWidgets.QDoubleSpinBox()
            w.setRange(0.01, 1e6)
            w.setSuffix(" mm")
            w.setKeyboardTracking(False)
            w._qty = False
        return w

    def set_radius_box(self):
        v = self.ed.obj.Radius.Value
        if self.radius._qty:
            self.radius.setProperty("rawValue", float(v))
        else:
            self.radius.setValue(float(v))

    def _radius(self):
        if self.syncing or has_expression(self.ed.obj, "Radius"):
            return
        v = self.radius.property("rawValue") if self.radius._qty else self.radius.value()
        if v is not None and float(v) > 0 and abs(float(v) - self.ed.obj.Radius.Value) > 1e-9:
            self.ed.obj.Radius = float(v)
            self.ed.refresh()

    def _remove(self):
        self.ed.remove_edges(self.edges.names())

    def _picked(self):
        """Listeden secilen kenarlar 3B'de parlar; sonuncusunun zinciri etkin olur."""
        if self.syncing:
            return
        names = self.edges.names()
        self.ed.show_loop(names)
        item = self.edges.currentItem()
        if names and item is not None:
            k = self.ed.chain_of(item.data(QtCore.Qt.UserRole))
            if k is not None and k != self.ed.cur:
                self.ed.cur, self.ed.sel, self.ed.click = k, None, None
                self.ed.refresh()

    def _list(self):
        """Her secili kenar bir satir: adi, tegetlikle birlikte giden kenarlar ve yaricapi. Secim korunur."""
        ed, chosen = self.ed, self.edges.names()
        own = mf.edge_names(ed.obj)
        rows, seen = [], set()
        for n in own:
            k = ed.chain_of(n)
            text = n
            if k is not None:
                ch, law, _m = ed.jobs[k]
                more = ["Edge%d" % (x[0] + 1) for x in ch.items]
                more = [m for m in more if m not in own] if k not in seen else []
                seen.add(k)
                if more:
                    text += "  (+ %s)" % ", ".join(more)
                lo, hi = min(law.R), max(law.R)
                text += "   " + (length_text(lo) if hi - lo < 1e-6 else "%s \u2013 %s" % (length_text(lo), length_text(hi)))
            rows.append((n, text))
        if [(self.edges.item(i).data(QtCore.Qt.UserRole), self.edges.item(i).text())
                for i in range(self.edges.count())] == rows:
            return
        self.edges.clear()
        for n, text in rows:
            item = QtWidgets.QListWidgetItem(text)
            item.setData(QtCore.Qt.UserRole, n)
            self.edges.addItem(item)
            if n in chosen:
                item.setSelected(True)
                self.edges.setCurrentItem(item, QtCore.QItemSelectionModel.NoUpdate)

    def _row(self, r, *_a):
        H = self.ed.handles()
        if not self.syncing and 0 <= r < len(H):
            self.ed.sel, self.ed.click = H[r][0], None
            QtCore.QTimer.singleShot(0, self.ed_refresh)

    def ed_refresh(self):
        if not getattr(self.ed, "closed", False):
            self.ed.refresh()

    def _cell(self, item):
        if self.syncing:
            return
        H = self.ed.handles()
        if item.row() >= len(H):
            return
        h = H[item.row()]
        try:
            t = item.text().strip()
            if item.column() == 1:
                q = App.Units.Quantity(t)
                r = float(q.Value) if q.Unit == App.Units.Unit() else float(q.getValueAs("mm"))
                if r > 0:
                    self.ed.set_radius(h, r)
                    self.ed.sel = h[0]
            else:
                x = float(t.replace("%", "").replace(",", ".")) / 100.0
                self.ed.move_point(h, x * self.ed.jobs[self.ed.cur][0].L)
        except Exception:                                  # okunamayan yazi: eski deger geri gelir
            pass
        QtCore.QTimer.singleShot(0, self.ed_refresh)

    def sync(self, err=None):
        self.syncing = True
        try:
            self.status(err)
            if not self.ed.jobs and not err:
                self.say(translate("PimpMyFreeCAD", "Click the edges to round in the 3D view."), "#e0a040")
            self.set_radius_box()
            self.most.setText("\u2014" if self.ed.largest is None else length_text(self.ed.largest))
            self.most_row.setEnabled(self.ed.largest is not None)
            self._list()
            names = ["%s%s" % (o.Label, "  " + sub if sub else "") for o, sub in mf.cut_links(self.ed.obj)]
            if names != [self.planes.item(i).text() for i in range(self.planes.count())]:
                self.planes.clear()
                self.planes.addItems(names)
            self.flip.setEnabled(bool(names))
            self.unplane.setEnabled(bool(names))
            H, h = self.ed.handles(), self.ed.selected()
            self.table.setRowCount(len(H))
            L = self.ed.jobs[self.ed.cur][0].L if self.ed.jobs else 1.0
            for r, x in enumerate(H):
                inner = x[2] is not None and 1e-6 * L < x[0] < (1 - 1e-6) * L
                for c, t in enumerate(("%.1f" % (100.0 * x[0] / L), length_text(x[1]))):
                    it = QtWidgets.QTableWidgetItem(t)
                    if c == 0 and not inner:               # uclarin yeri degismez
                        it.setFlags(it.flags() & ~QtCore.Qt.ItemIsEditable)
                    self.table.setItem(r, c, it)
            if h is not None:
                self.table.selectRow(H.index(h))
            else:
                self.table.clearSelection()
                self.table.setCurrentCell(-1, -1)
        finally:
            self.syncing = False

    def say(self, text, color):
        """Alttaki ekrana bir satir; ust uste ayni ileti yazilmaz."""
        if text == self.said:
            return
        self.said = text
        at = self.log.textCursor()
        at.movePosition(QtGui.QTextCursor.End)
        form = QtGui.QTextCharFormat()
        form.setForeground(QtGui.QColor(color))
        at.insertText(("\n" if self.log.toPlainText() else "") + "> " + text, form)
        self.log.setTextCursor(at)
        self.log.ensureCursorVisible()

    def status(self, err):
        """Hata (kirmizi). Bos ileti ekrani silmez: gecmis okunabilsin."""
        if err:
            self.failed = True
            self.say(err, "#ff6b60")

    def good(self, text):
        """Hatadan sonra duzelince bir satir."""
        if self.failed:
            self.failed = False
            self.say(text, "#6bd68a")

    def getStandardButtons(self):
        B = QtWidgets.QDialogButtonBox
        return sm.btn_flags(B.Ok, B.Cancel)

    def accept(self):
        self._radius()
        self.ed.exact.stop()
        if not mf.edge_names(self.ed.obj):
            self.status(translate("PimpMyFreeCAD", "Magic Fillet: select at least one edge"))
            return False
        self.ed.obj.touch()
        self.ed.doc.recompute()
        if "Invalid" in self.ed.obj.State:                 # hatali sonucla cikilmaz: nedeni panelde
            self.status(str(self.ed.obj.getStatusString()))
            return False
        self.ed.saved = (True, False)                      # yeni govde gorunur, onceki gizli
        self.ed.finish(True)
        return True

    def reject(self):
        self.ed.exact.stop()
        self.ed.finish(False)
        return True
