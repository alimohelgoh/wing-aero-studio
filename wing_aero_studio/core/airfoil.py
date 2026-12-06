"""Airfoil profiles: loading, generation and re-panelling.

All profiles are stored normalised to unit chord, leading edge at (0, 0),
in Selig order (TE -> upper surface -> LE -> lower surface -> TE).
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

import numpy as np
from scipy.interpolate import splprep, splev


@dataclass
class Airfoil:
    name: str
    x: np.ndarray
    y: np.ndarray
    source: str = "built-in"
    meta: dict = field(default_factory=dict)

    # ------------------------------------------------------------------ props
    @property
    def max_thickness(self) -> float:
        xu, yu, xl, yl = self.surfaces()
        xs = np.linspace(0.01, 0.99, 200)
        return float(np.max(np.interp(xs, xu, yu) - np.interp(xs, xl, yl)))

    @property
    def max_camber(self) -> float:
        xu, yu, xl, yl = self.surfaces()
        xs = np.linspace(0.01, 0.99, 200)
        return float(np.max(0.5 * (np.interp(xs, xu, yu) + np.interp(xs, xl, yl))))

    def surfaces(self):
        """Return (xu, yu, xl, yl) each sorted by increasing x."""
        i_le = int(np.argmin(self.x))
        xu, yu = self.x[: i_le + 1][::-1], self.y[: i_le + 1][::-1]
        xl, yl = self.x[i_le:], self.y[i_le:]
        return xu, yu, xl, yl

    def to_dict(self) -> dict:
        return {"name": self.name, "x": self.x.tolist(), "y": self.y.tolist(),
                "source": self.source, "meta": self.meta}

    @staticmethod
    def from_dict(d: dict) -> "Airfoil":
        return Airfoil(d["name"], np.asarray(d["x"], float), np.asarray(d["y"], float),
                       d.get("source", "library"), d.get("meta", {}))


# ---------------------------------------------------------------------- NACA
def naca4(code: str, n: int = 120) -> Airfoil:
    code = code.strip().upper().replace("NACA", "").strip()
    if not re.fullmatch(r"\d{4}", code):
        raise ValueError("NACA 4-digit code must be four digits, e.g. 4412")
    m, p, t = int(code[0]) / 100, int(code[1]) / 10, int(code[2:]) / 100
    beta = np.linspace(0, np.pi, n)
    xc = 0.5 * (1 - np.cos(beta))
    yt = 5 * t * (0.2969 * np.sqrt(xc) - 0.1260 * xc - 0.3516 * xc**2
                  + 0.2843 * xc**3 - 0.1036 * xc**4)          # closed TE
    if m > 0 and p > 0:
        yc = np.where(xc < p, m / p**2 * (2 * p * xc - xc**2),
                      m / (1 - p) ** 2 * ((1 - 2 * p) + 2 * p * xc - xc**2))
        dyc = np.where(xc < p, 2 * m / p**2 * (p - xc), 2 * m / (1 - p) ** 2 * (p - xc))
    else:
        yc = np.zeros_like(xc)
        dyc = np.zeros_like(xc)
    th = np.arctan(dyc)
    xu, yu = xc - yt * np.sin(th), yc + yt * np.cos(th)
    xl, yl = xc + yt * np.sin(th), yc - yt * np.cos(th)
    x = np.concatenate([xu[::-1], xl[1:]])
    y = np.concatenate([yu[::-1], yl[1:]])
    return Airfoil(f"NACA {code}", x, y, "NACA generator", {"code": code})


# NACA 5-digit mean lines (Abbott and von Doenhoff), tabulated for design CL = 0.3
_N5_STD = {1: (0.0580, 361.400), 2: (0.1260, 51.640), 3: (0.2025, 15.957), 4: (0.2900, 6.643), 5: (0.3910, 3.230)}
_N5_REF = {2: (0.1300, 51.990, 0.000764), 3: (0.2170, 15.793, 0.00677), 4: (0.3180, 6.520, 0.0303),
           5: (0.4410, 3.191, 0.1355)}


def naca5(code: str, n: int = 120) -> Airfoil:
    """NACA 5-digit section LPQXX. Q = 0 standard mean line, Q = 1 reflexed.

    The tabulated k1 is for a design lift coefficient of 0.3 (L = 2) and is scaled
    linearly for other L, as the mean-line ordinates are proportional to design CL.
    """
    code = code.strip().upper().replace("NACA", "").strip()
    if not re.fullmatch(r"\d{5}", code):
        raise ValueError("NACA 5-digit code must be five digits, e.g. 23012")
    L, P, Q, t = int(code[0]), int(code[1]), int(code[2]), int(code[3:]) / 100
    if L < 1 or Q not in (0, 1) or (Q == 0 and P not in _N5_STD) or (Q == 1 and P not in _N5_REF):
        raise ValueError(f"NACA {code} is not a defined 5-digit section")
    scale = L / 2.0
    beta = np.linspace(0, np.pi, n)
    xc = 0.5 * (1 - np.cos(beta))
    yt = 5 * t * (0.2969 * np.sqrt(xc) - 0.1260 * xc - 0.3516 * xc**2 + 0.2843 * xc**3 - 0.1036 * xc**4)
    if Q == 0:
        r, k1 = _N5_STD[P]
        k1 *= scale
        yc = np.where(xc < r, k1 / 6 * (xc**3 - 3 * r * xc**2 + r**2 * (3 - r) * xc), k1 * r**3 / 6 * (1 - xc))
        dyc = np.where(xc < r, k1 / 6 * (3 * xc**2 - 6 * r * xc + r**2 * (3 - r)), -k1 * r**3 / 6)
    else:
        r, k1, k21 = _N5_REF[P]
        k1 *= scale
        yc = np.where(xc < r,
                      k1 / 6 * ((xc - r)**3 - k21 * (1 - r)**3 * xc - r**3 * xc + r**3),
                      k1 / 6 * (k21 * (xc - r)**3 - k21 * (1 - r)**3 * xc - r**3 * xc + r**3))
        dyc = np.where(xc < r,
                       k1 / 6 * (3 * (xc - r)**2 - k21 * (1 - r)**3 - r**3),
                       k1 / 6 * (3 * k21 * (xc - r)**2 - k21 * (1 - r)**3 - r**3))
    th = np.arctan(dyc)
    xu, yu = xc - yt * np.sin(th), yc + yt * np.cos(th)
    xl, yl = xc + yt * np.sin(th), yc - yt * np.cos(th)
    x = np.concatenate([xu[::-1], xl[1:]])
    y = np.concatenate([yu[::-1], yl[1:]])
    return Airfoil(f"NACA {code}", x, y, "NACA generator", {"code": code})


def naca(code: str) -> Airfoil:
    c = code.strip().upper().replace("NACA", "").strip()
    return naca5(c) if len(c) == 5 else naca4(c)


# ------------------------------------------------------------------- loading
_NUM = re.compile(r"^\s*([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)[\s,;]+([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)\s*$")


def load_dat(path: str) -> Airfoil:
    """Load Selig or Lednicer format .dat/.txt coordinate files."""
    with open(path, "r", encoding="utf-8", errors="ignore") as fh:
        lines = fh.read().splitlines()
    name = os.path.splitext(os.path.basename(path))[0]
    pts = []
    header = None
    for ln in lines:
        m = _NUM.match(ln)
        if m:
            pts.append((float(m.group(1)), float(m.group(2))))
        elif ln.strip() and header is None and not pts:
            header = ln.strip()
    if len(pts) < 10:
        raise ValueError(f"{os.path.basename(path)}: fewer than 10 coordinate pairs found")
    pts = np.asarray(pts)
    # Lednicer: first row holds point counts (values > 1)
    if pts[0, 0] > 1.5 and pts[0, 1] > 1.5:
        nu, nl = int(pts[0, 0]), int(pts[0, 1])
        up, lo = pts[1:1 + nu], pts[1 + nu:1 + nu + nl]
        x = np.concatenate([up[::-1, 0], lo[1:, 0]])
        y = np.concatenate([up[::-1, 1], lo[1:, 1]])
    else:
        x, y = pts[:, 0], pts[:, 1]
    af = Airfoil(header or name, x, y, f"imported: {os.path.basename(path)}")
    return normalise(af, keep_name=True)


def normalise(af: Airfoil, keep_name=True) -> Airfoil:
    """Scale to unit chord, LE at origin, chord line horizontal, Selig order."""
    x, y = np.asarray(af.x, float), np.asarray(af.y, float)
    # remove consecutive duplicates
    keep = np.r_[True, np.hypot(np.diff(x), np.diff(y)) > 1e-9]
    x, y = x[keep], y[keep]
    i_le = int(np.argmin(x))
    te = 0.5 * np.array([x[0] + x[-1], y[0] + y[-1]])
    le = np.array([x[i_le], y[i_le]])
    d = te - le
    c = np.hypot(*d)
    ang = -np.arctan2(d[1], d[0])
    ca, sa = np.cos(ang), np.sin(ang)
    xr = ((x - le[0]) * ca - (y - le[1]) * sa) / c
    yr = ((x - le[0]) * sa + (y - le[1]) * ca) / c
    # enforce Selig order: first half should be the upper surface
    if np.mean(yr[:i_le + 1]) < np.mean(yr[i_le:]):
        xr, yr = xr[::-1], yr[::-1]
    return Airfoil(af.name, xr, yr, af.source, dict(af.meta))


def repanel(af: Airfoil, n_panels: int = 140) -> tuple[np.ndarray, np.ndarray]:
    """Cosine-clustered re-panelling with a parametric spline.

    Returns closed node arrays (n_panels + 1 points) in Selig order.
    """
    x, y = af.x, af.y
    s = np.r_[0, np.cumsum(np.hypot(np.diff(x), np.diff(y)))]
    s /= s[-1]
    tck, _ = splprep([x, y], u=s, s=0, k=3 if len(x) > 5 else 1)
    # locate LE parameter
    uu = np.linspace(0, 1, 4001)
    xx, _ = splev(uu, tck)
    u_le = uu[int(np.argmin(xx))]
    nh = n_panels // 2
    b = np.linspace(0, np.pi, nh + 1)
    w = 0.5 * (1 - np.cos(b))
    u_up = u_le * w
    u_lo = u_le + (1 - u_le) * w
    u = np.concatenate([u_up, u_lo[1:]])
    xn, yn = splev(u, tck)
    xn, yn = np.asarray(xn), np.asarray(yn)
    # close blunt trailing edges at mid-point so every element is a closed body
    te = 0.5 * np.array([xn[0] + xn[-1], yn[0] + yn[-1]])
    xn[0] = xn[-1] = te[0]
    yn[0] = yn[-1] = te[1]
    return xn, yn


BUILTIN_CODES = ["0012", "2412", "4412", "6412", "6409", "9410"]


def builtin_library() -> list[Airfoil]:
    return [naca4(c) for c in BUILTIN_CODES]
