# La Jolla Shores surf forecast — project brief

Goal: a commercial, multi-day surf forecast system (Surfline-style), starting with one beach, La Jolla Shores (San Diego), plus a 3D wave visualization driven by the forecast.

## Current state
- `index.html` — "wave lab": a single-file Three.js (r128, cdnjs) prototype. Sliders for swell height/period/direction, tide, wind, sandbar, beach profile, vertical exaggeration. Views: Beach cam (default), Side, Aerial, Under pier, Offshore. Dawn/Noon/Sunset lighting.
- Physics per vertex: linear dispersion (Fenton–McKee approximation), Snell refraction, energy-flux shoaling, depth-limited breaking at H = 0.78·h, post-break bore decay, Iribarren number → spilling/plunging/surging, which controls the forward "lean" of the crest (curl).
- Bottom profile is idealized: Dean profile h = A·x^(2/3) plus a Gaussian sandbar. Beach faces ~west (270°). Scene axes: +x = east (land), -x = offshore, +y up, z = south (north is -z).
- Scripps Pier modeled at real length 1,084 ft (330 m), bents ~10 m apart, square piles, deck height ~7.5 m (estimate — verify).
- Backdrop hills/buildings are placeholders.
- Wave lab "Now" mode: forecast interpolated to the current minute (surf lo/hi, hourly tide, wind; dominant swell's period/direction from the nearest hour), refreshed every 5 min, forecast refetched every 30 min. The scene's own physics is calibrated by bisection on offshore height so its breaking height (sub-grid interpolated break point) equals the forecast surf low; readout shows the forecast range (scene value in its tooltip). `?embed` shows only the 3D view + stats. Stats row: surf height (forecast), swell period (+direction), break zone, wind conditions. Under it, a dropdown (closed by default) with tide, wind and a table of every wave component (swell / wind sea) of the nearest forecast hour: offshore height, mean period, direction, surf contribution, wave power. Drawn component = biggest-surf one with period ≥ 8 s (fallback: biggest overall); the scene still matches total forecast surf. In embed mode the 3D view has a fixed aspect ratio (2.15:1, min 300 px) and the lab posts its height to the parent page, which resizes the iframe.
- Surfcrank page (`../index.html`, served at crankreports.com/surfcrank via GitHub Pages from main): wave lab iframe (3 cols), 7-day forecast uPlot chart with hourly tide and a now-line (2 cols), CDIP buoy now (1 col); data table and map below.
- Deploy: `.github/workflows/surf-forecast.yml` runs `forecast/run.py` every 3 h (15 past, UTC) and pushes `forecast.json` + `archive/<cycle>.json` to the `surf-data` branch (main needs code-owner review, so data never goes to main). Pages read `https://raw.githubusercontent.com/MoneyBusiness-LLC/crankreports/surf-data/forecast.json`, falling back to local `data/forecast.json` for development. `data/` is gitignored.
- `forecast/` — minimal forecast pipeline (user wants every part understandable: keep it simple and concise). `sources.py` fetches GFS-Wave wcoast 0.16° (AWS mirror, point 32.833,-117.333, 3 swell partitions + wind sea), CO-OPS tide, NWS hourly wind; `surf.py` = sqrt(cos θ) refraction × hand-set exposure window (guess) → Komar–Gaughan per partition, energies summed; GFS-Wave partition periods are MEAN periods ("Mean period of total swell"), not peak; JSON key `tp_s` kept for compatibility. `surf.wave_power` = rho g²/(64π)·Hs²·T using the mean period as Te, kW/m offshore (per swell + hourly total in forecast.json). Partitions carry a 4th field `kind` ("swell"/"wind sea"). `run.py` writes `data/forecast.json` + `data/archive/<cycle>.json`. Run: `.venv/bin/python forecast/run.py` (~80 s). No buoy correction yet.
- `forecast/verify.py` compares past GFS-Wave hour-0/3 against CDIP 201p1 (Scripps Nearshore, 41 m; same OPeNDAP ASCII method as `../index.html`). First result (Dec 4–10 2026, 56 pts): buoy/model ≈ 1.34 for raw offshore Hs, 1.51 after our refraction+exposure — model under-predicts, timing good, exposure window likely too strict.

- `terrain/crop.py` shrinks the CoNED 1 m topobathy (UTM 11N NAD83, m NAVD88, gap-free; download covers ~Del Mar to Point La Jolla, 468498–477846 E, 3633373–3644670 N) into `data/terrain/near_1m.tif` (beach/surf zone/canyon heads/buoy, 37 MB) and `data/terrain/area_10m.tif` (whole area, 2.7 MB). Uses tifffile + hand-written UTM conversion: Intel Mac + Python 3.14 has no wheels for rasterio/pyproj (no GDAL/PROJ installed). DEM depth at buoy 201 = 46 m (CDIP says 41 m). `terrain/geo.py` = shared UTM + GeoTIFF loader.
- Ray tracing (backward rays over `area_10m.tif`) was tried on 2026-12-10 and removed: pure ray theory over-sheltered the buoy (buoy/model 1.77 vs 1.13 raw, error growing with period). Forecast is back on the simple model. `sources.waves` caches parsed partitions in `data/cache/`. Next buoy comparison waits until CDIP licensing is worked out.

## Planned forecast pipeline
1. Offshore input: NOAA GFS-Wave / WAVEWATCH III (public domain) + ECMWF open data (CC-BY-4.0, commercial OK with attribution).
2. Correction: compare model hour-0 with buoys; decay the error over 1–3 days; then statistical bias correction (MOS) by direction/period/lead time; later per-spectral-band correction or Kalman filter; ML once ≥1 year of paired data.
3. Nearshore transform: own refraction model or SWAN over real bathymetry (La Jolla & Scripps canyons matter).
4. Surf height via breaker formula (e.g. Komar–Gaughan); tide from NOAA CO-OPS La Jolla 9410230; wind from NWS/HRRR.
5. Log every forecast vs. observation from day one (Supabase is connected and could store this).

## Licensing notes (commercial use)
- Open-Meteo free tier is non-commercial only → paid plan needed.
- CDIP (Scripps) buoy/MOP data: no explicit commercial license found → email CDIP before relying on it.
- NOAA/USGS/USDA data are public domain. OSM is ODbL (attribution). Google Photorealistic 3D Tiles forbid caching → avoid as a foundation.
- Not legal advice; have a lawyer review before launch.

## Scheduling
- Full model run every 6 h (after GFS/ECMWF cycles); light hourly update (buoy correction + HRRR wind); guaranteed run ~4:30–5:00 a.m. Pacific.
- GitHub Actions cron is fine to start: runs can be delayed/dropped, scheduled workflows disable after 60 days of inactivity in public repos, 6 h job limit. Add monitoring or an external trigger.
- Output `forecast.json`; static HTML frontend reads it.

## Next steps
1. Real terrain: USGS 3DEP lidar (0.5–1 m, public domain) + USGS CoNED / NOAA CUDEM topobathy for the seafloor and canyon; NAIP aerial imagery draped on land; OSM building footprints. Bake into a heightmap + texture + buildings file shipped with the page.
2. Replace the idealized profile in the wave physics with the real bathymetry.
3. Connect wave lab inputs to `forecast.json` with a time scrubber; render multiple swell partitions.
4. Python pipeline repo + GitHub Actions workflow.
