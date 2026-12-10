# -*- coding: utf-8 -*-
"""Asil soru: SEDE'nin ODE/Runge-Kutta'ya ihtiyaci, yolun DUZLEMSEL olmasindan mi geliyor,
yoksa devir-yuzeyli aletler icin hicbir zaman gerekmiyor mu? Onceki iki ozel durum
(dikey montaj / yatik montaj) hep duzlemsel (zup) yollardaydi ve theta SABIT cikiyordu -
bu da supheli: belki sadece duzlemsellik basitlestiriyor. Burada GERCEKTEN burkulan
(duzlemsel olmayan, egriligi/burulmasi s boyunca degisen) bir 3B yol kuruyoruz ve ayni
kapali formu (hicbir ODE/entegrasyon olmadan, her (w,s) noktasinda BAGIMSIZ) test ediyoruz.

Calistir: python3 tests/validate_sede_nonplanar.py
"""
import sys, os
sys.path.insert(0, os.path.dirname(__file__) + "/..")
sys.path.insert(0, os.path.dirname(__file__) + "/../prototypes/analytic")
import numpy as np
from pda_bodysweep_sections import PolyPath
from pda_bodysweep_analytic import AnalyticRevolveTool


def numeric_nv(tool, path, w, theta, s, h=1e-4):
    P1, M1 = path.at(s - h); P2, M2 = path.at(s + h)
    a, e1, e2 = tool.a, tool.e1, tool.e2
    X0 = w * a + tool.rho(w) * (np.cos(theta) * e1 + np.sin(theta) * e2)
    x1 = P1 + M1 @ X0; x2 = P2 + M2 @ X0
    v = (x2 - x1) / (2 * h)
    _, M = path.at(s)
    n = tool.world_normal(w, theta, M)
    return n @ v


def warped_3d_path(n=4000, L_xy=150.0, turns=1.3):
    """Gercekten burkulan bir test yolu: XY'de donen bir egri + s boyunca DUZENSIZ
    (iki farkli frekansli sinus toplami) bir z profili - helisten farkli olarak egrilik/
    burulma s boyunca sabit KALMIYOR."""
    t = np.linspace(0, 2 * np.pi * turns, n)
    s_rel = np.linspace(0, 1, n)
    x = L_xy * np.cos(t) * (1 + 0.3 * np.sin(3.1 * s_rel))
    y = L_xy * np.sin(t) * (1 + 0.3 * np.cos(2.3 * s_rel))
    z = 120.0 + 40 * np.sin(2.5 * np.pi * s_rel) + 15 * np.sin(7.3 * np.pi * s_rel + 1.0)
    return np.c_[x, y, z]


def main():
    path = PolyPath(warped_3d_path(), mode="zup")
    print(f"burkulan yol uzunlugu L = {path.L:.1f}")

    govde = AnalyticRevolveTool(axis="z", rho=lambda w: 30.0, drho=lambda w: 0.0, w_lo=0, w_hi=120)
    rod_t = AnalyticRevolveTool(axis="t", rho=lambda w: 30.0, drho=lambda w: 0.0, w_lo=0, w_hi=120)

    s_vals = np.linspace(20, path.L - 20, 14)

    print("\n=== eksen='z' (dikey montaj), GERCEKTEN burkulan 3B yol ===")
    thetas, worst = [], 0.0
    for s in s_vals:
        roots = govde.grazing_thetas(30.0, path, s)
        if roots == "all":
            continue
        for th, X, n in roots:
            nv = numeric_nv(govde, path, 30.0, th, s)
            nv_off = numeric_nv(govde, path, 30.0, th + 0.15, s)
            worst = max(worst, abs(nv))
            thetas.append(np.degrees(th) % 360)
            print(f"  s={s:7.1f}  theta={np.degrees(th):8.3f}  n.v={nv:+.2e}  n.v(+0.15)={nv_off:+.2e}")
    spread = max(thetas) - min(thetas) if thetas else 0.0
    print(f"  -> theta araligi (max-min): {spread:.2f} derece  (sabit DEGIL - gercek 3B problem)")
    print(f"  -> en kotu |n.v|: {worst:.2e}")

    print("\n=== eksen='t' (yatik montaj), ayni burkulan yol, coklu w ===")
    worst2 = 0.0
    for s in s_vals:
        for w in (1.0, 60.0, 120.0):
            roots = rod_t.grazing_thetas(w, path, s)
            if roots == "all":
                continue
            for th, X, n in roots:
                nv = numeric_nv(rod_t, path, w, th, s)
                worst2 = max(worst2, abs(nv))
    print(f"  -> en kotu |n.v|: {worst2:.2e}")

    ok = spread > 1.0 and worst < 1e-2 and worst2 < 1e-2
    print("\nSONUÇ:", "DOGRULANDI - theta degisiyor (gercek 3B) AMA n.v=0 hala kapali formda, "
                       "entegrasyonsuz cozuluyor" if ok else "BEKLENMEYEN SONUÇ")


if __name__ == "__main__":
    main()
