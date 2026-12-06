"""Multi-element wing assembly in the ground frame.

Frame: x downstream, y up, ground at y = 0, all lengths in mm.
Elements are inverted (suction side facing the ground). A positive element
angle raises the trailing edge, i.e. increases downforce loading.

Placement
  * main element: leading edge at x = 0, lowest point at the ground clearance
  * flap k: leading edge placed relative to the trailing edge of element k-1
        x_LE = x_TE(k-1) - overlap
        y_LE = y_TE(k-1) + gap
  * the whole assembly is finally rotated by `assembly_angle` about the main
    element leading edge, then lifted so the lowest point of the main element
    sits at the requested ground clearance.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field, asdict

import numpy as np

from .airfoil import Airfoil, repanel


@dataclass
class ElementSpec:
    profile: str
    chord: float          # mm
    angle: float          # deg, positive = TE up = more downforce
    gap: float = 0.0      # mm (ignored for main element)
    overlap: float = 0.0  # mm (ignored for main element)


@dataclass
class WingSpec:
    name: str = "Front wing baseline"
    position: str = "front"
    velocity: float = 15.0           # m/s
    ground_clearance: float = 60.0   # mm, lowest point of main element
    ref_chord: float = 360.0         # mm, reference length for coefficients
    assembly_angle: float = 0.0      # deg, whole-wing rotation
    span: float = 1.0                # m, for 3D force estimate (2D x span)
    rho: float = 1.225
    nu: float = 1.48e-5
    envelope_w: float = 600.0        # mm
    envelope_h: float = 320.0        # mm
    envelope_y0: float = -30.0       # mm, envelope bottom relative to main lowest point
    panels_per_element: int = 140
    vi_iterations: int = 14
    sep_fraction: float = 0.20
    elements: list[ElementSpec] = field(default_factory=list)

    def to_dict(self):
        d = asdict(self)
        return d

    @staticmethod
    def from_dict(d: dict) -> "WingSpec":
        d = dict(d)
        els = [ElementSpec(**e) for e in d.pop("elements", [])]
        known = {k: v for k, v in d.items() if k in WingSpec.__dataclass_fields__}
        w = WingSpec(**known)
        w.elements = els
        return w

    def copy(self) -> "WingSpec":
        return copy.deepcopy(self)


def default_front_wing() -> WingSpec:
    return WingSpec(ground_clearance=75.0, elements=[
        ElementSpec("NACA 6412", 350.0, -4.0),
        ElementSpec("NACA 6412", 140.0, 9.0, gap=12.0, overlap=8.0),
        ElementSpec("NACA 6412", 95.0, 24.0, gap=10.0, overlap=6.0),
    ])


def _rot(x, y, ang_deg, ox=0.0, oy=0.0):
    a = np.radians(ang_deg)
    ca, sa = np.cos(a), np.sin(a)
    xr = ox + (x - ox) * ca - (y - oy) * sa
    yr = oy + (x - ox) * sa + (y - oy) * ca
    return xr, yr


@dataclass
class ElementGeom:
    name: str
    x: np.ndarray   # nodes, mm, clockwise (TE -> lower(pressure) ... ) closed
    y: np.ndarray
    le: tuple
    te: tuple
    chord: float


@dataclass
class Assembly:
    elements: list[ElementGeom]
    bbox: tuple        # xmin, xmax, ymin, ymax (mm)
    envelope: tuple    # x0, x1, y0, y1 (mm)
    envelope_ok: bool
    envelope_msgs: list[str]
    intersect: bool


def build_assembly(spec: WingSpec, library: dict[str, Airfoil], n_panels=None) -> Assembly:
    n_panels = n_panels or spec.panels_per_element
    geoms: list[ElementGeom] = []
    prev_te = None
    for k, el in enumerate(spec.elements):
        if el.profile not in library:
            raise KeyError(f"Profile '{el.profile}' is not in the library")
        xn, yn = repanel(library[el.profile], n_panels)
        # invert (suction side to ground) and scale
        x = xn * el.chord
        y = -yn * el.chord
        # rotate about LE: positive angle raises TE
        x, y = _rot(x, y, el.angle)
        if k == 0:
            dx, dy = 0.0, 0.0
        else:
            dx = prev_te[0] - el.overlap
            dy = prev_te[1] + el.gap
        x, y = x + dx, y + dy
        te = (0.5 * (x[0] + x[-1]), 0.5 * (y[0] + y[-1]))
        geoms.append(ElementGeom(f"Flap {k}" if k else "Main", x, y, (dx, dy), te, el.chord))
        prev_te = te

    # assembly rotation about main LE
    for g in geoms:
        g.x, g.y = _rot(g.x, g.y, spec.assembly_angle)
        g.le = tuple(_rot(np.array(g.le[0]), np.array(g.le[1]), spec.assembly_angle))
        g.te = tuple(_rot(np.array(g.te[0]), np.array(g.te[1]), spec.assembly_angle))

    # translate: main LE x -> 0 ; main lowest point -> ground clearance
    main = geoms[0]
    sx = -float(np.min(main.x))
    sy = spec.ground_clearance - float(np.min(main.y))
    for g in geoms:
        g.x = g.x + sx
        g.y = g.y + sy
        g.le = (float(g.le[0]) + sx, float(g.le[1]) + sy)
        g.te = (float(g.te[0]) + sx, float(g.te[1]) + sy)
        # Selig order after the y-flip runs TE -> pressure side -> LE -> suction side,
        # which is clockwise in the ground frame. Keep as is.

    allx = np.concatenate([g.x for g in geoms])
    ally = np.concatenate([g.y for g in geoms])
    bbox = (float(allx.min()), float(allx.max()), float(ally.min()), float(ally.max()))
    x0 = 0.0
    y0 = spec.ground_clearance + spec.envelope_y0
    env = (x0, x0 + spec.envelope_w, y0, y0 + spec.envelope_h)
    msgs = []
    if bbox[1] > env[1] + 1e-6:
        msgs.append(f"X max exceeded by {bbox[1] - env[1]:.2f} mm")
    if bbox[3] > env[3] + 1e-6:
        msgs.append(f"Y max exceeded by {bbox[3] - env[3]:.2f} mm")
    if bbox[2] < env[2] - 1e-6:
        msgs.append(f"Y min exceeded by {env[2] - bbox[2]:.2f} mm")
    if bbox[2] <= 0:
        msgs.append("Geometry touches or penetrates the ground")
    inter = elements_intersect(geoms)
    if inter:
        msgs.append("Elements intersect (gap/overlap too small)")
    return Assembly(geoms, bbox, env, not msgs, msgs, inter)


def elements_intersect(geoms: list[ElementGeom]) -> bool:
    from matplotlib.path import Path
    for i in range(len(geoms)):
        pi = Path(np.c_[geoms[i].x, geoms[i].y])
        for j in range(len(geoms)):
            if i == j:
                continue
            pts = np.c_[geoms[j].x, geoms[j].y]
            if pi.contains_points(pts, radius=-1e-6).any():
                return True
    return False
