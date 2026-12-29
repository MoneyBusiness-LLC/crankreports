"""Download lidar points around each beach and grid them into 1 m surface heights.

Source: USGS 3DEP lidar CA_SanDiegoQL2_2014 (public domain), served as Entwine Point Tiles on AWS
(https://s3-us-west-2.amazonaws.com/usgs-lidar-public/). Unlike the CoNED DEM (bare earth), these
points still have buildings, walls and trees on them. Points are in Web Mercator (EPSG:3857),
heights in m NAVD88 (the run prints a check against CoNED's ground).

Output, local only (data/ is gitignored): data/terrain/lidar_<id>.npz, 1 m cells in scene
coordinates (same axes and origin as terrain/scene_<id>.json, x from X[0], z from Z[0]):
  top    highest point in the cell (any class except noise and water), m above MLLW, NaN if none
  bldg   highest building point (class 6), NaN elsewhere
  ground lowest ground point (class 2), NaN elsewhere
Tiles are cached in data/cache/lidar/. First run downloads ~0.5 GB for both La Jolla scenes.
Usage: .venv/bin/python terrain/lidar.py [spot id ...]   (default: every spot in spots.json)"""
import json
import math
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import laspy
import numpy as np

from geo import TERRAIN, lonlat_box, to_scene, to_utm

PROJECT = "CA_SanDiegoQL2_2014"
URL = f"https://s3-us-west-2.amazonaws.com/usgs-lidar-public/{PROJECT}/"
X = (-150, 1000)                   # scene x range (m) to grid: the beach and 1 km inland
Z = (-1150, 1150)                  # scene z range (m), as in scene.py
NAVD88_ABOVE_MLLW = 0.058          # as in scene.py
R = 6378137.0                      # Web Mercator sphere radius
HERE = Path(__file__).parent
CACHE = HERE.parent / "data" / "cache" / "lidar" / PROJECT
SPOTS = json.loads((HERE.parents[1] / "spots.json").read_text())


def get_json(path):
    with urllib.request.urlopen(URL + path) as r:
        return json.load(r)


def tiles_in(box):
    """Keys of every tile ("depth-x-y-z") overlapping box = (xmin, ymin, xmax, ymax) in Web Mercator."""
    b = get_json("ept.json")["bounds"]
    width = b[3] - b[0]

    def overlaps(key):
        d, x, y, _ = map(int, key.split("-"))
        w = width / 2**d
        return b[0] + x * w < box[2] and b[0] + (x + 1) * w > box[0] and b[1] + y * w < box[3] and b[1] + (y + 1) * w > box[1]

    found = []

    def walk(hierarchy_file):   # count -1 = that tile's children are listed in their own file
        sub = []
        for key, count in get_json(f"ept-hierarchy/{hierarchy_file}.json").items():
            if overlaps(key):
                (sub if count == -1 else found).append(key)
        with ThreadPoolExecutor(8) as ex:
            list(ex.map(walk, sub))

    walk("0-0-0-0")
    return found


def download(key):
    path = CACHE / f"{key}.laz"
    if not path.exists():
        with urllib.request.urlopen(URL + f"ept-data/{key}.laz") as r:
            path.write_bytes(r.read())
    return path


def grid(spot):
    meta = json.loads((HERE / f"scene_{spot['id']}.json").read_text())
    west, south, east, north = lonlat_box(spot, meta, X, Z)
    merc = lambda lon, lat: (math.radians(lon) * R, R * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)))
    box = (*merc(west, south), *merc(east, north))

    keys = tiles_in(box)
    CACHE.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(16) as ex:
        paths = list(ex.map(download, keys))
    print(f"{spot['id']}: {len(keys)} tiles")

    nx, nz = X[1] - X[0], Z[1] - Z[0]
    top, bldg = np.full(nx * nz, -np.inf, "f4"), np.full(nx * nz, -np.inf, "f4")
    ground = np.full(nx * nz, np.inf, "f4")
    for path in paths:
        las = laspy.read(path)
        lon = np.degrees(np.asarray(las.x) / R)
        lat = np.degrees(2 * np.arctan(np.exp(np.asarray(las.y) / R)) - math.pi / 2)
        sx, sz = to_scene(meta, *to_utm(lon, lat))
        i, j = np.floor(sx - X[0]).astype(int), np.floor(sz - Z[0]).astype(int)
        cls, h = np.asarray(las.classification), np.asarray(las.z) + NAVD88_ABOVE_MLLW
        ok = (i >= 0) & (i < nx) & (j >= 0) & (j < nz) & ~np.isin(cls, (7, 9, 18))   # drop noise and water
        cell = j * nx + i
        np.maximum.at(top, cell[ok], h[ok])
        np.maximum.at(bldg, cell[ok & (cls == 6)], h[ok & (cls == 6)])
        np.minimum.at(ground, cell[ok & (cls == 2)], h[ok & (cls == 2)])
    out = {k: np.where(np.isfinite(v), v, np.nan).reshape(nz, nx) for k, v in (("top", top), ("bldg", bldg), ("ground", ground))}
    TERRAIN.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(TERRAIN / f"lidar_{spot['id']}.npz", x0=X[0], z0=Z[0], **out)

    # Datum check: lidar ground vs the baked CoNED ground (5 m cells), where both exist on land.
    coned = np.fromfile(HERE / f"scene_{spot['id']}.bin", "<i2").reshape(meta["nz"], meta["nx"]) / 100
    jj, ii = np.mgrid[0:nz:5, 0:nx:5]
    g = out["ground"][jj, ii]
    c = coned[((jj + Z[0] - meta["z0"]) / meta["cell"]).astype(int), ((ii + X[0] - meta["x0"]) / meta["cell"]).astype(int)]
    use = np.isfinite(g) & (c > 2)
    print(f"  cells with points: {np.isfinite(out['top']).mean():.0%}, building cells: {np.isfinite(out['bldg']).mean():.1%}; "
          f"lidar ground - CoNED: median {np.median(g[use] - c[use]):+.2f} m over {use.sum()} cells")


if __name__ == "__main__":
    for spot in SPOTS:
        if len(sys.argv) == 1 or spot["id"] in sys.argv[1:]:
            grid(spot)
