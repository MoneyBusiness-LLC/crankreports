"""Compare the model with the Scripps Nearshore buoy over the past DAYS.
Uses hour 0 and hour 3 of each past GFS-Wave run (the model's best guess of "now"),
so this tests the offshore model + our refraction/exposure step, not forecast skill.
Usage: .venv/bin/python forecast/verify.py   -> prints stats, writes data/verify.json"""
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import sources
import surf

DAYS = 45
OUT = Path(__file__).parent.parent / "data" / "verify.json"
SCRIPPS = next(s for s in json.loads((Path(__file__).parents[2] / "spots.json").read_text()) if s["id"] == "scripps")

obs = sources.buoy()
now = datetime.now(timezone.utc)
cycle = now.replace(hour=now.hour // 6 * 6, minute=0, second=0, microsecond=0) - timedelta(days=DAYS)

rows = []
while cycle < now - timedelta(hours=6):
    for t, parts in sources.waves(cycle, [0, 3], *sources.WAVE_POINT):
        if t in obs:   # buoy reports at :00 and :30, so model hours match exactly
            rows.append({"time": t.isoformat(), "buoy_m": round(obs[t], 2),
                         "offshore_m": round(math.sqrt(sum(hs ** 2 for hs, *_ in parts)), 2),
                         "nearshore_m": round(surf.nearshore_hs(parts, SCRIPPS), 2)})
    cycle += timedelta(hours=6)

OUT.write_text(json.dumps(rows, indent=1))
print(f"{len(rows)} matched times, {rows[0]['time'][:16]} to {rows[-1]['time'][:16]}")
for key in ("offshore_m", "nearshore_m"):
    err = [r[key] - r["buoy_m"] for r in rows]
    bias = sum(err) / len(err)
    rmse = math.sqrt(sum(e * e for e in err) / len(err))
    ratio = sum(r["buoy_m"] for r in rows) / sum(r[key] for r in rows)
    print(f"{key:12s} bias {bias:+.2f} m   rmse {rmse:.2f} m   buoy/model {ratio:.2f}")
