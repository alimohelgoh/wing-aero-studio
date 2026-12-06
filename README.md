# Wing Aero Studio

Design and screening of multi-element Formula Student wings in ground effect: a Windows desktop application for automated sweeps and airfoil optimisation of front and rear wings with up to seven elements.

## Solver

A two-dimensional panel method (constant-source panels, one vortex strength and one Kutta condition per element), with the moving ground modelled by images. It is coupled to an integral boundary layer (Thwaites laminar, Michel transition, Head turbulent) through the displacement thickness. Profile drag follows Squire and Young. `wing_aero_studio/tests/validate_solver.py` checks the solver.

## What it does

| Tab | Purpose |
|---|---|
| Profiles | Project profiles (Selig/Lednicer files, NACA 4-digit) and an offline copy of the UIUC Airfoil Coordinates Database |
| Geometry | Operating point, air properties, envelope, discretisation and up to seven elements, with a live drawing |
| Sweep | Any parameter over lists, steps, counts or ranges; full factorial, one at a time or Latin hypercube |
| Optimizer | Tries every database airfoil within the thickness and camber limits, then refines flap angle, gap and overlap |
| Results | Table, pressure, flow field, boundary layer, convergence, trends, response maps, downforce and drag |
| Compare | Up to four cases side by side |

## Running from source

Python 3.10 or newer, from the repository folder:

```
pip install -r wing_aero_studio/requirements.txt
python -m wing_aero_studio.main
```

`wing_aero_studio/build_windows.bat` builds the Windows program with PyInstaller.

The program asks for a licence key issued for the computer's Product ID (File, License). Keys are Ed25519-signed; the program contains only the public key. To request a key, contact the author.

## Limitations

The solver is two-dimensional and inviscid-viscous coupled; it does not model three-dimensional effects (wing tips, endplates, wheel wakes) or massive separation. Use it to screen and rank designs, and confirm the final design with CFD or testing.

## Citation

See `CITATION.cff`. GitHub's "Cite this repository" button gives the reference.

## Licence

MIT; see `LICENSE`.
