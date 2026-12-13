# -*- coding: utf-8 -*-
"""Analitik solid sweep cekirdeginin FreeCAD'siz dogrulamasi (sadece numpy).

    python3 tests/smoke_solidsweep_math.py

Her sahne icin olculen:
  max Phi   : siluet noktalarinin hicbiri supurulen katinin DISINDA olmamali (<= tol)
  sinirda % : |Phi| ~ 0 olanlar (gercek sinir)
  kirpilan %: Phi < 0 olanlar (ic kalmis, atilmali)
"""
import os
import sys
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import pda_solidsweep_math as M     # noqa: E402

TOL = 1e-6


def phi_exact(X, motion, body):
    best = np.full(len(X), np.inf)
    for i in range(motion.n):
        p = (X - motion.R[i]) @ motion.Q[i]
        np.minimum(best, body.sdf(p), out=best)
    return best


def check(name, motion, body, ncol=64):
    pts, nloops = [], []
    for i in range(1, motion.n - 1):
        loops = M.silhouette_loops(body, motion.t[i], motion.w[i])
        nloops.append(len(loops))
        for L in loops:
            pts.append(motion.to_world(i, M.resample_loop(L, ncol)))
    X = np.vstack(pts)
    v = phi_exact(X, motion, body)
    inside = v < -1e-3
    onb = np.abs(v) < 1e-3
    outside = int((v > TOL).sum())
    print("%-34s n=%6d  maxPhi %+.2e  sinirda %%%5.1f  kirpilan %%%5.1f  disarida %d  halka/poz %.2f"
          % (name, len(X), v.max(), 100 * onb.mean(), 100 * inside.mean(),
             outside, float(np.mean(nloops))))
    assert outside == 0, "%s: %d nokta katinin disinda" % (name, outside)
    assert onb.mean() > 0.3, "%s: sinirda nokta orani cok dusuk" % name
    return v


def s_path(n=260, amp=1.6, k=0.5, span=4 * np.pi):
    u = np.linspace(0, span, n)
    return np.column_stack([u, amp * np.sin(k * u), np.zeros_like(u)])


def spiral_path(n=320):
    u = np.linspace(0, 4 * np.pi, n)
    a = 2.0 - 1.75 * (u / (4 * np.pi))
    return np.column_stack([a * np.cos(u), a * np.sin(u), 0.42 * u])


def path3d(n=240):
    u = np.linspace(0, 8, n)
    return np.column_stack([u, 1.1 * np.sin(0.62 * u), 0.75 * np.sin(0.85 * u)])


def main():
    print("--- analitik solid sweep cekirdegi ---")

    # 1) dikdortgen kutu, S egrisi + 90 derece burulma
    box = M.box_body(0.30, 0.70, 0.45)
    m1 = M.Motion(s_path(), twist=90.0, mode="follow")
    check("kutu 0.6x1.4x0.9, S + 90 twist", m1, box)

    # 2) kola kutusu DIK (sabit eksen), konik sarmal yol
    can = M.cylinder_body(0.35, 1.20, nseg=64, axis=2)
    m2 = M.Motion(spiral_path(), mode="zup")
    check("silindir dik, konik sarmal", m2, can)

    # 3) kola kutusu, S egrisi + 90 derece burulma (eksen teget'e dik)
    can2 = M.cylinder_body(0.35, 1.20, nseg=64, axis=2)
    m3 = M.Motion(s_path(), twist=90.0, mode="follow")
    check("silindir, S + 90 twist", m3, can2)

    # 4) ters-T prizma, 3B yol, RMF
    prof = [(-0.8, -0.5), (0.8, -0.5), (0.8, -0.25), (0.2, -0.25),
            (0.2, 0.55), (-0.2, 0.55), (-0.2, -0.25), (-0.8, -0.25)]
    tee = M.prism_body(prof, 0.30, axis=0)
    m4 = M.Motion(path3d(), twist=0.0, mode="follow")
    check("ters-T prizma, 3B yol", m4, tee)

    # 5) cage + onizleme mesh
    for nm, mo, bd in (("kutu", m1, box), ("ters-T", m4, tee), ("silindir dik", m2, can)):
        cg = M.build_cage(mo, bd, ncol=48, rows=range(0, mo.n, 4))
        V, F = M.cage_to_mesh(cg, mo, bd)
        print("cage %-13s %3d satir x %d sutun, iz %d, atlanan %3d poz, kirpilan %%%4.1f -> mesh %5d kose %5d ucgen"
              % (nm, cg["rows"].shape[0], cg["rows"].shape[1], cg["ntracks"],
                 len(cg["skipped"]), 100 * cg["trimmed"], len(V), len(F)))
        assert cg["rows"].shape[0] > 5, "%s: cage satiri uretilemedi" % nm
        assert len(F) > 100, "%s: onizleme mesh'i bos" % nm

    # 6) SDF tutarliligi: govde yuzeyindeki noktalarda f ~ 0
    for b in (box, can, tee):
        d = b.sdf(b.V)
        assert np.abs(d).max() < 1e-9, "%s: SDF kose uzerinde sifir degil (%.2e)" % (b.name, np.abs(d).max())
    print("SDF kontrolu: tamam")
    print("TUM TESTLER GECTI")


if __name__ == "__main__":
    main()
