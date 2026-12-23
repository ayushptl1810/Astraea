# Astraea: oil-spill detection and vessel attribution

Smart India Hackathon 2026 project (problem statement SIH26143). It takes a Sentinel-1 SAR scene, finds oil slicks, and simulates where each candidate vessel's discharge would have drifted. It then ranks the vessels by how well their simulated slick matches the one observed, and produces an evidence packet.

**Live demo:** https://astraea-sih-26.vercel.app · **API:** https://sih26-147.onrender.com (free Render tier, so the first request after idle is slow)

![Incident view for the Huntington Beach case: real Sentinel-1 scene, detected slick and the attribution result](assets/incident-huntington.png)

## Pipeline

| Stage | What it does | Code |
|---|---|---|
| Spill detection | Sentinel-1 calibration and noise removal, dark-spot detector (default) or an optional U-Net, lookalike checks, optical confirmation, slick geometry | `backend/pipeline/spill_detection` |
| Attribution | For every AIS candidate, forward-simulates a discharge with OpenDrift and ADIOS, then scores the match with a Bayesian posterior. A "no vessel" hypothesis is scored too | `backend/pipeline/attribution` |
| Forecast | Carries the weighted particles forward 24-48 h under wind and current, for response planning | `backend/pipeline/forecast` |
| Response | Rule-based tactic recommender (NOAA ORR and ITOPF thresholds), ecological priority overlay (MPAs, ports, fishing effort), nearest Indian Coast Guard stations | `backend/pipeline/response` |
| Evidence | Timestamped PDF/JSON with detection record, ranked suspects, AIS timeline and gaps, uncertainty and a "not proof of liability" disclaimer | `backend/pipeline/evidence` |
| Tracking | SQLite store of attribution results, so repeat suspects across incidents accumulate | `backend/pipeline/tracking` |

Frontend: Next.js and MapLibre, with an incident workbench, case files and a priority overlay.

## Cases

| Case | SAR | AIS | Note |
|---|---|---|---|
| Huntington Beach pipeline spill, Oct 2021 | Sentinel-1B, 3 Oct 2021 01:49 UTC | **Real** NOAA MarineCadastre AIS (1.26 M positions, 1,239 vessels) | Cause was a pipeline, not a ship |
| Grande America, Mar 2019 | Sentinel-1A | Synthetic harness | Faint sheen, so an analyst-drawn outline was used |
| Felicity Ace, Mar 2022 | Sentinel-1 | Synthetic harness | |
| Ulysse / CSL Virginia, Oct 2018 | Sentinel-1B | Synthetic harness | |

### Huntington Beach, with real AIS

This is the one case that runs on real traffic data. A subsea pipeline began leaking around 4:10 p.m. PDT on 1 Oct 2021. The NTSB later traced the rupture to anchor strikes on the line by the container ships MSC Danit and Beijing during a January 2021 storm; the damaged pipe developed progressive cracks and burst about nine months later. The Coast Guard boarded MSC Danit, Beijing and Rotterdam Express during the investigation.

- **Detection:** one slick (0.33 km²) at the spill site. 59 other candidates are rejected, 29 of them as harbour lookalikes by an OpenStreetMap breakwater/pier filter and a land-shelter rule (before those filters two harbour blobs were also reported).
- **Attribution:** the correct answer is "no listed vessel", since the cause was a pipeline, and the system now reaches it: the no-vessel hypothesis gets 80% and the best vessel 3%. The slick is tiny and traffic dense, so a vessel fits a displaced copy of the slick at 0.91 by chance; the null is scored against that chance fit, so a good fit alone is weak evidence. MSC Danit and Beijing are not in the AIS window (their anchor strikes were months earlier). Rotterdam Express was at anchor 13 km west of the slick and ranks 169th of 947. Sea state at detection (wind 4.7 m/s from ERA5, waves 0.86 m from CMEMS) feeds the response tactics.
- **What this tells you:** in dense real coastal traffic a good fit is cheap, so the system compares each fit against vessels fitting displaced copies of the slick and lets the no-vessel hypothesis win when nothing stands out. Detections at harbour edges still depend on OpenStreetMap being reachable.
- **Forecast and drift:** the 48-hour forecast uses CMEMS currents and ERA5 winds, and the oil moves about 4.6 km north-west. The globe replays that drift as particles seeded in the slick, backtracked 26 h before the SAR pass and drifted forward after it. The oil is not traced to a source, because the break is not published as a coordinate.

### The other three cases

Historical AIS was not available, so each documented vessel is placed at the reported incident coordinates among synthetic traffic, which makes these runs a pipeline check, not evidence of real-world attribution. Grande America: the documented vessel ranks 1st (posterior 0.19) with the no-vessel hypothesis at 0.76. Ulysse / CSL Virginia: CSL Virginia and Ulysse rank 2nd and 3rd (0.02 and 0.01) behind a synthetic vessel, and no-vessel holds 0.89. Felicity Ace: Stage 1 withheld its low-confidence geometry, so nothing was attributed.

## Other results

- **Twin experiment (synthetic).** With a planted culprit, the culprit ranks first in 9 of 10 runs and the release time is recovered in 9 of 10.
- **Metocean:** CMEMS currents plus ERA5 winds, with a constant-value fallback.
- **Tests:** 175 backend tests pass (`pytest backend/tests`).

## Run it

From the repository root:

```bash
python -m venv venv && venv/bin/pip install -r backend/requirements.txt
venv/bin/uvicorn backend.main:app --reload        # API on :8000

cd frontend && npm install && npm run dev          # UI on :3000
```

Environment: `FRONTEND_ORIGINS` and `API_KEY` for the backend; `NEXT_PUBLIC_BACKEND_URL` and `NEXT_PUBLIC_BACKEND_API_KEY` for the frontend. Precomputed demo seeds in `backend/seed_data` let the UI run without any raw satellite data. The optional U-Net weights are not in the repo.

Reproduce the real-AIS case:

```bash
PYTHONPATH=. venv/bin/python backend/scripts/fetch_noaa_ais.py \
  backend/data/real_cases/huntington-beach-2021/ais.csv \
  --start 2021-09-30 --end 2021-10-03 --bbox -119.0 32.9 -117.3 34.0
# preprocess the Sentinel-1B scene, run detection, then:
PYTHONPATH=. venv/bin/python backend/scripts/run_real_cases.py huntington-beach-2021
```

NOAA AIS is free but covers US waters only (2009-2023).

## Limitations

- Three of the four cases use synthetic AIS.
- Posteriors are heuristic scenario weights, not calibrated probabilities.
- The dark-spot detector can still confuse calm sheltered water with slicks; the harbour filter needs OpenStreetMap (Overpass) and is reported as unavailable if it cannot be reached.
- Detection has no quantitative benchmark: it is checked on four scenes, not scored against a labelled test set.
- The U-Net is optional and not benchmarked here. Its weights are at [Meshyboi/sar-oil-spill-unet](https://huggingface.co/Meshyboi/sar-oil-spill-unet) (`HF_REPO_ID=Meshyboi/sar-oil-spill-unet`); the demo runs the dark-spot detector.
- Slick age estimation is not attempted.
- Evidence output is investigative, not a legal filing, and does not estimate economic loss.
- India has no national environmental sensitivity dataset, so the priority layer is a composite proxy.
