"""Bake the 3D wave lab's ground (seafloor + land) from the CoNED 1 m DEM.

Output, committed so the page can load it:
  terrain/scene_5m.bin   int16 heights in cm above MLLW, rows north -> south, columns west -> east
  terrain/scene_5m.json  grid size and placement
Scene axes (same as index.html): x = metres east, z = metres south. Origin = the MLLW shoreline
on the scene's centre line, which runs 75 m south of the middle of Scripps Pier. The JSON also gives
the pier's entrance gate and tip in scene coordinates, so the page can place and turn the pier.
Each 5 x 5 m cell is the average of the 25 one-metre cells inside it.
Usage: .venv/bin/python terrain/scene.py   (needs data/terrain/near_1m.tif from crop.py)"""
import json
from pathlib import Path

import numpy as np

from geo import load, to_utm

CELL = 5                           # m
X = (-700, 1000)                   # scene x range (m): 700 m offshore to 1 km inland
Z = (-1150, 1150)                  # scene z range (m): 1.15 km north and south
PIER_GATE = (-117.25408971, 32.86614348)   # lon, lat of the pier's landward start (from Google Maps)
PIER_TIP = (-117.25743253, 32.86709133)    # lon, lat of the seaward tip
NAVD88_ABOVE_MLLW = 0.058          # NOAA CO-OPS La Jolla 9410230 datums: NAVD88 4.56 ft, MLLW 4.37 ft
OUT = Path(__file__).parent / "scene_5m"

dem, x0, y0, _ = load("near_1m.tif")          # 1 m grid, m NAVD88, top-left corner (x0, y0)
dem += NAVD88_ABOVE_MLLW                       # -> m above MLLW, the tide's datum

# Origin: 75 m south of the pier's middle, where the ground first rises above MLLW going east.
gate, tip = to_utm(*PIER_GATE), to_utm(*PIER_TIP)
n0 = (gate[1] + tip[1]) / 2 - 75
row = dem[int(y0 - n0)]
c = int(tip[0] - x0)                           # start at the tip's easting, offshore
while row[c] < 0:
    c += 1
e0 = x0 + c

# Average 5 x 5 blocks so that cell (j, i) is centred on scene x = X0 + 5i, z = Z0 + 5j.
nx, nz = (X[1] - X[0]) // CELL + 1, (Z[1] - Z[0]) // CELL + 1
c0 = round(e0 + X[0] - CELL / 2 - x0)
r0 = round(y0 - (n0 - Z[0]) - CELL / 2)
block = dem[r0:r0 + nz * CELL, c0:c0 + nx * CELL]
assert block.shape == (nz * CELL, nx * CELL), "scene box runs off near_1m.tif"
grid = block.reshape(nz, CELL, nx, CELL).mean(axis=(1, 3))

np.round(grid * 100).astype("<i2").tofile(OUT.with_suffix(".bin"))
OUT.with_suffix(".json").write_text(json.dumps({
    "cell": CELL, "x0": X[0], "z0": Z[0], "nx": nx, "nz": nz, "units": "cm above MLLW",
    "origin_utm11n": [round(e0, 1), round(n0, 1)],
    "pier": {k: [round(e - e0, 1), round(n0 - n, 1)] for k, (e, n) in (("gate", gate), ("tip", tip))},
    "source": "USGS CoNED topobathymetric DEM (1 m, public domain), averaged to 5 m",
}, indent=1))
print(f"{nx} x {nz} cells, {grid.min():.1f} to {grid.max():.1f} m above MLLW, "
      f"{OUT.with_suffix('.bin').stat().st_size / 1e3:.0f} KB; origin E {e0:.0f} N {n0:.0f}")
