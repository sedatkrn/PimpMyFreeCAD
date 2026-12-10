# -*- coding: utf-8 -*-
"""Duz (planar) yuzler icin n.v=0 kosulunun LINEER kapali formunu dogrular - devir yuzeyindeki
trigonometrik A+B cos+C sin=0 yerine, burada A+B*u+C*v=0 (bir DOGRU, sabit s'de).
Test: kare kesitli bir boru (4 duz yuz), hem dikey (axis='z') hem yatik (axis='t') montaj,
gercekten burkulan 3B yol uzerinde."""
import sys, os
sys.path.insert(0, os.path.dirname(__file__) + "/..")
sys.path.insert(0, os.path.dirname(__file__) + "/../prototypes/analytic")
import numpy as np
from pda_bodysweep_sections import PolyPath
from pda_bodysweep_analytic import AnalyticFlatFace, frame_omega
from validate_sede_nonplanar import warped_3d_path


def numeric_nv_flat(face, path, u, v, s, h=1e-4):
    P1, M1 = path.at(s - h); P2, M2 = path.at(s + h)
    X0 = face.offset + u * face.dir_u + v * face.dir_v
    x1 = P1 + M1 @ X0; x2 = P2 + M2 @ X0
    vel = (x2 - x1) / (2 * h)
    _, M = path.at(s)
    n = face.world_normal(M)
    return n @ vel


def square_tube_faces(axis, half, w_lo, w_hi):
    _AXES_local = {
        "z": (np.array([0.,0,1]), np.array([1.,0,0]), np.array([0.,1,0])),
        "t": (np.array([1.,0,0]), np.array([0.,1,0]), np.array([0.,0,1])),
    }
    a, e1, e2 = _AXES_local[axis]
    faces = []
    for n0, off in [(e1, half*e1), (-e1, -half*e1), (e2, half*e2), (-e2, -half*e2)]:
        dir_v = e2 if abs(n0 @ e1) > 0.5 else e1
        faces.append(AnalyticFlatFace(n0, off, a, dir_v, w_lo, w_hi, -half, half))
    return faces


def main():
    path = PolyPath(warped_3d_path(), mode="zup")
    print(f"burkulan yol uzunlugu L = {path.L:.1f}\n")

    for axis in ("z", "t"):
        print(f"=== kare boru (yarim genislik 20mm), eksen='{axis}' ===")
        faces = square_tube_faces(axis, 20.0, 0.0, 100.0)
        worst, n_segs = 0.0, 0
        for s in np.linspace(20, path.L - 20, 8):
            for fi, face in enumerate(faces):
                seg = face.clip_segment(path, s)
                for X, n in seg:
                    # u,v degerlerini geri bulmak yerine, X0'i M^-1 ile geri alalim
                    P, M = path.at(s)
                    X0 = M.T @ (X - P)
                    # u,v projeksiyonu: X0 = offset + u*dir_u + v*dir_v (dir_u,dir_v ortonormal)
                    rel = X0 - face.offset
                    u = rel @ face.dir_u
                    v = rel @ face.dir_v
                    nv = numeric_nv_flat(face, path, u, v, s)
                    worst = max(worst, abs(nv))
                    n_segs += 1
                    print(f"  s={s:7.1f} face{fi} u={u:6.1f} v={v:6.1f}  n.v={nv:+.2e}")
        print(f"  -> {n_segs} kesisim noktasi, en kotu |n.v|={worst:.2e}\n")


def keyed_square_tube_faces(half=20.0, length=120.0, key_w=10.0, key_h=15.0):
    """Gercek canli FreeCAD testinde kullanilan koseli/cikintili boru: 40x40mm kare
    kesit + 10x15mm dikdortgen cikinti (kama), dikey montaj (axis='z')."""
    a = np.array([0., 0, 1.]); e1 = np.array([1., 0, 0.]); e2 = np.array([0., 1, 0.])
    return {
        "+X": AnalyticFlatFace(e1, half * e1, a, e2, 0, length, -half, half),
        "-X": AnalyticFlatFace(-e1, -half * e1, a, e2, 0, length, -half, half),
        "-Y": AnalyticFlatFace(-e2, -half * e2, a, e1, 0, length, -half, half),
        "+Y_sol": AnalyticFlatFace(e2, half * e2, a, e1, 0, length, -half, -key_w / 2),
        "+Y_sag": AnalyticFlatFace(e2, half * e2, a, e1, 0, length, key_w / 2, half),
        "kama_-X": AnalyticFlatFace(-e1, -(key_w / 2) * e1, a, e2, 0, length, half, half + key_h),
        "kama_+X": AnalyticFlatFace(e1, (key_w / 2) * e1, a, e2, 0, length, half, half + key_h),
        "kama_ust": AnalyticFlatFace(e2, (half + key_h) * e2, a, e1, 0, length, -key_w / 2, key_w / 2),
    }


def test_keyed_tube():
    """Ayni koseli/cikintili kama-boru aletini, GERCEK canli FreeCAD testindekinden farkli
    olarak burada sentetik, GERCEKTEN burkulan (duzlemsel olmayan) bir 3B yol uzerinde test
    eder (warped_3d_path - validate_sede_nonplanar.py'deki ayni fonksiyon). Gercek belgedeki
    DUZLEMSEL BSpline yol uzerinde (bkz. docs/ANALYTIC_SWEEP_NOTES.md, 10 Aralik 2026 canli
    test notu) sadece 2/8 yuzde (-Y, kama_ust) ic-grazing bulunmustu; burada burkulan yolda
    DAHA FAZLA yuzun (+Y_sol, +Y_sag de) grazing'e girdigi goruluyor - mantikli: yol daha
    fazla yonde egrildikce/buruldukce daha fazla yuz yonelimi "donus" etkisine maruz kaliyor."""
    from validate_sede_nonplanar import warped_3d_path
    path = PolyPath(warped_3d_path(), mode="zup")
    faces = keyed_square_tube_faces()
    s_vals = np.linspace(0, path.L, 60)

    print(f"\n=== koseli/cikintili boru (kama-boru), dikey montaj, SENTETIK burkulan 3B yol ===")
    worst = 0.0
    for name, face in faces.items():
        n_cross = 0
        for s in s_vals:
            seg = face.clip_segment(path, s)
            n_cross += len(seg)
            for X, n in seg:
                P, M = path.at(s)
                rel = (M.T @ (X - P)) - face.offset
                u = rel @ face.dir_u; v = rel @ face.dir_v
                nv = abs(numeric_nv(face, path, u, v, s))
                worst = max(worst, nv)
        durum = "IC-GRAZING VAR" if n_cross > 0 else "sabit isaretli (hep gorunur/hep gizli)"
        print(f"  {name:10s}  {n_cross:3d}/{len(s_vals)} kesisim  -> {durum}")
    print(f"  -> en kotu |n.v| (grazing noktalarinda): {worst:.2e}")


def numeric_nv(face, path, u, v, s, h=1e-4):
    return numeric_nv_flat(face, path, u, v, s, h)


if __name__ == "__main__":
    main()
    test_keyed_tube()
