"""Solver sanity checks against known results. Run: python -m wing_aero_studio.tests.validate_solver"""
from wing_aero_studio.core.airfoil import naca4
from wing_aero_studio.core.geometry import WingSpec, ElementSpec, build_assembly, default_front_wing
from wing_aero_studio.core.solver import solve

LIB = {a.name: a for a in [naca4("0012"), naca4("4412"), naca4("6412")]}


def single(code, angle, h_over_c=None, viscous=True):
    gc = 5000 if h_over_c is None else h_over_c * 1000
    s = WingSpec(ground_clearance=gc, ref_chord=1000, velocity=30,
                 elements=[ElementSpec(f"NACA {code}", 1000, angle)])
    return solve(build_assembly(s, LIB), s, ground=h_over_c is not None, viscous=viscous)


def main():
    ok = True
    print("Free air, Re = 2.0e6 (angles are AoA magnitudes; downforce sign convention)")
    print(f"{'case':<26}{'CL':>9}{'XFOIL':>9}{'CD':>10}{'XFOIL':>9}  (approx. reference)")
    refs = [("0012", 0, 0.0, 0.0055), ("0012", 4, 0.45, 0.0070), ("0012", 8, 0.88, 0.0095)]
    for code, a, cl_ref, cd_ref in refs:
        r = single(code, a)
        print(f"NACA {code} a={a:<3}{'':12}{-r.cl:9.3f}{cl_ref:9.3f}{r.cd:10.4f}{cd_ref:9.4f}")
        ok &= abs(-r.cl - cl_ref) < 0.06 and abs(r.cd - cd_ref) < 0.004
    r = single("0012", 4, viscous=False)
    print(f"Inviscid NACA 0012 a=4 CL {-r.cl:.4f} (thin-airfoil/panel 0.48)")
    ok &= abs(-r.cl - 0.48) < 0.01
    print("\nInverted NACA 4412 in ground effect, inviscid vs coupled")
    for hc in (1.0, 0.3, 0.1):
        ri, rv = single("4412", 0, hc, False), single("4412", 0, hc)
        print(f"h/c = {hc:<5} CL inviscid {-ri.cl:6.3f}   coupled {-rv.cl:6.3f}   {rv.status}")
    print("\nPanel convergence - default 3-element front wing")
    s = default_front_wing()
    vals = []
    for n in (80, 140, 220, 320):
        s.panels_per_element = n
        r = solve(build_assembly(s, LIB), s)
        vals.append(r.downforce)
        print(f"{n:4d} panels/element  DF {r.downforce:8.1f} N/m  drag {r.drag:6.2f} N/m  {r.solve_time * 1000:5.0f} ms")
    ok &= abs(vals[1] - vals[-1]) / abs(vals[-1]) < 0.03
    print("\nALL CHECKS PASSED" if ok else "\nSOME CHECKS FAILED")
    return ok


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
