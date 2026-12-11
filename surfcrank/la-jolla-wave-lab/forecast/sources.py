"""Fetch raw inputs: offshore waves (NOAA GFS-Wave), tide (NOAA CO-OPS), wind (NWS),
and observations from the CDIP Scripps Nearshore buoy (201p1, 41 m deep, ~1 km off the pier).
All times are UTC datetimes. NOAA/NWS data are public domain; CDIP's commercial terms are
unconfirmed, so the buoy is used only for checking the model for now."""
import json
import math
import tempfile
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cfgrib
import xarray as xr

xr.set_options(use_new_combine_kwarg_defaults=True)

WAVE_POINT = (32.8333, -117.3333)   # nearest GFS-Wave ocean grid point, ~8 km W of the beach
BEACH = (32.8665, -117.2546)        # Scripps Pier
UA = {"User-Agent": "surf-forecast-dev"}
GFS = ("https://noaa-gfs-bdp-pds.s3.amazonaws.com/gfs.{c:%Y%m%d}/{c:%H}/wave/gridded/"
       "gfswave.t{c:%H}z.wcoast.0p16.f{h:03d}.grib2")
CACHE = Path(__file__).parent.parent / "data" / "cache"   # past model hours never change
COMPASS = "N NNE NE ENE E ESE SE SSE S SSW SW WSW W WNW NW NNW".split()


def _get(url, method="GET"):
    req = urllib.request.Request(url, headers=UA, method=method)
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def latest_cycle(last_hour):
    """Newest GFS-Wave run (00/06/12/18 UTC) whose output is complete up to last_hour."""
    now = datetime.now(timezone.utc)
    cycle = now.replace(hour=now.hour // 6 * 6, minute=0, second=0, microsecond=0)
    for _ in range(4):
        try:
            _get(GFS.format(c=cycle, h=last_hour), method="HEAD")
            return cycle
        except Exception:
            cycle -= timedelta(hours=6)
    raise RuntimeError("no complete GFS-Wave cycle in the last 24 h")


def waves(cycle, hours, lat, lon):
    """For each forecast hour: (time, [(Hs m, mean period s, dir_from deg, kind), ...]) at the grid point.
    Partitions = up to 3 swells (kind "swell") + the local wind sea (kind "wind sea")."""
    out = []
    CACHE.mkdir(parents=True, exist_ok=True)
    for h in hours:
        cached = CACHE / f"gfswave_{cycle:%Y%m%d%H}_f{h:03d}_{lat}_{lon}.json"
        if cached.exists():
            out.append((cycle + timedelta(hours=h), [tuple(x) for x in json.loads(cached.read_text())]))
            continue
        with tempfile.NamedTemporaryFile(suffix=".grib2") as f:
            f.write(_get(GFS.format(c=cycle, h=h)))
            f.flush()
            dss = cfgrib.open_datasets(f.name, backend_kwargs={"indexpath": ""})
            p = xr.merge(dss).sel(latitude=lat, longitude=lon % 360, method="nearest")
            parts = [(p.shts[i], p.mpts[i], p.swdir[i], "swell") for i in range(3)]
            parts.append((p.shww, p.mpww, p.wvdir, "wind sea"))
            parts = [(float(h), float(t), float(d), kind) for h, t, d, kind in parts]
            parts = [x for x in parts if not math.isnan(x[0]) and x[0] > 0.05]
        cached.write_text(json.dumps(parts))
        out.append((cycle + timedelta(hours=h), parts))
    return out


def tide(start, hours, station="9410230"):
    """Hourly predicted tide, feet above MLLW."""
    url = ("https://api.tidesandcurrents.noaa.gov/api/prod/datagetter?product=predictions"
           f"&station={station}&datum=MLLW&units=english&time_zone=gmt&interval=h"
           f"&begin_date={start:%Y%m%d %H:%M}&range={hours}&format=json").replace(" ", "%20")
    return {datetime.strptime(p["t"], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc): float(p["v"])
            for p in json.loads(_get(url))["predictions"]}


def wind(lat, lon):
    """NWS hourly forecast (~7 days): {time: (speed mph, dir_from deg)}."""
    point = json.loads(_get(f"https://api.weather.gov/points/{lat},{lon}"))
    periods = json.loads(_get(point["properties"]["forecastHourly"]))["properties"]["periods"]
    out = {}
    for p in periods:
        t = datetime.fromisoformat(p["startTime"]).astimezone(timezone.utc)
        speeds = [int(s) for s in p["windSpeed"].split() if s.isdigit()]  # "5 to 10 mph"
        d = p["windDirection"]                                              # "" when calm
        out[t] = (sum(speeds) / len(speeds), COMPASS.index(d) * 22.5 if d else None)
    return out


def buoy(station="201p1"):
    """Buoy significant wave height: {time: Hs m}, good readings only (~last 50 days).
    Reads CDIP's OPeNDAP ASCII output: a header, a row of dashes, then blocks of
    "name[count]" followed by comma-separated values."""
    url = (f"https://thredds.cdip.ucsd.edu/thredds/dodsC/cdip/realtime/{station}_rt.nc.ascii"
           "?waveTime,waveHs,waveFlagPrimary")
    body = _get(url).decode().split("-" * 20)[-1].lstrip("-")
    cols = {}
    for block in body.strip().split("\n\n"):
        name, values = block.split("\n", 1)
        cols[name.split("[")[0]] = [float(v) for v in values.split(",")]
    return {datetime.fromtimestamp(t, timezone.utc): hs
            for t, hs, flag in zip(cols["waveTime"], cols["waveHs"], cols["waveFlagPrimary"])
            if flag == 1 and hs >= 0}
