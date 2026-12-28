"""Build forecast.json for every beach in surfcrank/spots.json.  Usage: .venv/bin/python forecast/run.py
Writes data/<spot id>/forecast.json and data/<spot id>/archive/<model run>.json (or under
$FORECAST_OUT, which the GitHub Action uses). Scripps is also written to data/forecast.json,
the old single-beach location, so pages cached before the move keep working."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import sources
import surf

HOURS = range(0, 169, 3)            # 7 days, every 3 h
FT = 3.281                           # m -> ft
OUT = Path(os.environ.get("FORECAST_OUT", Path(__file__).parent.parent / "data"))
SPOTS = json.loads((Path(__file__).parents[2] / "spots.json").read_text())

cycle = sources.latest_cycle(HOURS[-1])
tide = sources.tide(cycle, HOURS[-1] + 1)        # one tide station (La Jolla) serves every beach so far
waves = {}                                       # wave-model point -> partitions, fetched once each


def build(spot):
    """One beach's forecast: surf from each wave partition, plus tide, wind and (if set) the alley."""
    point = tuple(spot["wave_point"])
    if point not in waves:
        waves[point] = sources.waves(cycle, HOURS, *point)
    wind = sources.wind(spot["lat"], spot["lon"])
    alley = spot.get("alley")
    hours = []
    for t, parts in waves[point]:
        total, per = surf.surf(parts, spot)
        w = wind.get(t)
        hour = {
            "time": t.isoformat(),
            # Hb is the average of the biggest third of breakers; ~1.27x that is the biggest 10%.
            "surf_ft": [round(total * FT, 1), round(total * 1.27 * FT, 1)],
            # "tp_s" holds each partition's MEAN period (NOAA gives mean, not peak); the key name stays for the pages.
            "swells": [{"kind": kind, "hs_ft": round(hs * FT, 1), "tp_s": round(tp, 1), "dir": round(d),
                        "surf_ft": round(hb * FT, 1), "power_kw_m": round(surf.wave_power(hs, tp), 1)}
                       for (hs, tp, d, kind), hb in zip(parts, per)],
            "power_kw_m": round(sum(surf.wave_power(hs, tp) for hs, tp, *_ in parts), 1),   # offshore, all swells
            "tide_ft": tide.get(t),
            "wind": w and {"mph": round(w[0]), "dir": w[1], "type": surf.wind_type(w[1], spot)},
        }
        if alley:   # wash run-up on the beach face; the page adds the hourly tide to judge the alley
            hour["runup_ft"] = round(surf.runup(parts, spot, alley["slope"]) * FT, 2)
        hours.append(hour)
    return {"spot": spot["name"], "id": spot["id"], "model_run": cycle.isoformat(),
            "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "hours": hours,
            "tide_hourly": [{"time": t.isoformat(), "ft": round(ft, 2)} for t, ft in sorted(tide.items())],
            **({"alley": alley} if alley else {})}


for spot in SPOTS:
    forecast = json.dumps(build(spot), indent=1)
    folder = OUT / spot["id"]
    (folder / "archive").mkdir(parents=True, exist_ok=True)
    paths = [folder / "forecast.json", folder / "archive" / f"{cycle:%Y%m%d%H}.json"]
    if spot["id"] == "scripps":
        paths.append(OUT / "forecast.json")
    for path in paths:
        path.write_text(forecast)
    print(f"{spot['name']}: model run {cycle:%Y-%m-%d %HZ}, wrote {folder / 'forecast.json'}")
