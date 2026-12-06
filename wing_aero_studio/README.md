# Wing Aero Studio 2.0

Design and screening of multi-element Formula Student wings in ground effect.

## Run from source

Python 3.10 or newer, from the folder that contains `wing_aero_studio`:

```
pip install -r wing_aero_studio/requirements.txt
python -m wing_aero_studio.main
```

`build_windows.bat` builds the Windows program with PyInstaller.

## Tabs

| Tab | Purpose |
|---|---|
| File | Save, Save As, Open, Close, Recent, New (with examples), Export, License, Bug Reporting, Options, Help, About, Exit |
| Profiles | Project profiles (import Selig/Lednicer files, NACA 4-digit) and the offline copy of the UIUC Airfoil Coordinates Database |
| Geometry | Operating point, air properties, envelope, discretisation and up to seven elements, with a live drawing |
| Sweep | Any parameter, any range: lists, steps, counts or ranges around the baseline; full factorial, one at a time or Latin hypercube |
| Optimizer | Tries every database airfoil that meets the thickness and camber limits on the chosen elements, then refines flap angle, gap and overlap |
| Run | Queue, progress, live table and log |
| Results | Sortable table, summary, geometry, pressure, flow field, boundary layer, convergence, trends, response map, downforce and drag, panel study |
| Compare | Up to four cases: pressure overlay, flow fields with shared colour limits, geometry, difference table |

## Licensing

The program runs only with a license key issued for the computer's Product ID (File, License).
Keys are Ed25519-signed records holding licensee, organisation, edition, Product ID, issue date and
expiry. The program contains only the public key. Keys are issued with the separate License Manager,
which needs `was_private_key.pem`. Keep that file private: anyone who has it can issue keys.

## Solver

Two-dimensional panel method (constant source panels, one vortex strength and one Kutta condition per
element) with the moving ground modelled by images, coupled to an integral boundary layer (Thwaites,
Michel transition, Head) through the displacement thickness. Profile drag from Squire and Young.
Separation is detected, not modelled. Results are for ranking designs; confirm the chosen designs with
CFD and testing. `python -m wing_aero_studio.tests.validate_solver` runs the reference checks.
