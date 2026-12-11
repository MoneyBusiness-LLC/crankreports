"""Build forecast.json for La Jolla Shores.  Usage: .venv/bin/python forecast/run.py
Writes to data/ (or to $FORECAST_OUT, which the GitHub Action uses)."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import sources
import surf

HOURS = range(0, 169, 3)            # 7 days, every 3 h
FT = 3.281                           # m -> ft
OUT = Path(os.environ.get("FORECAST_OUT", Path(__file__).parent.parent / "data"))

cycle = sources.latest_cycle(HOURS[-1])
waves = sources.waves(cycle, HOURS, *sources.WAVE_POINT)
tide = sources.tide(cycle, HOURS[-1] + 1)
wind = sources.wind(*sources.BEACH)

hours = []
for t, parts in waves:
    total, per = surf.surf(parts)
    w = wind.get(t)
    hours.append({
        "time": t.isoformat(),
        # Hb is the average of the biggest third of breakers; ~1.27x that is the biggest 10%.
        "surf_ft": [round(total * FT, 1), round(total * 1.27 * FT, 1)],
        # "tp_s" holds each partition's MEAN period (NOAA gives mean, not peak); the key name stays for the pages.
        "swells": [{"kind": kind, "hs_ft": round(hs * FT, 1), "tp_s": round(t, 1), "dir": round(d),
                    "surf_ft": round(hb * FT, 1), "power_kw_m": round(surf.wave_power(hs, t), 1)}
                   for (hs, t, d, kind), hb in zip(parts, per)],
        "power_kw_m": round(sum(surf.wave_power(hs, t) for hs, t, *_ in parts), 1),   # offshore, all swells
        "tide_ft": tide.get(t),
        "wind": w and {"mph": round(w[0]), "dir": w[1], "type": surf.wind_type(w[1])},
    })

forecast = {"spot": "La Jolla Shores", "model_run": cycle.isoformat(),
            "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "hours": hours,
            "tide_hourly": [{"time": t.isoformat(), "ft": round(ft, 2)} for t, ft in sorted(tide.items())]}
(OUT / "archive").mkdir(parents=True, exist_ok=True)
for path in (OUT / "forecast.json", OUT / "archive" / f"{cycle:%Y%m%d%H}.json"):
    path.write_text(json.dumps(forecast, indent=1))
print(f"model run {cycle:%Y-%m-%d %HZ}: wrote {len(hours)} hours to {OUT / 'forecast.json'}")
