"""Shared helpers for the terrain grids (UTM zone 11N, NAD83; elevations m NAVD88)."""
import math
from pathlib import Path

import numpy as np
import tifffile

TERRAIN = Path(__file__).parent.parent / "data" / "terrain"


def to_utm(lon, lat, zone=11):
    """Lon/lat (deg, numbers or numpy arrays) -> UTM easting/northing (m). Transverse Mercator series (Snyder 1987)."""
    a, f, k0 = 6378137.0, 1 / 298.257222101, 0.9996          # GRS80 ellipsoid (NAD83)
    e2 = f * (2 - f)
    ep2 = e2 / (1 - e2)
    p = np.radians(lat)
    A = np.cos(p) * np.radians(lon - (6 * zone - 183))
    N = a / np.sqrt(1 - e2 * np.sin(p) ** 2)
    T, C = np.tan(p) ** 2, ep2 * np.cos(p) ** 2
    M = a * ((1 - e2 / 4 - 3 * e2**2 / 64 - 5 * e2**3 / 256) * p
             - (3 * e2 / 8 + 3 * e2**2 / 32 + 45 * e2**3 / 1024) * np.sin(2 * p)
             + (15 * e2**2 / 256 + 45 * e2**3 / 1024) * np.sin(4 * p)
             - 35 * e2**3 / 3072 * np.sin(6 * p))
    x = 500000 + k0 * N * (A + (1 - T + C) * A**3 / 6 + (5 - 18 * T + T * T + 72 * C - 58 * ep2) * A**5 / 120)
    y = k0 * (M + N * np.tan(p) * (A * A / 2 + (5 - T + 9 * C + 4 * C * C) * A**4 / 24
                                     + (61 - 58 * T + T * T + 600 * C - 330 * ep2) * A**6 / 720))
    return x, y


def load(name):
    """Read one of our GeoTIFFs -> (elevation array, x0, y0, cell). x0, y0 = top-left corner."""
    with tifffile.TiffFile(TERRAIN / name) as tif:
        page = tif.pages[0]
        x0, y0 = page.tags["ModelTiepointTag"].value[3:5]
        return page.asarray().astype(float), x0, y0, page.tags["ModelPixelScaleTag"].value[0]


def scene_axes(meta):
    """Origin (e0, n0) and unit vectors of a scene's x and z axes in UTM, from its scene_<id>.json."""
    a = math.radians(meta["normal"])
    xe, xn = -math.sin(a), -math.cos(a)        # +x: inland, against the beach normal
    return meta["origin_utm11n"], (xe, xn), (xn, -xe)


def to_scene(meta, e, n):
    """UTM (numbers or arrays) -> scene x, z."""
    (e0, n0), (xe, xn), (ze, zn) = scene_axes(meta)
    return (e - e0) * xe + (n - n0) * xn, (e - e0) * ze + (n - n0) * zn


def from_scene(meta, x, z):
    """Scene x, z -> UTM easting, northing."""
    (e0, n0), (xe, xn), (ze, zn) = scene_axes(meta)
    return e0 + x * xe + z * ze, n0 + x * xn + z * zn


def lonlat_box(spot, meta, xs, zs, pad=0.002):
    """(west, south, east, north) around scene rectangle xs x zs, padded by pad degrees.
    Corners are taken relative to the spot's anchor with a flat-earth approximation (fine at this size)."""
    lat0, lon0 = spot["scene"]["anchor"]
    ea, na = to_utm(lon0, lat0)
    corners = [from_scene(meta, x, z) for x in xs for z in zs]
    lats = [lat0 + (n - na) / 110574 for _, n in corners]
    lons = [lon0 + (e - ea) / (111320 * math.cos(math.radians(lat0))) for e, _ in corners]
    return min(lons) - pad, min(lats) - pad, max(lons) + pad, max(lats) + pad
