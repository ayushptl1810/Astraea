# Astraea: oil-spill detection and vessel attribution

Smart India Hackathon 2026 project (problem statement SIH26143). Astraea takes a Sentinel-1 radar scene and works through the whole incident: it finds the slick, works out which ship (if any) most likely caused it, forecasts where the oil goes next, recommends a response, and packages the result as evidence.

**Live demo:** https://astraea-sih-26.vercel.app · **API:** https://sih26-147.onrender.com (free Render tier, so the first request after idle is slow)

## What was built

The system is a six-stage backend pipeline behind a FastAPI service, with a Next.js and MapLibre frontend on top. Each stage reads the previous stage's output and writes its own, so an incident is a folder of inspectable artifacts from raw satellite scene to evidence packet.

1. **Spill detection.** The Sentinel-1 scene is calibrated and noise-filtered, then a dark-spot detector (or an optional U-Net) proposes slick candidates. Lookalikes are rejected: wind-sheltered calm water by a land-shelter rule, harbour and breakwater water by an OpenStreetMap filter, and low-confidence shapes by optical confirmation. Each accepted slick gets a footprint, area and geometry.
2. **Attribution.** AIS positions are pulled for the hours before the scene. For every candidate vessel, OpenDrift (with ADIOS oil weathering, CMEMS currents and ERA5 winds) simulates a discharge along its track and drifts it to the observation time. A Bayesian posterior ranks vessels by how well their simulated slick matches the observed one. A "no listed vessel" hypothesis is scored alongside them, and every fit is compared against the same vessel fitting displaced copies of the slick, so a lucky match in dense traffic does not read as evidence.
3. **Forecast.** The weighted particles from stage 2 are carried forward 24 to 48 hours under wind and current, giving a drift path and density cells for response planning.
4. **Response.** A rule-based recommender (NOAA ORR and ITOPF thresholds) chooses between dispersant, in-situ burn, mechanical recovery and natural attenuation from the sea state and oil type. An ecological priority overlay scores marine protected areas, ports and fishing effort, and the nearest Indian Coast Guard stations are listed.
5. **Evidence.** A timestamped PDF and JSON packet holds the detection record, ranked suspects, AIS timeline and gaps, stated uncertainty and a "not proof of liability" disclaimer. Disclosures state when a replay is unbridged or an input is synthetic.
6. **Tracking.** A SQLite store keeps every attribution result, so a vessel that keeps showing up across incidents accumulates.

The frontend has three views. The landing page explains the pipeline. The **incident workbench** shows the SAR scene, the detected slick, the attribution result, and a replay of the oil as particles on a globe with a time slider. **Case files** show the full evidence for each incident. Backend demo scenes are served from precomputed seeds, so the site runs without any raw satellite data.

| Stage | Code |
|---|---|
| Spill detection | `backend/pipeline/spill_detection` |
| Attribution | `backend/pipeline/attribution` |
| Forecast | `backend/pipeline/forecast` |
| Response | `backend/pipeline/response` |
| Evidence | `backend/pipeline/evidence` |
| Tracking | `backend/pipeline/tracking` |

## Cases

| Case | SAR | AIS | Result |
|---|---|---|---|
| Huntington Beach pipeline spill, Oct 2021 | Sentinel-1B, 3 Oct 2021 01:49 UTC | **Real** NOAA MarineCadastre AIS (1.26 M positions, 1,239 vessels) | No listed vessel (the correct answer) |
| Grande America, Mar 2019 | Sentinel-1A | Synthetic harness | Documented vessel ranks 1st |
| Ulysse / CSL Virginia, Oct 2018 | Sentinel-1B | Synthetic harness | CSL Virginia 2nd, Ulysse 3rd |

### Huntington Beach, with real AIS

This is the one case that runs on real traffic data. A subsea pipeline began leaking around 4:10 p.m. PDT on 1 Oct 2021. The NTSB later traced the rupture to anchor strikes on the line by the container ships MSC Danit and Beijing during a January 2021 storm; the damaged pipe developed progressive cracks and burst about nine months later. The Coast Guard boarded MSC Danit, Beijing and Rotterdam Express during the investigation.

- **Detection:** one slick (0.33 km²) at the spill site. 59 other candidates are rejected, 29 of them as harbour lookalikes by the OpenStreetMap filter and the land-shelter rule.
- **Attribution:** the system reaches "no listed vessel": the no-vessel hypothesis gets 80% and the best vessel 3%. The slick is small and traffic dense, so a vessel fits a displaced copy of the slick at 0.91 by chance, and a good fit alone is weak evidence. MSC Danit and Beijing are not in the AIS window, because their anchor strikes were months earlier. Rotterdam Express was at anchor 13 km west of the slick and ranks 169th of 947. Sea state at detection (wind 4.7 m/s from ERA5, waves 0.86 m from CMEMS) feeds the response tactics.
- **Forecast and drift:** the 48-hour forecast uses CMEMS currents and ERA5 winds, and the oil moves about 4.6 km north-west. The globe replays this as particles seeded in the slick, backtracked 26 hours before the SAR pass and drifted forward after it. The oil is not traced to a source, because the break is not published as a coordinate.

### The other two cases

Historical AIS was not available, so each documented vessel is placed at the reported incident coordinates among synthetic traffic. These runs check that the pipeline ranks a known culprit first; they are not evidence of real-world attribution. For Grande America the documented vessel ranks 1st (posterior 0.19) with the no-vessel hypothesis at 0.76. For Ulysse / CSL Virginia, CSL Virginia and Ulysse rank 2nd and 3rd (0.02 and 0.01) behind a synthetic vessel, and no-vessel holds 0.89.

## Reproduce it

Versions used in CI: Python 3.14 and Node 22. Everything below runs from the repository root.

### 1. Run the demo (no credentials needed)

The three demo cases ship as precomputed seeds in `backend/seed_data`, so the full UI works without any satellite or ocean data.

```bash
python -m venv venv
venv/bin/pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu   # CPU wheels; skip the ~4 GB CUDA build
venv/bin/pip install -r backend/requirements.txt
venv/bin/uvicorn backend.main:app --reload        # API on :8000

cd frontend && npm install && npm run dev          # UI on :3000
```

Run the tests with `venv/bin/python -m pytest backend/tests` (176 pass). The frontend type-check is `cd frontend && npx next typegen && npx tsc --noEmit`.

### 2. Environment

Create `.env` in the repository root (it is git-ignored). Every key is optional for the demo:

```bash
# API
API_KEY=                      # if set, every request (except /health and /docs) needs an X-API-Key header
FRONTEND_ORIGINS=http://localhost:3000        # comma-separated CORS origins
SPILL_DATA_ROOT=              # default: backend/data
INCIDENT_STORAGE_ROOT=        # default: <SPILL_DATA_ROOT>/incidents
SPILL_HARBOUR_FILTER=1        # 0 turns off the OpenStreetMap harbour filter

# Optional data sources
GFW_TOKEN=                    # Global Fishing Watch token for the fishing-effort layer
HF_REPO_ID=Meshyboi/sar-oil-spill-unet        # only for the optional U-Net detector
HF_TOKEN=                     # not needed: the weights repo is public
```

The backend does not load `.env` itself. Load it into the shell before running any script: `set -a; . ./.env; set +a`.

For the frontend, create `frontend/.env.local`:

```bash
NEXT_PUBLIC_BACKEND_URL=http://localhost:8000
NEXT_PUBLIC_BACKEND_API_KEY=  # must equal the backend API_KEY if you set one
```

Three services keep credentials outside `.env`:

| Service | Used for | One-time setup |
|---|---|---|
| Copernicus Marine (CMEMS) | ocean currents and waves | `copernicusmarine login` |
| ECMWF CDS | ERA5 winds | put your key in `~/.cdsapirc` |
| NASA Earthdata | downloading Sentinel-1 from ASF | an Earthdata login, in `~/.netrc` for `urs.earthdata.nasa.gov` |

Without CMEMS or CDS credentials the attribution and forecast stages can still run on constant wind and current values, but the results are no longer real drift.

### 3. Rebuild the Huntington Beach case from raw data

This reruns the whole pipeline on the real-AIS case. Expect roughly 1 GB of downloads, plus a slow first run while ocean and wind data are fetched and cached.

```bash
set -a; . ./.env; set +a
CASE=backend/data/real_cases/huntington-beach-2021
mkdir -p $CASE/raw $CASE/run

# 1. Sentinel-1B scene (download from ASF with your Earthdata login, then unzip into $CASE/raw)
#    S1B_IW_GRDH_1SDV_20211003T014952_20211003T015017_028965_0374DA_22F7

# 2. Calibrate, denoise and geocode a window around the spill
PYTHONPATH=. venv/bin/python -m backend.pipeline.spill_detection.preprocessing \
  $CASE/raw/S1B_IW_GRDH_1SDV_20211003T014952_20211003T015017_028965_0374DA_22F7.SAFE/manifest.safe \
  $CASE/sigma0.tif --aoi -117.981 33.621

# 3. Stage 1: detect slicks
PYTHONPATH=. venv/bin/python -m backend.pipeline.spill_detection.pipeline \
  $CASE/sigma0.tif $CASE/run/stage1.geojson --detection-time 2021-10-03T01:49:52Z

# 4. Real AIS from NOAA MarineCadastre (free, US waters only)
PYTHONPATH=. venv/bin/python backend/scripts/fetch_noaa_ais.py $CASE/ais.csv \
  --start 2021-09-30 --end 2021-10-03 --bbox -119.0 32.9 -117.3 34.0

# 5. Stages 2-6: attribution, forecast, priority, tactics, evidence, tracking
PYTHONPATH=. venv/bin/python backend/scripts/run_real_cases.py huntington-beach-2021

# 6. Publish it as an API incident and add the 26 h backtrack plus forward drift replay
PYTHONPATH=. venv/bin/python backend/scripts/register_real_case.py huntington-beach-2021 HUNTINGTON-BEACH-2021-10-03
PYTHONPATH=. venv/bin/python backend/scripts/forward_replay.py HUNTINGTON-BEACH-2021-10-03 --back-hours 26

# 7. Bundle the trimmed seed the deployed demo serves
PYTHONPATH=. venv/bin/python backend/scripts/build_seed.py HUNTINGTON-BEACH-2021-10-03
```

Expected result: one detected slick of about 0.33 km², a no-vessel posterior near 80% and Rotterdam Express ranked 169th of 947 vessels.

The Grande America and Ulysse / CSL Virginia seeds are also in the repo. Rebuilding them needs their own Sentinel-1 scenes and a synthetic AIS file for each case, which these steps do not cover.
