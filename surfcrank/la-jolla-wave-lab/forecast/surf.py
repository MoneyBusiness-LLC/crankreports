"""Turn offshore wave partitions into breaking surf height at one beach ("spot").

Input: the wave model (GFS-Wave) describes the sea ~8 km offshore as a few "partitions",
separate wave trains that overlap, e.g. a long-period NW groundswell plus a short local
wind sea. Each partition is a tuple (Hs, T, dir_from, kind):
  Hs        significant wave height, m (average height of the biggest third of waves)
  T         mean period of the partition, s (time between wave crests). NOAA's files give
            the MEAN period, not the peak period a buoy reports; for a clean groundswell the
            two are close, for a broad, messy sea the mean is a bit shorter.
  dir_from  compass direction the waves come FROM, deg (270 = from due west)
  kind      "swell" or "wind sea" (a label only; the physics below doesn't use it)

Per partition (Hs, T, direction):
  1. Refraction over straight, parallel depth contours: the wave crest turns to face
     the beach and spreads out, so height drops by sqrt(cos(angle off the beach normal)).
  2. Exposure: Point La Jolla and the canyons shelter the beach from some directions.
     For now this is a hand-set window.
  3. Komar-Gaughan breaker formula: Hb = 0.39 g^(1/5) (T H0^2)^(2/5).
     Longer-period waves shoal more, so they break bigger for the same offshore height.
Partitions are independent wave trains, so their energies (H^2) add.

Each beach is described by a `spot` dict from surfcrank/spots.json:
  normal    direction the beach faces, deg (waves from here hit it head-on; Scripps 270)
  open      (lo, hi) GUESS: directions with a clear path to the beach
  taper     GUESS: degrees over which exposure fades to 0 outside `open`
  shelter   GUESS: extra height factor for what the window can't see, e.g. the
            Marine Room sits behind La Jolla Canyon's head (1.0 = none)
The examples below use the Scripps settings: normal 270, open 255-300, taper 30, shelter 1.
"""
import math

G = 9.81                      # gravity, m/s^2
RHO = 1025                    # seawater density, kg/m^3


def angle_between(a, b):
    """Smallest angle between two compass directions, 0-180 deg.

    Compass angles wrap around at 360, so plain subtraction can mislead:
    350 and 10 are 20 deg apart, not 340. The formula shifts the difference into
    the range -180..180 and takes its size.
        angle_between(350, 10)  -> 20
        angle_between(270, 300) -> 30
        angle_between(90, 270)  -> 180   (opposite directions)
    """
    return abs((a - b + 180) % 360 - 180)


def exposure(dir_from, spot):
    """Fraction of a swell's height (0-1) that gets past the headlands, by direction.

    A rough stand-in for the real coastline. Point La Jolla blocks the south and the
    coast curves to the north, so only a window of directions has a clear path.
        inside open (255-300 deg)        -> 1.0, fully open
        within taper (30 deg) outside it -> fades smoothly from 1 to 0 (cosine shape,
                                            so there is no sudden jump at the edges)
        further outside                  -> 0.0, fully blocked
    Examples: 280 -> 1.0, 310 -> 0.87, 240 -> 0.71, 220 -> 0.0.
    Both are guesses; at Scripps the buoy check suggested the window is too strict.
    """
    (lo, hi), taper = spot["open"], spot["taper"]
    # Inside the window: within half its width of its centre direction.
    if angle_between(dir_from, (lo + hi) / 2) <= (hi - lo) / 2:
        return 1.0
    # Outside: how many degrees past the nearer edge?
    gap = min(angle_between(dir_from, lo), angle_between(dir_from, hi))
    # cos(0) = 1 at the edge, cos(90 deg) = 0 at `taper` degrees past it.
    return math.cos(gap / taper * math.pi / 2) if gap < taper else 0.0


def nearshore(hs, dir_from, spot):
    """Height after refraction and sheltering, before shoaling/breaking (m).

    theta is the angle between where the swell comes from and straight out from the
    beach (spot["normal"], 270 at Scripps). A swell hitting the beach at an angle bends as it reaches shallow water
    (the inshore end of each crest slows first), so the crest turns to face the beach.
    Turning spreads the same energy along a longer stretch of coast, so the height drops.
    For straight, parallel depth contours that factor is sqrt(cos(theta)):
        theta = 0  deg (from 270)          -> x 1.00
        theta = 30 deg (from 240 or 300)   -> x 0.93
        theta = 60 deg (from 210 or 330)   -> x 0.71
        theta >= 90 deg                    -> 0, the swell is heading out to sea
    Then multiply by exposure() for the headlands and by spot["shelter"].
    Example: nearshore(1.0, 300) -> 1.0 x 0.93 x 1.0  = 0.93 m
             nearshore(1.0, 240) -> 1.0 x 0.93 x 0.71 = 0.66 m
    The result is the "deep-water equivalent" height H0 that the breaker formula expects.
    """
    theta = math.radians(angle_between(dir_from, spot["normal"]))
    if theta >= math.pi / 2:
        return 0.0                                    # travelling away from the beach
    return hs * math.sqrt(math.cos(theta)) * exposure(dir_from, spot) * spot["shelter"]


def breaking_height(hs, period, dir_from, spot):
    """Significant breaking height (m) for one partition: Komar-Gaughan (1972).

        Hb = 0.39 * g^(1/5) * (T * H0^2)^(2/5)

    As a wave runs into shallow water it slows and grows taller (shoaling), until it
    breaks at roughly 0.8 x the water depth. This empirical formula, fitted to lab and
    field data, jumps straight from the offshore wave (H0, T) to the height at breaking:
      - Hb grows with H0^0.8: double the offshore height -> 1.74x the surf.
      - Hb grows with T^0.4: longer-period swell carries more energy per metre of
        height and shoals more, so a 16 s swell breaks bigger than an 8 s swell of
        the same offshore height.
    Units work out to metres: (m/s^2)^0.2 * (s * m^2)^0.4 = m.
    The formula was fitted with a single representative period; we pass each partition's
    mean period, which for a broad sea is slightly shorter (so slightly smaller surf).
    Example: 1 m from due west at 12 s -> 1.66 m breakers; at 16 s -> 1.87 m.
    """
    return 0.39 * G ** 0.2 * (period * nearshore(hs, dir_from, spot) ** 2) ** 0.4


def nearshore_hs(parts, spot):
    """Total Hs just outside the surf zone (m), e.g. at the 41 m-deep Scripps buoy.

    Used only by verify.py to compare with the buoy. It applies refraction and
    exposure to each partition but not breaking (the buoy is outside the surf zone),
    then combines partitions the same way as surf(): energies add, so
    total = sqrt(H1^2 + H2^2 + ...). `_` skips the period and `*_` the kind label.
    """
    return math.sqrt(sum(nearshore(hs, d, spot) ** 2 for hs, _, d, *_ in parts))


def surf(parts, spot):
    """Total and per-partition breaking height (m). This is what run.py calls.

    Wave energy is proportional to height squared, and independent wave trains add
    their energies, not their heights. Two 1 m swells make about 1.41 m of sea, not 2 m:
        total = sqrt(Hb1^2 + Hb2^2 + ...)
    Returns (total, [Hb for each partition]); run.py shows the per-partition list as
    "swells" so you can see which swell makes the surf.
    Example: surf([(1.0, 12, 270, "swell"), (0.5, 8, 290, "wind sea")], scripps) -> (1.84, [1.66, 0.79]).
    run.py reports total as the low end of the surf range and 1.27 x total as the high
    end (in a typical sea the biggest 10% of waves are ~1.27x the significant height).
    """
    per = [breaking_height(hs, t, d, spot) for hs, t, d, *_ in parts]
    return math.sqrt(sum(h * h for h in per)), per


def runup(parts, spot, slope):
    """How high the wash runs up the beach above the still tide level (m): Stockdon et al. (2006).

    Breaking waves push water up the beach face. The top 2% of uprushes reach
        R2 = 1.1 * (0.35 * slope * sqrt(H0 * L0) + 0.5 * sqrt(H0 * L0 * (0.563 * slope^2 + 0.004)))
    H0  deep-water-equivalent height reaching this beach: nearshore() of every partition,
        energies combined
    L0  deep-water wavelength, g T^2 / (2 pi), for the period of the biggest partition
    slope  the beach face (rise / run); the Marine Room's is very flat, ~1:37
    The first term is the wave set-up and swash riding up the slope; the second is the
    slow "surf beat" surging that dominates on flat, dissipative beaches.
    Add the tide to get the highest water level, e.g. to see if wash reaches the Marine
    Room alley. Example: 0.3 m from 290 deg at 12 s, slope 0.027, shelter 1 -> 0.38 m.
    """
    near = [(nearshore(hs, d, spot), t) for hs, t, d, *_ in parts]
    if not near:
        return 0.0
    h0 = math.sqrt(sum(h * h for h, _ in near))
    l0 = G * max(near)[1] ** 2 / (2 * math.pi)           # period of the biggest partition
    return 1.1 * (0.35 * slope * math.sqrt(h0 * l0) + 0.5 * math.sqrt(h0 * l0 * (0.563 * slope ** 2 + 0.004)))


def wave_power(hs, period):
    """Offshore wave power of one partition, kW per metre of wave crest.

    The energy the swell carries toward the coast each second, for every metre along
    the crest (deep water, before any sheltering or breaking):
        P = rho * g^2 / (64 * pi) * Hs^2 * Te      (W/m)  ~= 0.49 * Hs^2 * Te  kW/m
    Energy grows with height squared, and longer-period waves travel faster, so they
    deliver it faster: power rises with Hs^2 x period. That's why a small long-period
    groundswell can hit harder than a bigger short-period wind swell.
    Te is the "energy period", a kind of mean period. We use the partition's mean period
    from NOAA directly as Te (close enough for a single swell; within ~10%).
    Example: 1 m at 12 s -> 5.9 kW/m; 2 m at 16 s -> 31 kW/m.
    Unlike heights, powers of separate partitions simply add.
    """
    return RHO * G ** 2 / (64 * math.pi) * hs ** 2 * period / 1000


def wind_type(dir_from, spot):
    """Label the wind relative to the beach: onshore, offshore, cross or calm.

    dir_from is where the wind blows FROM (NWS convention). The beach faces spot["normal"]
    (west, 270, at Scripps), so:
        from the ocean (within 45 deg of the normal) -> "onshore": pushes waves over and
                                                 roughs them up, usually bad
        from land (within 45 deg of the opposite)      -> "offshore": holds the faces up,
                                                 clean surf, usually best
        anything in between                   -> "cross"
        None (NWS reports no direction)       -> "calm"
    """
    if dir_from is None:
        return "calm"
    d = angle_between(dir_from, spot["normal"])   # 0 = straight off the ocean, 180 = off the land
    return "onshore" if d < 45 else "offshore" if d > 135 else "cross"
