"""Bake one beach's 3D ground (seafloor + land) for the wave lab from the CoNED 1 m DEM.

Output, committed so the page can load it:
  terrain/scene_<id>.bin   int16 heights in cm above MLLW, rows along z, columns along x
  terrain/scene_<id>.json  grid size, placement, and the pier / alley in scene coordinates
Scene axes (same as index.html): -x points out to sea along the beach's normal (spots.json
"normal"), +x inland, z along the beach (south at Scripps, where the beach faces due west).
The scene is turned by rot = normal - 270 degrees, so the wave lab can keep treating the beach
as facing "west" and just subtract rot from every compass direction.
Origin = where the ground first rises above MLLW, walking inland along the line through the
spot's scene anchor (shifted offset_z metres along z). That line is the scene's centre line,
where the lab measures breaking height.
Each 5 x 5 m cell is the average of 25 one-metre samples. Outside near_1m.tif (it stops at
32.845 N) the 10 m area grid fills in, which only matters for far corners of the scene.
Usage: .venv/bin/python terrain/scene.py [spot id ...]   (default: every spot in spots.json)"""
import json
import math
import sys
from pathlib import Path

import numpy as np

from geo import load, to_utm

CELL = 5                           # m
X = (-700, 1000)                   # scene x range (m): 700 m offshore to 1 km inland
Z = (-1150, 1150)                  # scene z range (m) along the beach
NAVD88_ABOVE_MLLW = 0.058          # NOAA CO-OPS La Jolla 9410230 datums: NAVD88 4.56 ft, MLLW 4.37 ft
HERE = Path(__file__).parent
SPOTS = json.loads((HERE.parents[1] / "spots.json").read_text())

near, nx0, ny0, _ = load("near_1m.tif")        # 1 m grid, m NAVD88, top-left corner (x0, y0)
area, ax0, ay0, acell = load("area_10m.tif")   # 10 m grid over the whole download


def height(e, n):
    """Ground height (m above MLLW) at UTM points e, n (arrays): 1 m grid if inside it, else 10 m."""
    r, c = np.floor(ny0 - n).astype(int), np.floor(e - nx0).astype(int)
    inside = (r >= 0) & (r < near.shape[0]) & (c >= 0) & (c < near.shape[1])
    ar = np.clip(((ay0 - n) / acell).astype(int), 0, area.shape[0] - 1)
    ac = np.clip(((e - ax0) / acell).astype(int), 0, area.shape[1] - 1)
    z = np.where(inside, near[np.clip(r, 0, near.shape[0] - 1), np.clip(c, 0, near.shape[1] - 1)], area[ar, ac])
    return z + NAVD88_ABOVE_MLLW


def bake(spot):
    sc = spot["scene"]
    # Unit vectors of the scene axes in UTM (east, north). -x = out to sea along the normal.
    a = math.radians(spot["normal"])
    xe, xn = -math.sin(a), -math.cos(a)        # +x: inland
    ze, zn = xn, -xe                           # +z: x turned 90 deg clockwise (south when facing west)
    ea, na = to_utm(sc["anchor"][1], sc["anchor"][0])
    ea, na = ea + sc.get("offset_z", 0) * ze, na + sc.get("offset_z", 0) * zn
    # Walk inland from 700 m offshore until the ground is above MLLW: that's the origin.
    s = np.arange(X[0], X[1], 0.5)
    line = height(ea + s * xe, na + s * xn)
    x_shore = s[np.argmax(line >= 0)]
    e0, n0 = ea + x_shore * xe, na + x_shore * xn
    to_scene = lambda lat, lon: [round(v, 1) for v in (lambda e, n: ((e - e0) * xe + (n - n0) * xn, (e - e0) * ze + (n - n0) * zn))(*to_utm(lon, lat))]

    # 1 m samples centred on each 5 m cell (offsets -2..+2 m), then averaged in 5 x 5 blocks.
    nx, nz = (X[1] - X[0]) // CELL + 1, (Z[1] - Z[0]) // CELL + 1
    xs = X[0] + np.arange(nx * CELL) - (CELL - 1) / 2
    zs = Z[0] + np.arange(nz * CELL) - (CELL - 1) / 2
    gx, gz = np.meshgrid(xs, zs)
    fine = height(e0 + gx * xe + gz * ze, n0 + gx * xn + gz * zn)
    grid = fine.reshape(nz, CELL, nx, CELL).mean(axis=(1, 3))

    out = HERE / f"scene_{spot['id']}"
    np.round(grid * 100).astype("<i2").tofile(out.with_suffix(".bin"))
    meta = {"spot": spot["id"], "cell": CELL, "x0": X[0], "z0": Z[0], "nx": nx, "nz": nz, "units": "cm above MLLW",
            "normal": spot["normal"], "rot": spot["normal"] - 270, "origin_utm11n": [round(e0, 1), round(n0, 1)],
            "source": "USGS CoNED topobathymetric DEM (1 m, public domain), averaged to 5 m"}
    if "pier" in sc:
        meta["pier"] = {k: to_scene(*sc["pier"][k]) for k in ("gate", "tip")}
    if "buildings" in sc:   # OpenStreetMap footprints, extruded by the page
        meta["buildings"] = [{"name": b["name"], "height_m": b["height_m"], "path": [to_scene(*p) for p in b["path"]]}
                             for b in sc["buildings"]]
    if "alley" in spot:   # path from the street to the beach, with ground heights along it
        pts = [to_scene(*p) for p in spot["alley"]["path"]]
        a = spot["alley"]
        meta["alley"] = {"path": pts, "mouth_ft": a["mouth_ft"], "width_m": a["width_m"],
                         "seawall": {"path": [to_scene(*p) for p in a["seawall"]["path"]], "top_m": a["seawall"]["top_m"]}}
    out.with_suffix(".json").write_text(json.dumps(meta, indent=1))
    print(f"{spot['id']}: {nx} x {nz} cells, {grid.min():.1f} to {grid.max():.1f} m above MLLW, "
          f"{out.with_suffix('.bin').stat().st_size / 1e3:.0f} KB, faces {spot['normal']} deg, origin E {e0:.0f} N {n0:.0f}")


if __name__ == "__main__":
    for spot in SPOTS:
        if len(sys.argv) == 1 or spot["id"] in sys.argv[1:]:
            bake(spot)
