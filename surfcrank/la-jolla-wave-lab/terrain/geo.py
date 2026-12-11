"""Shared helpers for the terrain grids (UTM zone 11N, NAD83; elevations m NAVD88)."""
import math
from pathlib import Path

import tifffile

TERRAIN = Path(__file__).parent.parent / "data" / "terrain"


def to_utm(lon, lat, zone=11):
    """Lon/lat (deg) -> UTM easting/northing (m). Transverse Mercator series (Snyder 1987)."""
    a, f, k0 = 6378137.0, 1 / 298.257222101, 0.9996          # GRS80 ellipsoid (NAD83)
    e2 = f * (2 - f)
    ep2 = e2 / (1 - e2)
    p = math.radians(lat)
    A = math.cos(p) * math.radians(lon - (6 * zone - 183))
    N = a / math.sqrt(1 - e2 * math.sin(p) ** 2)
    T, C = math.tan(p) ** 2, ep2 * math.cos(p) ** 2
    M = a * ((1 - e2 / 4 - 3 * e2**2 / 64 - 5 * e2**3 / 256) * p
             - (3 * e2 / 8 + 3 * e2**2 / 32 + 45 * e2**3 / 1024) * math.sin(2 * p)
             + (15 * e2**2 / 256 + 45 * e2**3 / 1024) * math.sin(4 * p)
             - 35 * e2**3 / 3072 * math.sin(6 * p))
    x = 500000 + k0 * N * (A + (1 - T + C) * A**3 / 6 + (5 - 18 * T + T * T + 72 * C - 58 * ep2) * A**5 / 120)
    y = k0 * (M + N * math.tan(p) * (A * A / 2 + (5 - T + 9 * C + 4 * C * C) * A**4 / 24
                                     + (61 - 58 * T + T * T + 600 * C - 330 * ep2) * A**6 / 720))
    return x, y


def load(name):
    """Read one of our GeoTIFFs -> (elevation array, x0, y0, cell). x0, y0 = top-left corner."""
    with tifffile.TiffFile(TERRAIN / name) as tif:
        page = tif.pages[0]
        x0, y0 = page.tags["ModelTiepointTag"].value[3:5]
        return page.asarray().astype(float), x0, y0, page.tags["ModelPixelScaleTag"].value[0]
