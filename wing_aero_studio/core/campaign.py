"""Projects, sweep campaigns and exports."""
from __future__ import annotations

import csv
import itertools
import json
import os
import re
import time
import uuid
from dataclasses import dataclass, field

import numpy as np

from .airfoil import Airfoil, builtin_library
from .geometry import WingSpec, build_assembly
from .solver import solve, CaseResult

# --------------------------------------------------------------- parameters
GLOBAL_PARAMS = {
    "velocity": ("Velocity", "m/s"),
    "ground_clearance": ("Ground clearance", "mm"),
    "assembly_angle": ("Assembly rotation", "deg"),
    "ref_chord": ("Reference chord", "mm"),
    "span": ("Span", "m"),
    "rho": ("Air density", "kg/m3"),
    "nu": ("Kinematic viscosity", "m2/s"),
    "panels_per_element": ("Panels per element", ""),
}
ELEMENT_PARAMS = {
    "profile": ("profile", ""),
    "chord": ("chord", "mm"),
    "angle": ("angle", "deg"),
    "gap": ("gap", "mm"),
    "overlap": ("overlap", "mm"),
}


def element_name(i: int) -> str:
    return "Main" if i == 0 else f"Flap {i}"


def param_label(key: str, with_unit=True) -> str:
    if "." in key:
        el, attr = key.split(".")
        lab, unit = ELEMENT_PARAMS[attr]
        lab = f"{element_name(int(el[1:]) - 1)} {lab}"
    else:
        lab, unit = GLOBAL_PARAMS[key]
    return f"{lab} ({unit})" if with_unit and unit else lab


def get_param(spec: WingSpec, key: str):
    if "." in key:
        el, attr = key.split(".")
        return getattr(spec.elements[int(el[1:]) - 1], attr)
    return getattr(spec, key)


def apply_param(spec: WingSpec, key: str, value):
    if "." in key:
        el, attr = key.split(".")
        e = spec.elements[int(el[1:]) - 1]
        setattr(e, attr, str(value) if attr == "profile" else float(value))
    elif key == "panels_per_element":
        spec.panels_per_element = int(round(float(value)))
    else:
        setattr(spec, key, float(value))


def all_param_keys(spec: WingSpec) -> list[str]:
    keys = list(GLOBAL_PARAMS)
    for i in range(len(spec.elements)):
        for a in ELEMENT_PARAMS:
            if i == 0 and a in ("gap", "overlap"):
                continue
            keys.append(f"E{i + 1}.{a}")
    return keys


# --------------------------------------------------------------- sweep text
_NUM = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"


def parse_sweep(value: str, base=None, text=False) -> list:
    """Values of one sweep field.

    5                 single value
    -4, -2, 0         list
    10:20:2.5         start:stop:step (stop included when it falls on a step)
    10:20/5           start:stop with 5 evenly spaced values
    +-3:1  or  ±3:1   baseline -3 to baseline +3 in steps of 1
    +-3/7             baseline -3 to baseline +3, 7 values
    S1223, NACA 6412  profile names
    """
    if text:
        return [p.strip() for p in re.split(r"[;,]", value or "") if p.strip()]
    text = (value or "").strip().replace("±", "+-")
    if not text:
        return []
    m = re.fullmatch(rf"\+-\s*({_NUM})\s*([:/])\s*({_NUM})", text)
    if m:
        if base is None or isinstance(base, str):
            raise ValueError("relative ranges need a numeric baseline")
        d = abs(float(m.group(1)))
        text = f"{base - d}:{base + d}{m.group(2)}{m.group(3)}"
    m = re.fullmatch(rf"\s*({_NUM})\s*:\s*({_NUM})\s*(?:([:/])\s*({_NUM}))?\s*", text)
    if m:
        a, b = float(m.group(1)), float(m.group(2))
        if m.group(3) == "/":
            n = int(float(m.group(4)))
            if n < 1:
                raise ValueError("count must be at least 1")
            if n > 2000:
                raise ValueError("more than 2000 values")
            return [round(float(v), 9) for v in np.linspace(a, b, n)]
        step = float(m.group(4)) if m.group(4) else 1.0
        if step == 0:
            raise ValueError("step cannot be zero")
        step = abs(step) * (1 if b >= a else -1)
        n = int(np.floor((b - a) / step + 1e-9)) + 1
        if n > 2000:
            raise ValueError("more than 2000 values")
        return [round(a + i * step, 9) for i in range(n)]
    out = []
    for p in [p.strip() for p in re.split(r"[;,]", text) if p.strip()]:
        try:
            out.append(float(p))
        except ValueError:
            out.append(p)
    return out


SWEEP_MODES = ("Full factorial", "One at a time", "Random (Latin hypercube)")


# --------------------------------------------------------------- campaign
@dataclass
class CaseDef:
    case_id: str
    params: dict
    spec: dict
    include: bool = True
    envelope_ok: bool = True
    envelope_msgs: list = field(default_factory=list)
    status: str = "Queued"
    result: dict | None = None


@dataclass
class Campaign:
    campaign_id: str
    name: str
    created: str
    baseline: dict
    sweeps: dict
    mode: str = SWEEP_MODES[0]
    cases: list[CaseDef] = field(default_factory=list)
    notes: str = ""
    kind: str = "sweep"          # sweep | baseline | optimizer

    @property
    def n_done(self):
        return sum(1 for c in self.cases if c.result is not None)

    def to_dict(self):
        return {"campaign_id": self.campaign_id, "name": self.name, "created": self.created,
                "baseline": self.baseline, "sweeps": self.sweeps, "mode": self.mode,
                "notes": self.notes, "kind": self.kind, "cases": [c.__dict__ for c in self.cases]}

    @staticmethod
    def from_dict(d):
        c = Campaign(d["campaign_id"], d["name"], d["created"], d["baseline"], d["sweeps"],
                     d.get("mode", SWEEP_MODES[0]), notes=d.get("notes", ""), kind=d.get("kind", "sweep"))
        c.cases = [CaseDef(**cd) for cd in d.get("cases", [])]
        return c


def _lhs(n, k, rng):
    cut = np.linspace(0, 1, n + 1)
    u = rng.random((n, k))
    pts = cut[:n, None] + u * (cut[1] - cut[0])
    for j in range(k):
        pts[:, j] = pts[rng.permutation(n), j]
    return pts


def expand_campaign(name, baseline: WingSpec, sweeps: dict, library: dict,
                    mode=SWEEP_MODES[0], n_samples=50, seed=1) -> Campaign:
    keys, values = [], []
    for k, txt in sweeps.items():
        vals = parse_sweep(txt, None, text=True) if k.endswith(".profile") else parse_sweep(txt, get_param(baseline, k))
        if vals:
            keys.append(k)
            values.append(vals)
    combos: list[dict] = []
    if not keys:
        combos = [{}]
    elif mode == SWEEP_MODES[1]:
        combos = [{}]
        for k, vals in zip(keys, values):
            combos += [{k: v} for v in vals if v != get_param(baseline, k)]
    elif mode == SWEEP_MODES[2]:
        rng = np.random.default_rng(seed)
        u = _lhs(int(n_samples), len(keys), rng)
        for i in range(int(n_samples)):
            c = {}
            for j, (k, vals) in enumerate(zip(keys, values)):
                if isinstance(vals[0], str) or len(vals) == 1:
                    c[k] = vals[min(int(u[i, j] * len(vals)), len(vals) - 1)]
                else:
                    lo, hi = min(vals), max(vals)
                    c[k] = round(float(lo + u[i, j] * (hi - lo)), 4)
            combos.append(c)
    else:
        n = int(np.prod([len(v) for v in values]))
        if n > 20000:
            raise ValueError(f"{n:,} combinations. Reduce the sweep to 20,000 or fewer.")
        combos = [dict(zip(keys, c)) for c in itertools.product(*values)]

    camp = Campaign(uuid.uuid4().hex[:8], name, time.strftime("%Y-%m-%d %H:%M"),
                    baseline.to_dict(), dict(sweeps), mode)
    for i, params in enumerate(combos, 1):
        spec = baseline.copy()
        for k, v in params.items():
            apply_param(spec, k, v)
        cd = CaseDef(f"C{i:04d}", params, spec.to_dict())
        try:
            asm = build_assembly(spec, library, n_panels=60)
            cd.envelope_ok, cd.envelope_msgs = asm.envelope_ok, asm.envelope_msgs
        except Exception as exc:
            cd.envelope_ok, cd.envelope_msgs = False, [str(exc)]
        cd.include = cd.envelope_ok
        camp.cases.append(cd)
    return camp


def run_case(case: CaseDef, library: dict) -> tuple[CaseResult, object]:
    spec = WingSpec.from_dict(case.spec)
    asm = build_assembly(spec, library)
    return solve(asm, spec), asm


# --------------------------------------------------------------- project
PROJECT_EXT = ".waproj"


@dataclass
class Project:
    name: str = "Untitled"
    path: str | None = None
    baseline: WingSpec = field(default_factory=WingSpec)
    profiles: dict = field(default_factory=dict)        # name -> Airfoil (imported / database)
    campaigns: dict = field(default_factory=dict)       # id -> Campaign
    optimizations: list = field(default_factory=list)   # stored optimizer reports
    created: str = field(default_factory=lambda: time.strftime("%Y-%m-%d %H:%M"))
    notes: str = ""

    def library(self) -> dict:
        lib = {a.name: a for a in builtin_library()}
        lib.update(self.profiles)
        return lib

    def to_dict(self):
        return {"format": "wing-aero-studio-project", "version": 2, "name": self.name,
                "created": self.created, "notes": self.notes, "baseline": self.baseline.to_dict(),
                "profiles": {k: a.to_dict() for k, a in self.profiles.items()},
                "campaigns": [c.to_dict() for c in self.campaigns.values()],
                "optimizations": self.optimizations}

    @staticmethod
    def from_dict(d, path=None):
        p = Project(d.get("name", "Untitled"), path, WingSpec.from_dict(d["baseline"]),
                    {k: Airfoil.from_dict(a) for k, a in d.get("profiles", {}).items()},
                    {}, d.get("optimizations", []), d.get("created", ""), d.get("notes", ""))
        for c in d.get("campaigns", []):
            cc = Campaign.from_dict(c)
            p.campaigns[cc.campaign_id] = cc
        return p

    def save(self, path=None):
        path = path or self.path
        if not path.lower().endswith(PROJECT_EXT):
            path += PROJECT_EXT
        tmp = path + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(self.to_dict(), fh, default=_json_default)
        os.replace(tmp, path)
        self.path = path
        self.name = os.path.splitext(os.path.basename(path))[0]

    @staticmethod
    def load(path):
        with open(path) as fh:
            d = json.load(fh)
        if d.get("format") != "wing-aero-studio-project":
            raise ValueError("This file is not a Wing Aero Studio project.")
        p = Project.from_dict(d, path)
        p.name = os.path.splitext(os.path.basename(path))[0]
        return p


def _json_default(o):
    if isinstance(o, np.floating):
        return float(o)
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.bool_):
        return bool(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    raise TypeError(type(o))


# --------------------------------------------------------------- exports
CSV_NAMES = {"CL": "CL", "CD": "CD", "CM": "CM", "Downforce_N_per_m": "Downforce (N/m)",
             "Drag_N_per_m": "Drag (N/m)", "L_over_D": "Downforce/drag", "Cp_min": "Cp min",
             "Vmax": "Peak surface speed (m/s)", "status": "Status", "solve_time": "Solve time (s)",
             "n_panels": "Panels", "Re": "Reynolds number", "coupled": "Coupling converged",
             "iterations": "Coupling iterations"}


def export_csv(camp: Campaign, path: str):
    rows, keys = [], []
    for c in camp.cases:
        if c.result is None:
            continue
        r = {"Case": c.case_id}
        r.update({param_label(k): v for k, v in c.params.items()})
        r.update({CSV_NAMES.get(k, k.replace("_CL", " CL").replace("_CDv", " CD").replace("_sep", " separated")): v
                  for k, v in c.result.items() if k != "warnings"})
        r["Notes"] = " ".join(c.result.get("warnings", []))
        for k in r:
            if k not in keys:
                keys.append(k)
        rows.append(r)
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def export_geometry(asm, path: str):
    """TXT/CSV point cloud, DXF polylines or one Selig .dat per element."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".dxf":
        _export_dxf(asm, path)
    elif ext == ".dat":
        stem = os.path.splitext(path)[0]
        for g in asm.elements:
            with open(f"{stem} {g.name}.dat", "w") as fh:
                fh.write(f"{g.name} (mm, ground frame)\n")
                for x, y in zip(g.x, g.y):
                    fh.write(f"{x:12.5f} {y:12.5f}\n")
    else:
        sep = "," if ext == ".csv" else "\t"
        with open(path, "w") as fh:
            fh.write(sep.join(["Element", "x (mm)", "y (mm)", "z (mm)"]) + "\n")
            for g in asm.elements:
                for x, y in zip(g.x, g.y):
                    fh.write(sep.join([g.name, f"{x:.5f}", f"{y:.5f}", "0"]) + "\n")


def _export_dxf(asm, path):
    out = ["0", "SECTION", "2", "ENTITIES"]
    for g in asm.elements:
        out += ["0", "LWPOLYLINE", "8", g.name.replace(" ", "_"), "90", str(len(g.x)), "70", "1"]
        for x, y in zip(g.x, g.y):
            out += ["10", f"{x:.5f}", "20", f"{y:.5f}"]
    out += ["0", "LINE", "8", "GROUND", "10", "-100", "20", "0", "11", f"{asm.bbox[1] + 100:.1f}", "21", "0"]
    out += ["0", "ENDSEC", "0", "EOF"]
    with open(path, "w") as fh:
        fh.write("\n".join(out) + "\n")
