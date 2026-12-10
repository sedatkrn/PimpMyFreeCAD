# -*- coding: utf-8 -*-
"""Devir yüzeyli (eksenel simetrik: silindir/koni/küre profili) aletler için, genel 3B
yolda karakteristik (grazing) yüzeyin KAPALI FORMU - SEDE'nin Runge-Kutta ODE'sine gerek
kalmadan, çünkü devir yüzeyinin simetrisi n.v=0 koşulunu theta'da bir trigonometrik
denkleme indirgiyor:

    A(w,s) + B(w,s) cos(theta) + C(w,s) sin(theta) = 0

Alet, yolun hareketli çerçevesine (t,y,z = pda_bodysweep_sections.PolyPath.at(s) sütunları)
rijit şekilde tutturulmuş kabul edilir; aletin kendi ekseni bu üç yerel eksenden biriyle
çakışık olabilir (axis='t' | 'y' | 'z' - 't' = Rail Pipe gibi yol teğetiyle çakışık montaj,
'z' = tuzluk/frustum gibi dikey montaj).

Türetme (bkz. docs/ANALYTIC_SWEEP_NOTES.md):
    X0(w,theta) = w*a + rho(w)*(cos(theta) e1 + sin(theta) e2)      (alet-yerel çerçevede)
    N0(w,theta) = (cos(theta) e1 + sin(theta) e2) - rho'(w)*a        (yüzey normali, olceksiz)
    n.v=0  <=>  N0.e0 + N0.(omega x X0) = 0                         (e0 = (1,0,0), M^T*t_path)
burada omega(s), yerel (govde) acisal hiz vektörü: M^T dM/ds'nin eksen-vektör karşılığı.
"""
import numpy as np


def frame_omega(path, s, h=None):
    """P(s), M(s) ve M'nin govde-cercevesindeki acisal hiz vektoru omega(s) (3,).
    omega, M^T (dM/ds) = [omega]_x (skew-simetrik) esitliginden merkezi fark ile."""
    if h is None:
        h = max(1e-4, path.L * 1e-6)
    P, M = path.at(s)
    _, Mp = path.at(min(s + h, path.L))
    _, Mm = path.at(max(s - h, 0.0))
    dM = (Mp - Mm) / (2 * h) if (s + h <= path.L and s - h >= 0) else (Mp - M) / max(h, 1e-9)
    Omega = M.T @ dM
    Omega = 0.5 * (Omega - Omega.T)           # sayisal gurultu icin skew'e izdusum
    omega = np.array([Omega[2, 1], Omega[0, 2], Omega[1, 0]])
    return P, M, omega


_AXES = {
    "t": (np.array([1.0, 0, 0]), np.array([0.0, 1, 0]), np.array([0.0, 0, 1])),
    "y": (np.array([0.0, 1, 0]), np.array([0.0, 0, 1]), np.array([1.0, 0, 0])),
    "z": (np.array([0.0, 0, 1]), np.array([1.0, 0, 0]), np.array([0.0, 1, 0])),
}


class AnalyticRevolveTool:
    """axis: aletin kendi simetri ekseni, yerel (t,y,z) cercevesinde 't'|'y'|'z'.
    rho(w), drho(w): eksen boyunca w in [w_lo,w_hi] icin kesit yaricapi ve turevi."""

    def __init__(self, axis, rho, drho, w_lo, w_hi):
        self.a, self.e1, self.e2 = _AXES[axis]
        self.rho, self.drho = rho, drho
        self.w_lo, self.w_hi = w_lo, w_hi

    def world_point(self, w, theta, P, M):
        X0 = w * self.a + self.rho(w) * (np.cos(theta) * self.e1 + np.sin(theta) * self.e2)
        return P + M @ X0

    def world_normal(self, w, theta, M):
        N0 = np.cos(theta) * self.e1 + np.sin(theta) * self.e2 - self.drho(w) * self.a
        n = M @ N0
        return n / np.linalg.norm(n)

    def _ABC(self, w, path, s, P=None, M=None, omega=None):
        if P is None:
            P, M, omega = frame_omega(path, s)
        a, e1, e2 = self.a, self.e1, self.e2
        rho, drho = self.rho(w), self.drho(w)
        e0 = np.array([1.0, 0, 0])
        # N0.e0 kismi (sabit terim, theta'ya gore A'ya katki):
        #   N0.e0 = cos(th)(e1.e0) + sin(th)(e2.e0) - drho*(a.e0)
        A0 = -drho * (a @ e0)
        Bc = e1 @ e0
        Cs = e2 @ e0
        # N0.(omega x X0) kismi: asagidaki turetme docs/ANALYTIC_SWEEP_NOTES.md'de.
        wxA = np.cross(omega, a)
        wxE1 = np.cross(omega, e1)
        wxE2 = np.cross(omega, e2)
        # X0 = w*a + rho*(cos th e1 + sin th e2);  N0 = cos th e1 + sin th e2 - drho*a
        # N0.(omega x X0) = w*(N0.(omega x a)) + rho*(N0.(omega x e1))*cos th-katkisi...
        # (cos th e1+sin th e2 - drho a).(w (omega x a) + rho cos th (omega x e1) + rho sin th (omega x e2))
        # sabit (th'siz) terim:
        A1 = w * (-drho * a @ wxA)
        # cos th terimi:
        Bc += w * (e1 @ wxA) + rho * (e1 @ wxE1) - drho * rho * (a @ wxE1)
        # sin th terimi:
        Cs += w * (e2 @ wxA) + rho * (e2 @ wxE2) - drho * rho * (a @ wxE2)
        # cos*sin capraz terimler analitik olarak iptal oluyor (bkz. not), kontrol icin
        # yine de olusabilecek kalinti terimi A'ya ekliyoruz (rho*(e1.wxE2 + e2.wxE1)/2 ~ 0 olmali)
        cross_resid = rho * (e1 @ wxE2 + e2 @ wxE1)
        return A0 + A1, Bc, Cs, cross_resid

    def grazing_thetas(self, w, path, s):
        """[(theta, world_point, world_normal), ...] - 0, 1 (tegetsel) ya da 2 kok."""
        P, M, omega = frame_omega(path, s)
        A, B, C, resid = self._ABC(w, path, s, P, M, omega)
        R = np.hypot(B, C)
        out = []
        if R < 1e-12:
            return out if abs(A) > 1e-9 else "all"   # A=B=C=0: tum daire gecerli
        if abs(A) > R + 1e-9:
            return out                                # kok yok (bu w,s'de grazing noktasi yok)
        phi = np.arctan2(C, B)
        d = np.clip(-A / R, -1.0, 1.0)
        dphi = np.arccos(d)
        for th in {(phi + dphi) % (2 * np.pi), (phi - dphi) % (2 * np.pi)}:
            out.append((th, self.world_point(w, th, P, M), self.world_normal(w, th, M)))
        return out
