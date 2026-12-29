"""Buildings and aerial photo for one beach's 3D scene (run after scene.py and lidar.py).

Buildings: OpenStreetMap footprints (Overpass API; (c) OpenStreetMap contributors, ODbL). Each
roof is set at the 85th percentile of the lidar surface heights inside the footprint (lidar.py;
USGS 3DEP 2014, public domain), so it matches the real building; footprints without enough lidar
points get a 6 m default. Roofs are flat. Base = lowest CoNED ground under the outline.
Photo: USDA NAIP aerial imagery (public domain), from the USGS National Map image service,
resampled onto the scene grid at 1 m. On the beach and in the water (below ~3 m above MLLW and within
~100 m of the shoreline) it fades to white,
so the lab's own tide-dependent sand and water colours show there instead.

Output, committed so the page can load it:
  terrain/buildings_<id>.json  {"photo": {x0, z0, w, h}, "buildings": [[roof, base, x1, z1, x2, z2, ...], ...]}, m (MLLW, scene x/z)
  terrain/photo_<id>.jpg       x from X[0] (left) to X[1], z from Z[0] (top row) to Z[1]; 1 px = 1 m
Usage: .venv/bin/python terrain/city.py [spot id ...]"""
import io
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image

from geo import TERRAIN, from_scene, lonlat_box, to_scene, to_utm

X = (-150, 1000)                   # scene area with land in it (m), as in lidar.py
Z = (-1150, 1150)
LIDAR_TO_CONED = 0.15              # lidar.py prints lidar ground - CoNED = -0.15 m (median)
DEFAULT_HEIGHT = 6                 # m, buildings with too few lidar points
HERE = Path(__file__).parent
CACHE = HERE.parent / "data" / "cache"
SPOTS = json.loads((HERE.parents[1] / "spots.json").read_text())
UA = {"User-Agent": "surf-forecast-dev"}
NAIP = "https://imagery.nationalmap.gov/arcgis/rest/services/USGSNAIPImagery/ImageServer/exportImage"


def coned(meta, x, z):
    """Baked CoNED ground (m above MLLW) at scene points x, z (arrays), bilinear."""
    H = np.fromfile(HERE / f"scene_{meta['spot']}.bin", "<i2").reshape(meta["nz"], meta["nx"]) / 100
    fi = np.clip((np.asarray(x) - meta["x0"]) / meta["cell"], 0, meta["nx"] - 1.001)
    fj = np.clip((np.asarray(z) - meta["z0"]) / meta["cell"], 0, meta["nz"] - 1.001)
    i, j = fi.astype(int), fj.astype(int)
    a, b = fi - i, fj - j
    return (H[j, i] * (1 - a) + H[j, i + 1] * a) * (1 - b) + (H[j + 1, i] * (1 - a) + H[j + 1, i + 1] * a) * b


def osm_footprints(spot, meta):
    """Outer rings of every OSM building in the scene area, as lists of (lat, lon). Cached."""
    path = CACHE / f"osm_buildings_{spot['id']}.json"
    if not path.exists():
        w, s, e, n = lonlat_box(spot, meta, X, Z, pad=0)
        q = f'[out:json][timeout:120];(way["building"]({s},{w},{n},{e});relation["building"]({s},{w},{n},{e}););out geom;'
        req = urllib.request.Request("https://overpass-api.de/api/interpreter", urllib.parse.urlencode({"data": q}).encode(), UA)
        with urllib.request.urlopen(req, timeout=180) as r:
            path.write_bytes(r.read())
    rings = []
    for el in json.loads(path.read_text())["elements"]:
        if el["type"] == "way":
            rings.append(el["geometry"])
        else:   # multipolygon building: keep its outer rings
            rings += [m["geometry"] for m in el.get("members", []) if m.get("role") == "outer" and "geometry" in m]
    return [[(p["lat"], p["lon"]) for p in g] for g in rings if len(g) >= 4]


def inside(px, pz, poly):
    """Even-odd test: which points (px, pz arrays) are inside polygon poly [(x, z), ...]."""
    res = np.zeros(px.shape, bool)
    for (x1, z1), (x2, z2) in zip(poly, poly[1:] + poly[:1]):
        cross = (z1 > pz) != (z2 > pz)
        res ^= cross & (px < x1 + (pz - z1) * (x2 - x1) / np.where(z2 == z1, 1e-9, z2 - z1))
    return res


def buildings(spot, meta):
    lid = np.load(TERRAIN / f"lidar_{spot['id']}.npz")
    top = lid["top"] + LIDAR_TO_CONED
    out, polys, lidar_ok = [], [], 0
    for ring in osm_footprints(spot, meta):
        lat, lon = np.array(ring).T
        xs, zs = to_scene(meta, *to_utm(lon, lat))
        if xs.max() < X[0] or xs.min() > X[1] - 1 or zs.max() < Z[0] or zs.min() > Z[1] - 1:
            continue
        poly = list(zip(xs, zs))[:-1] if ring[0] == ring[-1] else list(zip(xs, zs))
        # 1 m lidar cells whose centres fall inside the outline
        i0, i1 = int(max(xs.min() - X[0], 0)), int(min(xs.max() - X[0] + 1, X[1] - X[0]))
        j0, j1 = int(max(zs.min() - Z[0], 0)), int(min(zs.max() - Z[0] + 1, Z[1] - Z[0]))
        jj, ii = np.mgrid[j0:j1, i0:i1]
        vals = top[jj, ii][inside(ii + X[0] + 0.5, jj + Z[0] + 0.5, poly)]
        vals = vals[np.isfinite(vals)]
        base = float(coned(meta, xs, zs).min())
        if len(vals) >= 4:
            roof, lidar_ok = max(float(np.percentile(vals, 85)), base + 2.5), lidar_ok + 1
        else:
            roof = base + DEFAULT_HEIGHT
        out.append([round(roof, 1), round(base, 1)] + [round(float(v), 1) for p in poly for v in p])
        polys.append(poly)
    path = HERE / f"buildings_{spot['id']}.json"
    photo_area = {"x0": X[0], "z0": Z[0], "w": X[1] - X[0], "h": Z[1] - Z[0]}   # where photo_<id>.jpg sits, scene m
    path.write_text(json.dumps({"photo": photo_area, "buildings": out}, separators=(",", ":")))
    print(f"{spot['id']}: {len(out)} buildings ({lidar_ok} with lidar roofs), {path.stat().st_size / 1e3:.0f} KB")
    return polys


def photo(spot, meta, polys):
    # Fetch NAIP over the UTM box around the area, 1 m pixels, then resample it onto the scene grid.
    es, ns = zip(*[from_scene(meta, x, z) for x in X for z in Z])
    e0, e1, n0, n1 = int(min(es)) - 5, int(max(es)) + 5, int(min(ns)) - 5, int(max(ns)) + 5
    img = np.zeros((n1 - n0, e1 - e0, 3), np.uint8)
    T = 500   # the service times out on big requests: fetch 500 m tiles, with retries
    for te in range(e0, e1, T):
        for tn in range(n0, n1, T):
            w, h = min(T, e1 - te), min(T, n1 - tn)
            path = CACHE / f"naip_{te}_{tn}_{w}_{h}.jpg"
            if not path.exists():
                q = urllib.parse.urlencode({"bbox": f"{te},{tn},{te + w},{tn + h}", "bboxSR": 26911, "imageSR": 26911,
                                            "size": f"{w},{h}", "format": "jpg", "f": "image"})
                for attempt in range(4):
                    try:
                        with urllib.request.urlopen(urllib.request.Request(f"{NAIP}?{q}", headers=UA), timeout=120) as r:
                            path.write_bytes(r.read())
                        break
                    except OSError:
                        if attempt == 3:
                            raise
                        time.sleep(5 * (attempt + 1))
            img[n1 - tn - h:n1 - tn, te - e0:te - e0 + w] = np.asarray(Image.open(path).convert("RGB"))
    img = img.astype(float)
    zz, xx = np.mgrid[Z[0]:Z[1], X[0]:X[1]] + 0.5
    e, n = from_scene(meta, xx, zz)
    c, r = np.clip(e - e0, 0, img.shape[1] - 1.001), np.clip(n1 - n, 0, img.shape[0] - 1.001)
    ci, ri = c.astype(int), r.astype(int)
    a, b = (c - ci)[..., None], (r - ri)[..., None]
    rgb = (img[ri, ci] * (1 - a) + img[ri, ci + 1] * a) * (1 - b) + (img[ri + 1, ci] * (1 - a) + img[ri + 1, ci + 1] * a) * b
    # Photo weight: 0 on the beach and in the water, 1 on land (above ~3.5 m, or over 120 m inland of the
    # row's MLLW shoreline, so low parks and parking lots behind the beach keep their photo too).
    h = coned(meta, xx, zz)
    shore = X[0] + np.argmax(h >= 0, axis=1)[:, None]
    w = np.maximum(np.clip((h - 2.5) / 1.0, 0, 1), np.clip((xx - shore - 100) / 20, 0, 1))
    for poly in polys:   # roofs use the photo too: never fade it inside a building
        xs, zs = zip(*poly)
        i0, i1 = int(max(min(xs) - X[0], 0)), int(min(max(xs) - X[0] + 1, X[1] - X[0]))
        j0, j1 = int(max(min(zs) - Z[0], 0)), int(min(max(zs) - Z[0] + 1, Z[1] - Z[0]))
        if i1 > i0 and j1 > j0:
            sub = w[j0:j1, i0:i1]
            sub[inside(xx[j0:j1, i0:i1], zz[j0:j1, i0:i1], poly)] = 1
    w = w[..., None]
    rgb = rgb * w + 255 * (1 - w)
    out = HERE / f"photo_{spot['id']}.jpg"
    Image.fromarray(rgb.astype(np.uint8)).save(out, quality=80, optimize=True)
    print(f"{spot['id']}: photo {rgb.shape[1]} x {rgb.shape[0]} px, {out.stat().st_size / 1e3:.0f} KB")


if __name__ == "__main__":
    CACHE.mkdir(parents=True, exist_ok=True)
    for spot in SPOTS:
        if len(sys.argv) == 1 or spot["id"] in sys.argv[1:]:
            meta = json.loads((HERE / f"scene_{spot['id']}.json").read_text())
            photo(spot, meta, buildings(spot, meta))
