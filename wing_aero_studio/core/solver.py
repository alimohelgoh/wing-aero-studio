"""Multi-element ground-effect panel solver with integral boundary layer.

Inviscid part
    Hess-Smith method: constant-strength source on every panel plus one
    uniform vortex strength per element, with one Kutta condition per element.
    The moving ground is represented exactly with the method of images.

Viscous part (per element surface, from the stagnation point)
    Thwaites laminar -> Michel transition -> Head turbulent, Ludwieg-Tillmann
    skin friction, Squire-Young profile drag. Separation flags from Thwaites
    (lambda < -0.09, assumed to trip a bubble) and Head (H > 2.4).

This is a fast screening model for ranking configurations. It does not resolve
confluent boundary layers, separated flow or 3D effects. Use it to narrow a
design space, then confirm the shortlisted cases with CFD.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np

from .geometry import Assembly, WingSpec

TWO_PI = 2.0 * np.pi
SEPARATED_FRACTION = 0.20   # separated share of a surface that marks a case as "Separated"


# ------------------------------------------------------------------ kernels
def _panel_influence(px, py, x1, y1, x2, y2, self_idx=None):
    """Velocity at points (px, py) [M] from unit source and unit vortex on panels [N].

    Returns us, vs, uv, vv arrays of shape (M, N) in the global frame.
    """
    dx = x2 - x1
    dy = y2 - y1
    L = np.hypot(dx, dy)
    ct, st = dx / L, dy / L
    rx = px[:, None] - x1[None, :]
    ry = py[:, None] - y1[None, :]
    xl = rx * ct[None, :] + ry * st[None, :]
    yl = -rx * st[None, :] + ry * ct[None, :]
    r1 = np.hypot(xl, yl)
    r2 = np.hypot(xl - L[None, :], yl)
    th1 = np.arctan2(yl, xl)
    th2 = np.arctan2(yl, xl - L[None, :])
    beta = th2 - th1
    # keep beta in (-pi, pi]
    beta = np.where(beta > np.pi, beta - TWO_PI, beta)
    beta = np.where(beta <= -np.pi, beta + TWO_PI, beta)
    lnr = np.log(np.maximum(r1, 1e-12) / np.maximum(r2, 1e-12))
    if self_idx is not None:
        i = np.arange(len(px))
        beta[i, self_idx] = np.pi
        lnr[i, self_idx] = 0.0
    us_l = lnr / TWO_PI
    vs_l = beta / TWO_PI
    uv_l = beta / TWO_PI
    vv_l = -lnr / TWO_PI
    us = us_l * ct[None, :] - vs_l * st[None, :]
    vs = us_l * st[None, :] + vs_l * ct[None, :]
    uv = uv_l * ct[None, :] - vv_l * st[None, :]
    vv = uv_l * st[None, :] + vv_l * ct[None, :]
    return us, vs, uv, vv


def _influence_with_ground(px, py, x1, y1, x2, y2, self_idx=None, ground=True):
    us, vs, uv, vv = _panel_influence(px, py, x1, y1, x2, y2, self_idx)
    if ground:
        # V_image(P) = R * V_orig(R P),  R = diag(1, -1)
        a, b, c, d = _panel_influence(px, -py, x1, y1, x2, y2, None)
        us = us + a
        vs = vs - b
        uv = uv + c
        vv = vv - d
    return us, vs, uv, vv


# ------------------------------------------------------------------ results
@dataclass
class SurfaceBL:
    s: np.ndarray
    x: np.ndarray
    ue: np.ndarray
    theta: np.ndarray
    H: np.ndarray
    cf: np.ndarray
    x_tr: float | None
    x_sep: float | None
    laminar_sep: bool
    sep_fraction: float


@dataclass
class ElementResult:
    name: str
    cl: float
    cd_p: float              # pressure drag (inviscid, should be ~0 overall)
    cd_v: float              # profile drag from Squire-Young
    cm: float
    xc: np.ndarray           # control points (mm)
    yc: np.ndarray
    cp: np.ndarray
    s_frac: np.ndarray       # surface coordinate, 0..1 along the element
    chord: float
    upper: SurfaceBL | None = None
    lower: SurfaceBL | None = None

    @property
    def sep_max(self) -> float:
        return max([sb.sep_fraction for sb in (self.upper, self.lower) if sb is not None] or [0.0])

    @property
    def separated(self) -> bool:
        return any(sb is not None and sb.x_sep is not None for sb in (self.upper, self.lower))


@dataclass
class CaseResult:
    cl: float
    cd: float
    cm: float
    downforce: float      # N per metre span (2D)
    drag: float           # N per metre span
    efficiency: float
    cp_min: float
    vmax: float           # m/s, peak surface speed
    elements: list[ElementResult]
    status: str           # "Attached" | "Separation predicted" | "Failed"
    warnings: list[str]
    solve_time: float
    n_panels: int
    re: float
    coupled: bool = True
    iterations: int = 1
    history: list = field(default_factory=list)
    # field data for contours are computed on demand
    _sol: dict = field(default_factory=dict, repr=False)

    def summary(self) -> dict:
        d = {"CL": self.cl, "CD": self.cd, "CM": self.cm, "Downforce_N_per_m": self.downforce,
             "Drag_N_per_m": self.drag, "L_over_D": self.efficiency, "Cp_min": self.cp_min,
             "Vmax": self.vmax, "status": self.status, "warnings": self.warnings,
             "solve_time": self.solve_time, "n_panels": self.n_panels, "Re": self.re,
             "coupled": self.coupled, "iterations": self.iterations}
        for e in self.elements:
            d[f"{e.name}_CL"] = e.cl
            d[f"{e.name}_CDv"] = e.cd_v
            d[f"{e.name}_sep"] = e.separated
        return d


# ------------------------------------------------------------------ solver
def solve(asm: Assembly, spec: WingSpec, ground=True, viscous=True) -> CaseResult:
    t0 = time.perf_counter()
    V = spec.velocity
    c_ref = spec.ref_chord / 1000.0
    # global node arrays (metres)
    X1, Y1, X2, Y2, owner = [], [], [], [], []
    for k, g in enumerate(asm.elements):
        x = g.x / 1000.0
        y = g.y / 1000.0
        X1.append(x[:-1]); Y1.append(y[:-1]); X2.append(x[1:]); Y2.append(y[1:])
        owner.append(np.full(len(x) - 1, k))
    x1 = np.concatenate(X1); y1 = np.concatenate(Y1)
    x2 = np.concatenate(X2); y2 = np.concatenate(Y2)
    owner = np.concatenate(owner)
    N = len(x1)
    ne = len(asm.elements)
    xc = 0.5 * (x1 + x2)
    yc = 0.5 * (y1 + y2)
    L = np.hypot(x2 - x1, y2 - y1)
    tx = (x2 - x1) / L
    ty = (y2 - y1) / L
    nx, ny = -ty, tx          # left normal = outward for clockwise bodies

    us, vs, uv, vv = _influence_with_ground(xc, yc, x1, y1, x2, y2, np.arange(N), ground)
    An_s = us * nx[:, None] + vs * ny[:, None]
    At_s = us * tx[:, None] + vs * ty[:, None]
    An_v = np.zeros((N, ne))
    At_v = np.zeros((N, ne))
    for k in range(ne):
        m = owner == k
        An_v[:, k] = (uv[:, m] * nx[:, None] + vv[:, m] * ny[:, None]).sum(1)
        At_v[:, k] = (uv[:, m] * tx[:, None] + vv[:, m] * ty[:, None]).sum(1)

    A = np.zeros((N + ne, N + ne))
    rhs = np.zeros(N + ne)
    A[:N, :N] = An_s
    A[:N, N:] = An_v
    rhs[:N] = -(V * nx)
    first = np.array([np.where(owner == k)[0][0] for k in range(ne)])
    last = np.array([np.where(owner == k)[0][-1] for k in range(ne)])
    for k in range(ne):
        i, j = first[k], last[k]
        A[N + k, :N] = At_s[i] + At_s[j]
        A[N + k, N:] = At_v[i] + At_v[j]
        rhs[N + k] = -(V * tx[i] + V * tx[j])
    lu = __import__("scipy.linalg", fromlist=["lu_factor"])
    fac = lu.lu_factor(A)
    rhs0 = rhs.copy()
    vn = np.zeros(N)
    re = V * c_ref / spec.nu
    n_iter = spec_iters = getattr(spec, "vi_iterations", 14) if viscous else 1
    history = []
    bl = [None] * ne
    converged = not viscous
    relax = 0.5
    for it in range(max(n_iter, 1)):
        rhs = rhs0.copy()
        rhs[:N] += vn
        sol = lu.lu_solve(fac, rhs)
        sigma, gam = sol[:N], sol[N:]
        vt = At_s @ sigma + At_v @ gam + V * tx
        cp = 1.0 - (vt / V) ** 2
        cl_it = float(-(cp * ny * L).sum() / c_ref)
        history.append(cl_it)
        if not viscous:
            break
        vn_new = np.zeros(N)
        for k in range(ne):
            m = owner == k
            try:
                bl[k] = _element_bl(vt[m], L[m], xc[m] * 1000.0, V, spec.nu,
                                    asm.elements[k].chord / 1000.0, c_ref)
                vn_new[m] = bl[k][3]
            except Exception as exc:          # pragma: no cover - robustness
                bl[k] = exc
        # limit blowing to keep the coupling stable in separated regions
        vn_new = np.clip(vn_new, -0.15 * V, 0.15 * V)
        if it >= 2 and abs(history[-1] - history[-2]) <= 0.002 * abs(history[-1]) + 1e-3:
            converged = True
            break
        vn = (1 - relax) * vn + relax * vn_new

    q = 0.5 * spec.rho * V**2
    # forces per unit span, nondimensional by q * c_ref
    fx = -(cp * nx * L) / c_ref
    fy = -(cp * ny * L) / c_ref
    xm = asm.elements[0].x.min() / 1000.0 + 0.25 * c_ref
    ym = asm.elements[0].y.min() / 1000.0
    mz = -((xc - xm) * fy - (yc - ym) * fx) / c_ref   # nose-up positive

    elements = []
    warnings = list(asm.envelope_msgs)
    any_sep = False
    for k, g in enumerate(asm.elements):
        m = owner == k
        cl_k = float(fy[m].sum())
        cdp_k = float(fx[m].sum())
        cm_k = float(mz[m].sum())
        Lk = L[m]
        s = np.cumsum(Lk) - 0.5 * Lk
        er = ElementResult(g.name, cl_k, cdp_k, 0.0, cm_k, xc[m] * 1000, yc[m] * 1000,
                           cp[m], s / Lk.sum(), g.chord)
        if viscous:
            if isinstance(bl[k], Exception):
                warnings.append(f"{g.name}: boundary layer failed ({bl[k]})")
            elif bl[k] is not None:
                er.upper, er.lower, er.cd_v = bl[k][0], bl[k][1], bl[k][2]
                if er.separated:
                    any_sep = True
        elements.append(er)

    cl = sum(e.cl for e in elements)
    cd = sum(e.cd_v for e in elements)
    cm = sum(e.cm for e in elements)
    df = -cl * q * c_ref
    dr = cd * q * c_ref
    sep_lim = getattr(spec, "sep_fraction", SEPARATED_FRACTION)
    sep_worst = max([e.sep_max for e in elements] or [0.0])
    if sep_worst >= sep_lim:
        status = "Separated"
        seps = [f"{e.name} {e.sep_max * 100:.0f}%" for e in elements if e.sep_max >= sep_lim]
        warnings.append("Separated flow on " + ", ".join(seps) + " of the surface. Loads are optimistic.")
    elif any_sep:
        status = "Partly separated"
    else:
        status = "Attached"
    if viscous and not converged:
        warnings.append(f"Viscous coupling did not converge in {len(history)} iterations.")
    res = CaseResult(cl, cd, cm, df, dr, (df / dr) if dr > 0 else float("nan"),
                     float(cp.min()), float(np.abs(vt).max()), elements, status, warnings,
                     time.perf_counter() - t0, N, re, converged, len(history), history)
    res._sol = {"vn": vn, "x1": x1, "y1": y1, "x2": x2, "y2": y2, "sigma": sigma, "gam": gam,
                "owner": owner, "V": V, "ground": ground}
    return res


# ------------------------------------------------------------ velocity field
def velocity_field(res: CaseResult, asm: Assembly, xlim, ylim, nx=220, ny=120):
    """Return X, Y (mm), U, V (m/s) on a grid; points inside bodies are masked."""
    from matplotlib.path import Path
    s = res._sol
    xs = np.linspace(xlim[0], xlim[1], nx)
    ys = np.linspace(ylim[0], ylim[1], ny)
    X, Y = np.meshgrid(xs, ys)
    px, py = X.ravel() / 1000.0, Y.ravel() / 1000.0
    U = np.full(px.shape, s["V"])
    W = np.zeros(px.shape)
    chunk = 4000
    owner = s["owner"]
    gam_p = s["gam"][owner]
    for a in range(0, len(px), chunk):
        sl = slice(a, a + chunk)
        us, vs, uv, vv = _influence_with_ground(px[sl], py[sl], s["x1"], s["y1"], s["x2"], s["y2"],
                                                None, s["ground"])
        U[sl] += us @ s["sigma"] + uv @ gam_p
        W[sl] += vs @ s["sigma"] + vv @ gam_p
    mask = np.zeros(px.shape, bool)
    for g in asm.elements:
        mask |= Path(np.c_[g.x, g.y]).contains_points(np.c_[X.ravel(), Y.ravel()], radius=max(2.0, 0.008 * g.chord))
    mask |= Y.ravel() < 0
    U = np.ma.array(U.reshape(X.shape), mask=mask.reshape(X.shape))
    W = np.ma.array(W.reshape(X.shape), mask=mask.reshape(X.shape))
    return X, Y, U, W


# --------------------------------------------------------- boundary layer
def _element_bl(vt, L, xc, Vinf, nu, chord, c_ref):
    """Integral BL on both sides of one element.

    Returns (side_a, side_b, cd_v, vn) where vn is the transpiration (blowing)
    velocity per panel, d(Ue * delta*)/d(xi), used for viscous-inviscid coupling.
    """
    n = len(vt)
    sgn = np.sign(vt)
    idx = np.where(np.diff(sgn) != 0)[0]
    if len(idx) == 0:
        i_st = int(np.argmin(np.abs(vt)))
    else:
        i_st = int(idx[np.argmin(xc[idx])])
    s = np.cumsum(L) - 0.5 * L
    vn = np.zeros(n)
    sides = []
    for rng in (np.arange(i_st, -1, -1), np.arange(i_st + 1, n)):
        if len(rng) < 3:
            sides.append(None)
            continue
        ss = np.abs(s[rng] - (s[i_st] + 0.5 * L[i_st]))
        ue = np.abs(vt[rng])
        keep = ss <= 0.98 * ss[-1]
        if keep.sum() < 3:
            sides.append(None)
            continue
        ue_k = np.convolve(np.r_[ue[0], ue[keep], ue[keep][-1]], np.ones(3) / 3, mode="valid")
        sb = _march(ss[keep], ue_k, xc[rng][keep], Vinf, nu, chord)
        sides.append(sb)
        dstar = np.interp(ss, ss[keep], sb.H * sb.theta)
        ue_full = np.abs(vt[rng]).copy()
        ue_full[keep] = ue_k
        ue_full[~keep] = ue_k[-1]      # ignore the artificial TE stagnation
        m = ue_full * dstar
        vn[rng] = np.gradient(m, ss)
    a, b = sides
    cd = 0.0
    for sb in (a, b):
        if sb is not None:
            th, H, ue = sb.theta[-1], sb.H[-1], sb.ue[-1]
            Hs = min(H, 2.5)
            cdi = 2.0 * th * (ue / Vinf) ** ((Hs + 5.0) / 2.0) / c_ref
            if sb.x_sep is not None:
                # separated-wake penalty proportional to separated length
                cdi += 0.05 * sb.sep_fraction * chord / c_ref
            cd += cdi
    return a, b, cd, vn


def _march(s, ue, x, Vinf, nu, chord) -> SurfaceBL:
    n = len(s)
    ue = np.maximum(ue, 1e-3 * Vinf)
    theta = np.zeros(n)
    H = np.zeros(n)
    cf = np.zeros(n)
    due = np.gradient(ue, s, edge_order=1)
    # Thwaites (laminar)
    integ = np.r_[0.0, np.cumsum(0.5 * (ue[1:] ** 5 + ue[:-1] ** 5) * np.diff(s))]
    i_tr = None
    x_sep = None
    lam_sep = False
    for i in range(n):
        th2 = 0.45 * nu / ue[i] ** 6 * integ[i] if i > 0 else 0.075 * nu / max(due[0], 1e-6)
        th2 = max(th2, 1e-14)
        th = np.sqrt(th2)
        lam = th2 * due[i] / nu
        lam = np.clip(lam, -0.1, 0.25)
        if lam >= 0:
            l_ = 0.22 + 1.57 * lam - 1.8 * lam**2
            h = 2.61 - 3.75 * lam + 5.24 * lam**2
        else:
            l_ = 0.22 + 1.402 * lam + 0.018 * lam / (lam + 0.107)
            h = 2.088 + 0.0731 / (lam + 0.14)
        theta[i], H[i] = th, h
        cf[i] = 2 * nu * l_ / (ue[i] * th)
        re_th = ue[i] * th / nu
        re_x = max(ue[i] * s[i] / nu, 1.0)
        michel = 1.174 * (1 + 22400 / re_x) * re_x ** 0.46
        if i > 2 and (re_th > michel or lam <= -0.09):
            i_tr = i
            lam_sep = lam <= -0.09
            break
    if i_tr is None:
        return SurfaceBL(s, x, ue, theta, H, cf, None, None, False, 0.0)
    # Head's method (turbulent)
    th = theta[i_tr]
    h = 1.4
    H1 = _H1_from_H(h)
    for i in range(i_tr, n):
        if i > i_tr:
            ds = s[i] - s[i - 1]
            # RK2 on y = [theta, ue*theta*H1]
            def rhs(th_, uth1, u, du):
                h1 = uth1 / (u * th_)
                hh = _H_from_H1(h1)
                rt = max(u * th_ / nu, 50.0)
                cf_ = 0.246 * 10 ** (-0.678 * hh) * rt ** (-0.268)
                dth = cf_ / 2 - (hh + 2) * th_ / u * du
                duth1 = u * 0.0306 * max(h1 - 3.0, 1e-4) ** -0.6169
                return dth, duth1, hh, cf_
            y1 = ue[i - 1] * th * H1
            k1t, k1u, _, _ = rhs(th, y1, ue[i - 1], due[i - 1])
            k2t, k2u, _, _ = rhs(max(th + ds * k1t, 1e-9), y1 + ds * k1u, ue[i], due[i])
            th = max(th + 0.5 * ds * (k1t + k2t), 1e-9)
            y1 = y1 + 0.5 * ds * (k1u + k2u)
            H1 = max(y1 / (ue[i] * th), 3.05)
            h = _H_from_H1(H1)
        rt = max(ue[i] * th / nu, 50.0)
        theta[i], H[i] = th, h
        cf[i] = 0.246 * 10 ** (-0.678 * h) * rt ** (-0.268)
        if h > 2.4 and x_sep is None:
            x_sep = float(x[i])
            i_sep = i
            # beyond separation integral methods are invalid: freeze the state
            theta[i:], cf[i:] = th, 0.0
            H[i:] = np.linspace(h, 4.0, n - i)   # thickening separated shear layer
            break
    sep_fraction = 0.0
    if x_sep is not None:
        sep_fraction = float((s[-1] - s[i_sep]) / s[-1])
        if sep_fraction < 0.04:            # trailing-edge flicker, ignore
            x_sep = None
            sep_fraction = 0.0
    return SurfaceBL(s, x, ue, theta, H, cf, float(x[i_tr]), x_sep, lam_sep, sep_fraction)


def _H1_from_H(h):
    return 3.3 + 0.8234 * (h - 1.1) ** -1.287 if h <= 1.6 else 3.3 + 1.5501 * (h - 0.6778) ** -3.064


def _H_from_H1(h1):
    if h1 <= 3.3:
        return 3.0
    if h1 >= 5.3:
        return 0.6778 + 1.1536 * (h1 - 3.3) ** -0.326
    return 1.1 + 0.86 * (h1 - 3.3) ** -0.777
