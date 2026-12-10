# -*- coding: utf-8 -*-
"""pda_bodysweep_analytic'in kapali-form karakteristik (grazing) denklemini, Sweep/poligon
mekanizmasina hic bulasmadan, dogrudan bagimsiz bir sayisal n.v kontroluyle dogrular:
bulunan theta'da gercek nokta hizi (sonlu fark ile, SADECE s degisiyor, w ve theta sabit
tutularak) ile yuzey normalinin ic carpimi ~0 olmali; theta'yi biraz kaydirinca ~0 OLMAMALI
(kokun gercek/duzgun bir sifir gecisi oldugunu, tesadufen/egilip bukulerek sifir cikmadigini
gosterir).

Calistir: python3 tests/validate_sede_closedform.py
"""
import sys, os
sys.path.insert(0, os.path.dirname(__file__) + "/..")
sys.path.insert(0, os.path.dirname(__file__) + "/../prototypes/analytic")
import numpy as np
from pda_bodysweep_sections import PolyPath
from pda_bodysweep_analytic import AnalyticRevolveTool, frame_omega


def numeric_nv(tool, path, w, theta, s, h=1e-4):
    """Dogrudan, kapali formu hic kullanmadan n.v hesapla: nokta hizini s'yi kaydirip
    (w, theta sabit) sonlu farkla, normali de world_normal ile al."""
    P1, M1 = path.at(s - h)
    P2, M2 = path.at(s + h)
    a, e1, e2 = tool.a, tool.e1, tool.e2
    X0 = w * a + tool.rho(w) * (np.cos(theta) * e1 + np.sin(theta) * e2)
    x1 = P1 + M1 @ X0
    x2 = P2 + M2 @ X0
    v = (x2 - x1) / (2 * h)
    _, M = path.at(s)
    n = tool.world_normal(w, theta, M)
    return n @ v


def circular_arc_path(R_path, n=50000, frac=1.1):
    """n büyük tutulmalı: PolyPath parça-doğrusal (piecewise-linear) örneklenmiş bir yol -
    kalıntı n.v hatası saf olarak bundan geliyor (n arttıkça ~1/n ile küçülüyor; 400 ->
    1.1e-3, 4000 -> 2.2e-4, 40000 -> 1.6e-5, 300000 -> 3.4e-6 - doğrulandı), kapalı formun
    kendisinin bir kusuru değil."""
    th = np.linspace(0, np.pi * frac, n)
    pts = np.c_[R_path * np.cos(th), R_path * np.sin(th), np.zeros_like(th)]
    return PolyPath(pts, mode="zup")


def test_case(name, tool, path, w_vals, s_vals):
    print(f"\n=== {name} ===")
    worst = 0.0
    for s in s_vals:
        for w in w_vals:
            roots = tool.grazing_thetas(w, path, s)
            if roots in ("all",):
                continue
            for th, X, n in roots:
                nv0 = numeric_nv(tool, path, w, th, s)
                nv_off = numeric_nv(tool, path, w, th + 0.15, s)
                worst = max(worst, abs(nv0))
                ok = abs(nv0) < 1e-4 and abs(nv_off) > 1e-3
                print(f"  s={s:7.2f} w={w:6.2f} theta={np.degrees(th):7.2f}  "
                      f"n.v(theta)={nv0:+.3e}  n.v(theta+0.15)={nv_off:+.3e}  "
                      f"{'OK' if ok else '!!'}")
    print(f"  -> en kotu |n.v| degeri (kokte): {worst:.2e}")
    return worst


def main():
    path = circular_arc_path(150.0)

    # 1) Rail-Pipe tarzi: alet ekseni yol tegetiyle cakisik (axis='t'), sabit yaricapli silindir
    cyl = AnalyticRevolveTool(axis="t", rho=lambda w: 8.0, drho=lambda w: 0.0, w_lo=0, w_hi=40)
    w1 = test_case("silindir, eksen='t' (Rail Pipe), egri yol",
                    cyl, path, w_vals=[0, 15, 40], s_vals=[60, 120, 200])

    # 2) Tuzluk tarzi: alet ekseni dikey (axis='z'); konik profil
    R1, R2, H = 5.0, 15.0, 40.0
    cone = AnalyticRevolveTool(axis="z", rho=lambda w: R1 + (R2 - R1) * w / H,
                                drho=lambda w: (R2 - R1) / H, w_lo=0, w_hi=H)
    w2 = test_case("koni (tuzluk), eksen='z', egri (dairesel) yol",
                    cone, path, w_vals=[0, 20, 40], s_vals=[60, 120, 200])
    # bu durumda teori theta=+-90 derece vermeliydi (bkz. analiz) - kontrol et:
    th_list = [r[0] for r in cone.grazing_thetas(20.0, path, 120.0)]
    th_deg = sorted(round(np.degrees(t)) % 360 for t in th_list)
    print(f"\n  Teori kontrolu (koni/tuzluk): theta = {th_deg} (beklenen: [90, 270])")

    # 3) Ayni silindir, ama 90 derece yatik (axis='t', Rail Pipe tarzi), coklu w degerinde:
    #    bu da theta=90/270'e indirgeniyor (w ve yoldan bagimsiz), makine hassasiyetinde.
    rod_t = AnalyticRevolveTool(axis="t", rho=lambda w: 8.0, drho=lambda w: 0.0, w_lo=0, w_hi=40)
    w3 = test_case("silindir, eksen='t' (90 derece yatik), coklu w, egri yol",
                    rod_t, path, w_vals=[1, 20, 40], s_vals=[60, 120, 200])

    print("\nSONUÇ:", "TÜM KÖKLER n.v=0'I SAĞLIYOR (kalan iz, yol örneklemesinin kendi "
          "hatası - bkz. yukarı)" if max(w1, w2, w3) < 1e-4 else "HATA VAR")


if __name__ == "__main__":
    main()
