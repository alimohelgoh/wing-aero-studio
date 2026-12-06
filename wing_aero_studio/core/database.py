"""Online airfoil database (UIUC Airfoil Coordinates Database) with a local cache."""
from __future__ import annotations

import html as _html
import io
import json
import os
import re
import ssl
import time
import urllib.request
import zipfile

import numpy as np

from .airfoil import Airfoil, load_dat, normalise, naca4, naca5

UIUC_ZIP = "https://m-selig.ae.illinois.edu/ads/archives/coord_seligFmt.zip"
UIUC_INDEX = "https://m-selig.ae.illinois.edu/ads/coord_database.html"
UIUC_FILE = "https://m-selig.ae.illinois.edu/ads/coord/{}.dat"
USER_AGENT = "WingAeroStudio/2.1 (airfoil database client)"
SOURCES = ("UIUC", "NACA 4-digit", "NACA 5-digit", "Local folder", "Web address")


def naca_family_codes():
    """Every NACA 4-digit and 5-digit designation the generator produces for the database."""
    four = ["00%02d" % t for t in range(4, 31)]
    four += [f"{m}{p}{t:02d}" for m in range(1, 10) for p in range(1, 10) for t in range(4, 31)]
    five = [f"{L}{P}0{t:02d}" for L in range(1, 7) for P in range(1, 6) for t in range(6, 31)]
    five += [f"{L}{P}1{t:02d}" for L in range(1, 7) for P in range(2, 6) for t in range(6, 31)]
    return four, five


def naca_title(code: str) -> str:
    if len(code) == 4:
        m, p, tt = int(code[0]), int(code[1]), int(code[2:])
        if m == 0:
            return f"Symmetrical, {tt} % thick"
        return f"{m} % camber at {p * 10} % chord, {tt} % thick"
    L, P, Q, tt = int(code[0]), int(code[1]), int(code[2]), int(code[3:])
    return (f"Design CL {0.15 * L:.2f}, maximum camber near {P * 5} % chord, {tt} % thick"
            + (", reflexed mean line" if Q else ""))


def parse_uiuc_index(page: str):
    """[(name, description)] from the UIUC coordinate database page."""
    out, seen = [], set()
    parts = re.split(r'(?i)<a\s+href="(?:https?://m-selig\.ae\.illinois\.edu/ads/)?coord/([^"/]+?)\.dat"\s*>', page)
    for i in range(1, len(parts) - 1, 2):
        name = parts[i].strip()
        rest = parts[i + 1]
        rest = rest.split("</a>", 1)[1] if "</a>" in rest else rest
        desc = re.split(r"(?i)<a\s|<br|<p|<li|<tr|\n\s*\n", rest, maxsplit=1)[0]
        desc = _html.unescape(re.sub(r"<[^>]+>", " ", desc))
        desc = re.sub(r"\s+", " ", desc).strip(" :-,")
        if name.lower() not in seen:
            seen.add(name.lower())
            out.append((name, desc[:120]))
    return out


def _get(url, timeout=60, progress=None):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
        total = int(r.headers.get("Content-Length") or 0)
        buf = io.BytesIO()
        while True:
            chunk = r.read(65536)
            if not chunk:
                break
            buf.write(chunk)
            if progress:
                progress(buf.tell(), total)
        return buf.getvalue()


class AirfoilDatabase:
    def __init__(self, root: str):
        self.root = root
        self.coord_dir = os.path.join(root, "coordinates")
        os.makedirs(self.coord_dir, exist_ok=True)
        self.index_path = os.path.join(root, "index.json")
        self.index: dict[str, dict] = {}
        self._cache: dict[str, Airfoil] = {}
        self.load_index()

    # ---------------------------------------------------------------- index
    def load_index(self):
        try:
            with open(self.index_path) as fh:
                self.index = json.load(fh)
        except Exception:
            self.index = {}

    def save_index(self):
        with open(self.index_path, "w") as fh:
            json.dump(self.index, fh, indent=0)

    def __len__(self):
        return len([k for k in self.index if k != "__meta__"])


    def names(self):
        return sorted(k for k in self.index if k != "__meta__")

    def get(self, name: str) -> Airfoil:
        if name not in self._cache:
            a = load_dat(os.path.join(self.coord_dir, self.index[name]["file"]))
            a.name = name
            a.source = self.index[name].get("source", "UIUC") + " database"
            self._cache[name] = a
        return self._cache[name]

    def counts(self):
        c = {}
        for n in self.names():
            s = self.index[n].get("source", "UIUC")
            c[s] = c.get(s, 0) + 1
        return c

    def filter(self, tc_min=0.0, tc_max=1.0, camber_min=-1.0, camber_max=1.0, text="", sources=None):
        text = text.lower()
        out = []
        for n in self.names():
            d = self.index[n]
            if sources is not None and d.get("source", "UIUC") not in sources:
                continue
            if tc_min <= d["tc"] <= tc_max and camber_min <= d["camber"] <= camber_max:
                if not text or text in n.lower() or text in d.get("title", "").lower():
                    out.append(n)
        return out

    # ---------------------------------------------------------------- update
    def _add_file(self, fname: str, data: bytes, source: str, title: str | None = None):
        stem = os.path.splitext(os.path.basename(fname))[0]
        path = os.path.join(self.coord_dir, stem + ".dat")
        with open(path, "wb") as fh:
            fh.write(data)
        try:
            a = load_dat(path)
            if len(a.x) < 20 or not np.all(np.isfinite(a.x)):
                raise ValueError
            tc, cam = a.max_thickness, a.max_camber
            if not (0.005 < tc < 0.6):
                raise ValueError
        except Exception:
            os.remove(path)
            return False
        self.index[stem] = {"file": stem + ".dat", "title": (title or a.name)[:100], "tc": round(float(tc), 4),
                            "camber": round(float(cam), 4), "n": int(len(a.x)), "source": source}
        return True

    def update_online(self, progress=None, cancelled=lambda: False) -> int:
        """Download the full UIUC archive. Falls back to file-by-file download."""
        try:
            if progress:
                progress("Downloading UIUC archive", 0, 1)
            data = _get(UIUC_ZIP, 120, (lambda a, b: progress("Downloading UIUC archive", a, b or a))
                        if progress else None)
            zf = zipfile.ZipFile(io.BytesIO(data))
            files = [f for f in zf.namelist() if f.lower().endswith(".dat")]
            ok = 0
            for i, f in enumerate(files):
                if cancelled():
                    break
                if self._add_file(f, zf.read(f), "UIUC"):
                    ok += 1
                if progress and i % 25 == 0:
                    progress("Reading coordinates", i, len(files))
        except Exception:
            ok = self._update_file_by_file(progress, cancelled)
        try:
            for name, desc in self.catalog():
                if name in self.index and desc:
                    self.index[name]["title"] = desc[:100]
        except Exception:
            pass
        self._cache.clear()
        self.save_index()
        return ok

    def _update_file_by_file(self, progress, cancelled):
        html = _get(UIUC_INDEX, 60).decode("latin-1")
        names = sorted(set(re.findall(r'href="coord/([^"/]+)\.dat"', html, re.I)))
        ok = 0
        for i, n in enumerate(names):
            if cancelled():
                break
            try:
                if self._add_file(n + ".dat", _get(UIUC_FILE.format(n), 30), "UIUC"):
                    ok += 1
            except Exception:
                continue
            if progress:
                progress("Downloading coordinate files", i, len(names))
        return ok

    def import_folder(self, folder: str, progress=None) -> int:
        """Offline alternative: index a folder of .dat files."""
        files = [f for f in os.listdir(folder) if f.lower().endswith((".dat", ".txt"))]
        ok = 0
        for i, f in enumerate(files):
            with open(os.path.join(folder, f), "rb") as fh:
                if self._add_file(f, fh.read(), "Local folder"):
                    ok += 1
            if progress and i % 25 == 0:
                progress("Reading coordinates", i, len(files))
        self._cache.clear()
        self.save_index()
        return ok

    # ---------------------------------------------------------------- generated families
    def generate_naca(self, progress=None, cancelled=lambda: False) -> int:
        four, five = naca_family_codes()
        jobs = [(c, "NACA 4-digit", naca4) for c in four] + [(c, "NACA 5-digit", naca5) for c in five]
        ok = 0
        for i, (code, src, fn) in enumerate(jobs):
            if cancelled():
                break
            name = f"NACA {code}"
            if name not in self.index:
                try:
                    a = fn(code, 100)
                    data = (name + "\n" + "\n".join(f"{x:.6f} {y:.6f}" for x, y in zip(a.x, a.y))).encode()
                    if self._add_file(f"NACA_{code}.dat", data, src, naca_title(code)):
                        self.index[name] = self.index.pop(f"NACA_{code}")
                        ok += 1
                except ValueError:
                    pass
            if progress and i % 50 == 0:
                progress("Generating NACA sections", i, len(jobs))
        self._cache.clear()
        self.save_index()
        return ok

    # ---------------------------------------------------------------- online search
    def catalog(self, refresh=False, max_age_days=7):
        """Online UIUC catalogue [(name, description)], cached on disk."""
        path = os.path.join(self.root, "uiuc_catalog.json")
        if not refresh and os.path.exists(path) and time.time() - os.path.getmtime(path) < max_age_days * 86400:
            with open(path) as fh:
                return json.load(fh)
        page = _get(UIUC_INDEX, 60).decode("latin-1")
        cat = parse_uiuc_index(page)
        if len(cat) < 100:
            raise ValueError("The UIUC catalogue could not be read.")
        with open(path, "w") as fh:
            json.dump(cat, fh)
        return cat

    def search_online(self, query: str, refresh=False):
        """Search the UIUC catalogue and the NACA generators.

        Returns rows {name, description, source, in_db}. Every word in the query must
        appear in the name or description.
        """
        words = [w for w in query.lower().replace(",", " ").split() if w]
        rows = []
        try:
            cat = self.catalog(refresh)
            err = ""
        except Exception as exc:
            cat, err = [], str(exc)
        for name, desc in cat:
            hay = f"{name} {desc}".lower()
            if all(w in hay for w in words):
                rows.append({"name": name, "description": desc, "source": "UIUC", "in_db": name in self.index})
        # NACA generator: exact or prefix match on designations
        digits = "".join(w for w in words if w.isdigit())
        if digits and (not words or all(w.isdigit() or w == "naca" for w in words)):
            four, five = naca_family_codes()
            for code in four + five:
                if code.startswith(digits):
                    nm = f"NACA {code}"
                    rows.append({"name": nm, "description": naca_title(code),
                                 "source": f"NACA {len(code)}-digit", "in_db": nm in self.index})
                    if len(rows) > 3000:
                        break
        return rows, err

    def fetch(self, row) -> Airfoil:
        """Download (or generate) one search result without adding it to the database."""
        if row["source"].startswith("NACA"):
            code = row["name"].split()[-1]
            return (naca5 if len(code) == 5 else naca4)(code)
        data = _get(UIUC_FILE.format(row["name"]), 30)
        tmp = os.path.join(self.root, "_preview.dat")
        with open(tmp, "wb") as fh:
            fh.write(data)
        a = load_dat(tmp)
        a.name = row["name"]
        a.source = "UIUC"
        return a

    def add_rows(self, rows, progress=None, cancelled=lambda: False) -> int:
        ok = 0
        for i, r in enumerate(rows):
            if cancelled():
                break
            if r["name"] in self.index:
                continue
            try:
                if r["source"].startswith("NACA"):
                    a = self.fetch(r)
                    data = (a.name + "\n" + "\n".join(f"{x:.6f} {y:.6f}" for x, y in zip(a.x, a.y))).encode()
                    stem = a.name.replace(" ", "_")
                    if self._add_file(stem + ".dat", data, r["source"], naca_title(a.name.split()[-1])):
                        self.index[a.name] = self.index.pop(stem)
                        ok += 1
                else:
                    if self._add_file(r["name"] + ".dat", _get(UIUC_FILE.format(r["name"]), 30), "UIUC",
                                      r.get("description")):
                        ok += 1
            except Exception:
                continue
            if progress:
                progress("Adding airfoils", i + 1, len(rows))
        self._cache.clear()
        self.save_index()
        return ok

    def add_url(self, url: str) -> str:
        """Add one coordinate file from any web address (Selig or Lednicer format)."""
        data = _get(url, 30)
        stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", os.path.splitext(os.path.basename(url.split("?")[0]))[0]) or "airfoil"
        if not self._add_file(stem + ".dat", data, "Web address", stem):
            raise ValueError("The address did not return airfoil coordinates.")
        self._cache.clear()
        self.save_index()
        return stem

    def clear(self):
        for f in os.listdir(self.coord_dir):
            os.remove(os.path.join(self.coord_dir, f))
        self.index = {}
        self._cache.clear()
        self.save_index()
