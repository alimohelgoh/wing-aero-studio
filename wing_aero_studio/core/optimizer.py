"""Airfoil, gap and overlap optimisation.

Stage 1  Screening. For every element selected for optimisation (in order, main first)
         each candidate profile from the database replaces that element's profile. The
         candidate is evaluated at the current angle and at +/- the angle window, and keeps
         its best score. Candidates are ranked and the best is carried into the next element.
Stage 2  Refinement. The best combinations are refined by optimising every flap's angle,
         gap and overlap together (bounded Nelder-Mead) at the final panel density.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field, asdict

import numpy as np
from scipy.optimize import minimize

from .geometry import WingSpec, build_assembly
from .solver import solve

OBJECTIVES = ("Maximum downforce", "Maximum efficiency (downforce/drag)",
              "Maximum downforce within drag limit", "Minimum drag at target downforce")


@dataclass
class OptimizerConfig:
    elements: list = field(default_factory=lambda: [0])
    objective: str = OBJECTIVES[0]
    drag_limit: float = 20.0          # N/m
    target_downforce: float = 500.0   # N/m
    tc_min: float = 0.06
    tc_max: float = 0.20
    camber_min: float = 0.0
    camber_max: float = 0.15
    allow_separated: bool = False
    angle_window: float = 3.0         # deg, screening
    screen_panels: int = 70
    final_panels: int = 140
    top_n: int = 5
    refine: bool = True
    gap_range: tuple = (4.0, 25.0)
    overlap_range: tuple = (-5.0, 30.0)
    angle_range: float = 8.0          # +/- deg around current flap angle in refinement
    max_candidates: int = 0           # 0 = no limit
    sources: list | None = None       # database sources to use, None = all


def score(res, asm, cfg: OptimizerConfig) -> float:
    """Higher is better. -inf for rejected designs."""
    if not asm.envelope_ok:
        return -np.inf
    if res.status == "Separated" and not cfg.allow_separated:
        return -np.inf
    df, dr = res.downforce, max(res.drag, 1e-6)
    if cfg.objective == OBJECTIVES[1]:
        s = df / dr
    elif cfg.objective == OBJECTIVES[2]:
        s = df - 50.0 * max(0.0, dr - cfg.drag_limit)
    elif cfg.objective == OBJECTIVES[3]:
        s = -dr - 0.2 * max(0.0, cfg.target_downforce - df)
    else:
        s = df
    if res.status == "Separated":
        s -= abs(s) * 0.25
    return float(s)


def evaluate(spec: WingSpec, lib: dict, cfg, panels):
    s = spec.copy()
    s.panels_per_element = panels
    try:
        asm = build_assembly(s, lib)
        if asm.intersect:
            return -np.inf, None, asm
        res = solve(asm, s)
        return score(res, asm, cfg), res, asm
    except Exception:
        return -np.inf, None, None


@dataclass
class Candidate:
    element: int
    profile: str
    tc: float
    camber: float
    angle: float
    score: float
    downforce: float
    drag: float
    status: str


def run(baseline: WingSpec, base_lib: dict, db, cfg: OptimizerConfig,
        progress=lambda *a: None, cancelled=lambda: False, log=lambda s: None):
    t0 = time.perf_counter()
    lib = dict(base_lib)
    best = baseline.copy()
    names = db.filter(cfg.tc_min, cfg.tc_max, cfg.camber_min, cfg.camber_max,
                      sources=set(cfg.sources) if cfg.sources else None)
    if cfg.max_candidates and len(names) > cfg.max_candidates:
        idx = np.linspace(0, len(names) - 1, cfg.max_candidates).astype(int)
        names = [names[i] for i in idx]
    if not names:
        raise ValueError("No database airfoils match the thickness and camber limits.")
    log(f"{len(names)} candidate airfoils after filtering")
    screening = {}
    shortlists = {}
    for el in cfg.elements:
        a0 = best.elements[el].angle
        cands: list[Candidate] = []
        angles = [a0] if cfg.angle_window <= 0 else [a0 - cfg.angle_window, a0, a0 + cfg.angle_window]
        for i, n in enumerate(names):
            if cancelled():
                return None
            try:
                lib[n] = db.get(n)
            except Exception:
                continue
            top = None
            for a in angles:
                s = best.copy()
                s.elements[el].profile = n
                s.elements[el].angle = a
                sc, res, _ = evaluate(s, lib, cfg, cfg.screen_panels)
                if res is not None and (top is None or sc > top.score):
                    d = db.index[n]
                    top = Candidate(el, n, d["tc"], d["camber"], a, sc, res.downforce, res.drag, res.status)
            if top is not None:
                cands.append(top)
            progress(f"Screening {('main element' if el == 0 else f'flap {el}')} profiles",
                     i + 1, len(names))
        cands.sort(key=lambda c: c.score, reverse=True)
        valid = [c for c in cands if np.isfinite(c.score)]
        screening[el] = [asdict(c) for c in cands[:200]]
        if not valid:
            log(f"Element {el}: no valid candidate, keeping {best.elements[el].profile}")
            continue
        shortlists[el] = valid[:cfg.top_n]
        best.elements[el].profile = valid[0].profile
        best.elements[el].angle = valid[0].angle
        log(f"Element {el}: best {valid[0].profile} at {valid[0].angle:.1f} deg, "
            f"{valid[0].downforce:.1f} N/m")

    # ---------------------------------------------------------- refinement
    designs = []
    last = cfg.elements[-1]
    starts = []
    for c in shortlists.get(last, []):
        s = best.copy()
        s.elements[last].profile = c.profile
        s.elements[last].angle = c.angle
        starts.append(s)
    if not starts:
        starts = [best]
    for k, s0 in enumerate(starts):
        if cancelled():
            return None
        spec = _refine(s0, lib, cfg, progress, k, len(starts), cancelled) if cfg.refine else s0
        sc, res, asm = evaluate(spec, lib, cfg, cfg.final_panels)
        if res is None:
            continue
        designs.append({"spec": spec.to_dict(), "score": sc, "downforce": res.downforce,
                        "drag": res.drag, "efficiency": res.efficiency, "status": res.status,
                        "envelope_ok": asm.envelope_ok,
                        "profiles": [e.profile for e in spec.elements],
                        "angles": [e.angle for e in spec.elements],
                        "gaps": [e.gap for e in spec.elements],
                        "overlaps": [e.overlap for e in spec.elements]})
    designs.sort(key=lambda d: d["score"], reverse=True)
    used = {n for d in designs for n in d["profiles"]}
    return {"config": asdict(cfg), "designs": designs, "screening": screening,
            "used_profiles": sorted(used), "elapsed": time.perf_counter() - t0,
            "n_candidates": len(names), "created": time.strftime("%Y-%m-%d %H:%M")}


def _refine(spec: WingSpec, lib, cfg, progress, k, n, cancelled):
    flaps = list(range(1, len(spec.elements)))
    if not flaps:
        return spec
    x0, lo, hi = [], [], []
    for f in flaps:
        e = spec.elements[f]
        x0 += [e.angle, e.gap, e.overlap]
        lo += [e.angle - cfg.angle_range, cfg.gap_range[0], cfg.overlap_range[0]]
        hi += [e.angle + cfg.angle_range, cfg.gap_range[1], cfg.overlap_range[1]]
    x0 = np.clip(x0, lo, hi)
    lo, hi = np.array(lo), np.array(hi)
    count = [0]
    budget = 40 + 25 * len(x0)

    def make(x):
        s = spec.copy()
        for j, f in enumerate(flaps):
            a, g, o = (float(v) for v in x[3 * j:3 * j + 3])
            s.elements[f].angle, s.elements[f].gap, s.elements[f].overlap = a, g, o
        return s

    def f(x):
        if cancelled():
            raise StopIteration
        count[0] += 1
        progress(f"Refining gap, overlap and angle, design {k + 1} of {n}", min(count[0], budget), budget)
        xc = np.clip(x, lo, hi)
        pen = float(np.sum((x - xc) ** 2)) * 10.0
        sc, _, _ = evaluate(make(xc), lib, cfg, cfg.screen_panels + 20)
        return 1e6 if not np.isfinite(sc) else -sc + pen

    step = np.array([2.0, 2.0, 3.0] * len(flaps))
    simplex = np.vstack([x0] + [x0 + np.eye(len(x0))[i] * step[i] for i in range(len(x0))])
    try:
        r = minimize(f, x0, method="Nelder-Mead",
                     options={"maxfev": budget, "initial_simplex": simplex, "xatol": 0.05, "fatol": 0.05})
        x = np.clip(r.x, lo, hi) if r.fun < f(x0) else x0
    except StopIteration:
        x = x0
    return make(np.round(x, 2))
