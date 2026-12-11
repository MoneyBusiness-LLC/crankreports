"""Turn offshore wave partitions into breaking surf height at La Jolla Shores.

Per partition (Hs, Tp, direction):
  1. Refraction over straight, parallel depth contours: the wave crest turns to face
     the beach and spreads out, so height drops by sqrt(cos(angle off the beach normal)).
  2. Exposure: Point La Jolla and the canyons shelter the beach from some directions.
     For now this is a hand-set window.
  3. Komar-Gaughan breaker formula: Hb = 0.39 g^(1/5) (T H0^2)^(2/5).
     Longer-period waves shoal more, so they break bigger for the same offshore height.
Partitions are independent wave trains, so their energies (H^2) add.
"""
import math

G = 9.81
BEACH_NORMAL = 270            # beach faces west: waves from 270 deg hit it head-on
OPEN = (255, 300)             # GUESS: directions with a fully open path to the beach
TAPER = 30                    # GUESS: degrees over which exposure fades to 0 outside OPEN


def angle_between(a, b):
    """Smallest angle between two compass directions, 0-180 deg."""
    return abs((a - b + 180) % 360 - 180)


def exposure(dir_from):
    lo, hi = OPEN
    if angle_between(dir_from, (lo + hi) / 2) <= (hi - lo) / 2:
        return 1.0
    gap = min(angle_between(dir_from, lo), angle_between(dir_from, hi))
    return math.cos(gap / TAPER * math.pi / 2) if gap < TAPER else 0.0


def nearshore(hs, dir_from):
    """Height after refraction and sheltering, before shoaling/breaking (m)."""
    theta = math.radians(angle_between(dir_from, BEACH_NORMAL))
    if theta >= math.pi / 2:
        return 0.0                                    # travelling away from the beach
    return hs * math.sqrt(math.cos(theta)) * exposure(dir_from)


def breaking_height(hs, tp, dir_from):
    """Significant breaking height (m) for one partition."""
    return 0.39 * G ** 0.2 * (tp * nearshore(hs, dir_from) ** 2) ** 0.4


def nearshore_hs(parts):
    """Total Hs just outside the surf zone (m), e.g. at the 41 m-deep Scripps buoy."""
    return math.sqrt(sum(nearshore(hs, d) ** 2 for hs, _, d in parts))


def surf(parts):
    """Total and per-partition breaking height (m)."""
    per = [breaking_height(*p) for p in parts]
    return math.sqrt(sum(h * h for h in per)), per


def wind_type(dir_from):
    if dir_from is None:
        return "calm"
    d = angle_between(dir_from, BEACH_NORMAL)
    return "onshore" if d < 45 else "offshore" if d > 135 else "cross"
