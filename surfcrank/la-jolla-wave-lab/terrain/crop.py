"""Shrink the CoNED topobathy DEM (USGS, public domain) to what the model needs:
  data/terrain/near_1m.tif   1 m grid around the beach, surf zone, pier, canyon heads, buoy
  data/terrain/area_10m.tif  whole download averaged to 10 m (offshore refraction, 3D backdrop)
Elevations are meters relative to NAVD88 (negative = below), grid is UTM zone 11N (NAD83).
Usage: .venv/bin/python terrain/crop.py data/raw/coned/<file>.tiff"""
import sys

import numpy as np
import tifffile

from geo import TERRAIN as OUT, to_utm

NEAR = (-117.275, 32.845, -117.236, 32.885)   # lon/lat box: west, south, east, north


def save(path, z, x0, y0, cell, geokeys):
    """Write a compressed GeoTIFF; x0, y0 = UTM of the top-left corner."""
    tifffile.imwrite(path, z.astype(np.float32), compression="zlib", predictor=3, extratags=[
        (33550, "d", 3, (cell, cell, 0.0)),                  # ModelPixelScale
        (33922, "d", 6, (0.0, 0.0, 0.0, x0, y0, 0.0)),       # ModelTiepoint
        *geokeys])                                           # coordinate system, copied
    print(f"{path.name}: {z.shape[1]} x {z.shape[0]} cells, {path.stat().st_size / 1e6:.1f} MB")


with tifffile.TiffFile(sys.argv[1]) as tif:
    page = tif.pages[0]
    z = page.asarray()
    cell = page.tags["ModelPixelScaleTag"].value[0]
    x0, y0 = page.tags["ModelTiepointTag"].value[3:5]
    geokeys = [(t.code, t.dtype, t.count, t.value) for t in page.tags.values()
               if t.name in ("GeoKeyDirectoryTag", "GeoDoubleParamsTag", "GeoAsciiParamsTag")]
assert cell == 1.0 and not (z < -1e30).any(), "expected a gap-free 1 m grid"
OUT.mkdir(parents=True, exist_ok=True)

# Nearshore box at full resolution.
(xw, ys), (xe, yn) = to_utm(*NEAR[:2]), to_utm(*NEAR[2:])
c0, c1 = max(0, int(xw - x0)), min(z.shape[1], int(xe - x0))
r0, r1 = max(0, int(y0 - yn)), min(z.shape[0], int(y0 - ys))
save(OUT / "near_1m.tif", z[r0:r1, c0:c1], x0 + c0, y0 - r0, 1.0, geokeys)

# Whole area, each 10 x 10 block of cells averaged into one.
n = 10
h, w = z.shape[0] // n * n, z.shape[1] // n * n
save(OUT / "area_10m.tif", z[:h, :w].reshape(h // n, n, w // n, n).mean(axis=(1, 3)), x0, y0, 10.0, geokeys)
