#!/usr/bin/env python3
"""Cinemática directa/inversa del modelo 3D (URDF KR 16-2, el mismo que la página) en el sistema $ROBROOT de KUKA.

El URDF dice que `base` = $ROBROOT y `tool0` = $FLANGE. Una pose E6POS {X,Y,Z,A,B,C} (mm, grados) es la de la brida
cuando $TOOL es nulo (el KRC4 real da `$TOOL` = 0 con `$ACT_TOOL` = 1). Euler KUKA: R = Rz(A)·Ry(B)·Rx(C).
"""
import numpy as np


HOMBRO_Z = 0.718  # el URDF dice 0.675; el $POS_ACT real da 43 mm más (calibrado con el home real, X e Y salen a < 1 mm)


def rx(a):
    c, s = np.cos(a), np.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def ry(a):
    c, s = np.cos(a), np.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def rz(a):
    c, s = np.cos(a), np.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def tf(r=None, p=(0, 0, 0)):
    t = np.eye(4)
    if r is not None:
        t[:3, :3] = r
    t[:3, 3] = p
    return t


def fk(q_deg):
    q = np.radians(q_deg)
    t = tf(None, (0, 0, HOMBRO_Z)) @ tf(rz(-q[0])) @ tf(None, (0.26, 0, 0)) @ tf(ry(q[1])) @ tf(None, (0.68, 0, 0)) @ tf(ry(q[2]))
    t = t @ tf(None, (0.67, 0, -0.035)) @ tf(rx(-q[3])) @ tf(ry(q[4])) @ tf(rx(-q[5])) @ tf(None, (0.158, 0, 0)) @ tf(ry(np.pi / 2))
    return t


def euler_kuka(r):
    b = np.arcsin(-r[2, 0])
    if abs(np.cos(b)) < 1e-9:
        return 0.0, np.degrees(b), np.degrees(np.arctan2(-r[1, 2], r[1, 1]))
    return (np.degrees(np.arctan2(r[1, 0], r[0, 0])), np.degrees(b), np.degrees(np.arctan2(r[2, 1], r[2, 2])))


def e6pos_de_ejes(q_deg):
    t = fk(q_deg)
    return [*(t[:3, 3] * 1000), *euler_kuka(t[:3, :3])]


def pose_a_matriz(x, y, z, a, b, c):
    return tf(rz(np.radians(a)) @ ry(np.radians(b)) @ rx(np.radians(c)), (x / 1000, y / 1000, z / 1000))


def error_pose(q, objetivo):
    """Residuo objetivo - actual: posición (m) y diferencia de matrices de rotación (nula solo si son iguales, a diferencia del
    vector de giro, que también se anula con 180° de diferencia y daba muñecas giradas)."""
    t = fk(q)
    return np.concatenate([objetivo[:3, 3] - t[:3, 3], 0.4 * (objetivo[:3, :3] - t[:3, :3]).flatten()])


LIMITES = [(-185, 185), (-155, 35), (-130, 154), (-350, 350), (-130, 130), (-350, 350)]  # KR 16-2; el KR 6/2 real no los publica aquí


def dentro_de_limites(q):
    return all(lo - 1e-6 <= v <= hi + 1e-6 for v, (lo, hi) in zip(q, LIMITES))


def ik(objetivo, semillas, signos=None, iteraciones=300):
    """Gauss-Newton amortiguado desde varias semillas. Entre las soluciones exactas elige la de menor giro de A4 y A6
    (la muñeca más centrada) que respete los límites y el signo de cada eje que fijan los bits T de KUKA (`signos`)."""
    mejor = None
    for s in semillas:
        q = np.array(s, float)
        for _ in range(iteraciones):
            e = error_pose(q, objetivo)
            if np.linalg.norm(e) < 1e-8:
                break
            j = np.zeros((12, 6))
            for i in range(6):
                dq = q.copy()
                dq[i] += 1e-4
                j[:, i] = (error_pose(dq, objetivo) - e) / np.radians(1e-4)
            paso = -np.degrees(np.linalg.solve(j.T @ j + 1e-4 * np.eye(6), j.T @ e))
            q = q + np.clip(paso, -10, 10)
        e = np.linalg.norm(error_pose(q, objetivo))
        if e > 1e-5 or not dentro_de_limites(q) or (signos is not None and not all(sg == 0 or q[i] * sg >= -1e-6 for i, sg in enumerate(signos))):
            continue
        coste = q[3] ** 2 + 0.5 * q[5] ** 2
        if mejor is None or coste < mejor[2]:
            mejor = (e, q, coste)
    return None if mejor is None else mejor[:2]


def signos_de_t(t):
    return [-1 if (t >> i) & 1 else 1 for i in range(6)]


if __name__ == "__main__":
    q = [2.18221402, -89.4956360, 90.9079742, 0.448153496, 88.1418839, -103.341240]
    print("FK del home real:", np.round(e6pos_de_ejes(q), 3))
    print("$POS_ACT real   : [935.101563, -36.5319481, 1188.47754, 74.4877701, 0.333075, 179.462921]")
