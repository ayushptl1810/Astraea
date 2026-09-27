# Plan — SIH26143: Oil Spill Detection + AIS Vessel Attribution

Status legend: `[ ]` not researched · `[~]` researching · `[x]` finalized

## Stages

- [x] **Stage 1 — Spill Detection & Characterization**
  Input: Sentinel-1 SAR (+optional EO) image
  Output: binary oil-spill mask, confidence, geometry (area/shape), lookalike rejection, (age — likely skip, unsolved)
  Difficulty: moderate — architecture well-trodden (U-Net/DeepLab on SAR), hard part is speckle noise + lookalike discrimination, not model design.
  Pretrained models: none production-grade off-shelf. Best base: `ThatAnacondaGuy/OceanWatch-Models` (U-Net, ONNX, real Sentinel-1 SAR, unpublished metrics, prototype). `sahilvishwa2108/oil-spill-deeplab` has F1 0.97 but wrong modality (optical, not SAR). Roboflow = small hobbyist optical sets, skip. Kaggle = EDA only, no weights.
  Dataset: use the public [Zenodo Sentinel-1 SAR Oil Spill Image Dataset](https://zenodo.org/records/8346860) Parts I–III. Part I has 1,200 oil scenes; Part II has 685 no-oil and 685 look-alike scenes; Part III has a held-out test set of 150 oil, 150 no-oil, and 150 look-alike scenes. The masks are binary: oil foreground versus background. No-oil and look-alike masks are zero-valued, so they are hard-negative scenes, not separate pixel classes. Use Parts I–II for development, split them into train/validation, and reserve Part III exclusively for final evaluation.
  Plan: fine-tune a binary U-Net/DeepLabV3 on the Zenodo dataset — budget a few days, not zero-shot, not from-scratch. Keep the data adapter capable of switching between the three Zenodo parts without changing label semantics.
  Architecture: U-Net w/ ResNet-34 encoder (ImageNet-pretrained) + attention gates (dual-attention bottleneck, DAB-UNet style). Reasoning: pretrained encoder is appropriate for this small dataset; attention may help boundary discrimination, but lookalike rejection must be validated with hard-negative scenes rather than assumed from the architecture; use `segmentation_models.pytorch` lib for ready implementation. Skip transformer (Swin-UNet/TransUNet, no oil-specific proven numbers, needs more data) and Mamba (bleeding-edge, thin tooling). Matches strongest peer repo's (OilTrace-SIH26143) independent choice.
  Accuracy target: don't chase SOTA IoU. Optimize recall + lookalike-rejection precision, ~90%+ F1 sufficient — downstream drift-hindcast error dominates the pipeline's total uncertainty anyway, mask pixel-precision barely moves final origin-cone accuracy. Asymmetric risk: false negative (missed spill) = pipeline never fires; false positive = wasted downstream compute + false-accusation risk (bad given legal/evidentiary USP).

  Logic loop (raw SAR -> output): (1) preprocess inference imagery to the same Sigma0/VV-VH convention as training, apply speckle filtering + land mask + geocode (SNAP/GDAL) -> (2) tile scene into 256/512px chunks w/ overlap (can't GPU whole scene) -> (3) binary U-Net segmentation per tile -> per-pixel oil/background probability map -> (4) stitch tile masks back with overlap-aware blending -> (5) apply morphology plus lookalike rejection using hard-negative performance, shape/texture, and local wind/context checks -> (6) extract geometry (area/perimeter/centroid) + calibrated confidence -> (7) package mask polygon + area + confidence + centroid lat/lon+time -> feeds Stage 2. Every candidate remains visible and continues downstream; confidence is metadata for prioritization, not an abstention gate. Land and ship are not model output classes; land is handled by the geospatial mask and ship/wake confusion is treated as a false-positive case.

  Portable techniques (cross-checked against unrelated drone/YOLO small-object project, ../doc.md): tiled inference is the one thing that reliably works (already in loop above, validated externally too) + overlap-aware tile-merge blending (density-aware-NMS-equivalent, free accuracy at seams) + bigger encoder (ResNet-50 > ResNet-34) as a low-risk lever before exotic architecture changes + cheap 2-checkpoint ensembling (avg mask probabilities) if GPU budget allows. Confirmed-negative, skip: super-resolution preprocessing (made things worse elsewhere), copy-paste augmentation (gains decayed to zero by convergence), full self-attention at high-res feature maps (quadratic cost blowup) — validates keeping attention only at the bottleneck (low-res), consistent with DAB-UNet choice above.

  Training time budget (Kaggle P100, 100 GPU-hrs available): dataset is small (~2,570 train/validation images plus 450 held-out test images) -> est. 1-4h per full run (50-100 epochs), not a bottleneck. Plan: ~4-8h baseline U-Net/ResNet-34 fine-tune + hyperparam pass, ~4-8h ResNet-50 variant, ~4-8h second diverse run for ensembling, rest = buffer for Kaggle infra issues (12h/session cap, resume logic if needed). GPU-hours are not the constraint here; Kaggle session/infra friction is the more likely time sink.

- [x] **Stage 2/4/5 — REDESIGNED: Forward-Simulate-Per-AIS-Candidate Bayesian Attribution**
  (replaces old separate "backward hindcast -> AIS filter -> score" 3-stage sequence)
  **BUILT 2026-09-23** in `attribution/`. Spec: `docs/superpowers/specs/Stage2_Spec.md`. Plan: `docs/superpowers/plans/2026-09-23-stage2-attribution.md`.
  - Verified: 28 tests pass. The planted-culprit twin experiment gives culprit #1 in 9/10 runs, release time recovered 9/10, no confident false accusation 9/10, and runs in ~7 s. Real Stage 1 outputs (Chennai, Kuwait) run through end to end.
  - Multi-blob scenes: blobs within 2.5 km form one incident, and each incident is attributed separately (Kuwait → 17 incidents, Chennai → 1).
  - Pending: real CMEMS/ERA5 run (needs accounts).
  - **Primary demo: Chennai / Ennore 2017** (India EEZ, vessel collision). Kuwait 2017 is the secondary, not-a-vessel case.
  - Implementation choices vs the design below:
    - one batched OpenDrift run for all candidates (100k particles over 48 h ≈ 16 s), so the coarse-to-fine Option 2 and the BOSouL surrogate were not needed;
    - scoring is a precision/recall F1 of simulated particles vs the observed slick;
    - an explicit "none of these vessels" hypothesis;
    - behaviour flags count only for physically plausible vessels;
    - vessels are labelled "suspect" only at posterior ≥ 0.8, otherwise "possible source". A single SAR snapshot cannot rule out innocent vessels that crossed the drift path, so the output reports that ambiguity rather than hiding it.

  Why redesigned: backward Lagrangian integration is mathematically ill-posed (errors amplify going backward; confirmed by Deepwater Horizon validation showing tens-of-% error even forward). Deep research (2026-09-21) into how other domains solve this exact inverse-attribution problem confirms: nuclear source-term estimation (Fukushima/Chernobyl), USCG SAROPS, and oil-spill-specific literature all converge on forward-simulation + Bayesian scoring instead of backward integration. Critically: we have a FINITE candidate set (AIS vessels), not an unconstrained field to search — forward-per-candidate is the correct shape for that.
  Precedent: Longépé et al. 2015 (Marine Pollution Bulletin) did exactly this, headed toward operational use in EMSA's CleanSeaNet. No peer SIH26143 team found mentions this — real differentiation vs common "backward-then-filter" pattern all 7 peer repos use.
  Deeper version: El-Mohtar/Lakkis et al. (2021-2026) run MCMC over release location/time/vessel-track jointly with Lagrangian forward model as likelihood engine.
  Also confirmed: USCG SAROPS never backward-integrates either — always forward-propagates from a prior + sequential Bayesian reweighting on new data (Kratzke/Stone/Frost 2010).

  Algorithm:
  1. AIS prefilter — pull vessel tracks in a broad space-time window around detection (cheap prefilter only, not the inference).
  2. Candidate generation — per vessel, discretize possible release times along its track (or treat full track as continuous emission line, per Longépé).
  3. Forward-simulate per candidate — run OpenDrift FORWARD from each (vessel, time) hypothesis to detection time. Reuses same forward engine as old Stage 3 forecast — no separate backward physics needed.
  4. Score by mismatch — compare each simulated slick to actual observed mask (spatial overlap, or logistic-discrepancy per Lakkis) -> proper likelihood, not hard region-filter.
  5. Bayesian posterior ranking — fuse likelihood with AIS behavioral priors (route deviation, speed drop, AIS gaps/dark periods) -> ranked vessel list with calibrated confidence, not binary suspect/not-suspect.
  6. Scale guard — if traffic dense (too many vessel x time combos), use Bayesian-optimization/GP surrogate (BOSouL-style, AAAI 2024) to pick which hypotheses actually get simulated instead of brute-forcing all.

  Simulation execution options:
  - **Option 1 — full candidate ensemble (default):** run the stochastic forward simulation for every filtered vessel/release-time hypothesis if the measured runtime is acceptable.
  - **Option 2 — coarse-to-fine runtime fallback:** prefilter AIS tracks by space-time window; cache wind/current readers once per incident; run a cheap deterministic simulation for all remaining candidates; run stochastic ensembles only for the top-ranked candidates. Use pre-downloaded metocean data for the demo and retain a simple drift approximation if the external reader is unavailable. Select between Option 1 and Option 2 after benchmarking one representative incident, not by assumption.

  Tool: OpenDrift (OceanDrift/OpenOil module), forward mode only now — simpler than maintaining separate forward+backward configs.
  Data feeds: CMEMS (currents), ERA5/GFS (wind), AIS in the sample format specified by [MarineCadastre AccessAIS](https://marinecadastre.gov/accessais/). Use real AIS when available; otherwise generate synthetic AIS for the target region, which the problem statement explicitly permits. GFW remains an optional real-data adapter, not a required dependency.
  Uncertainty handling: run each candidate as stochastic ensemble (not single deterministic path) -> probability field per hypothesis, not a point -> feeds directly into Bayesian posterior, keeps uncertainty attached to each candidate end-to-end instead of collapsing physics uncertainty into a region first (old design's flaw). Retain the weighted candidate particles and drift parameters at detection time so Stage 3 can continue them forward as a posterior-predictive ensemble.
  Implementation note: OpenDrift's `reader` objects handle CMEMS/ERA5 NetCDF ingestion natively — not building physics, wiring data sources + config flags. Main engineering work = CMEMS/ERA5 API access + caching data for target region (India EEZ) so it's not re-downloading huge NetCDF files per run.
  **Effort concentration warning**: this bucket (2/4/5 combined) is the biggest unknown and likely ~60-70% of total engineering effort — architecturally sound per research, but nobody's built this exact implementation yet, unlike Stage 1 (well-trodden) or Stage 6 (standard webapp work). Budget hackathon time accordingly; this is where time actually gets eaten, not model training.

- [x] **Stage 3 — Forward Drift Forecast** (secondary use of same engine)
  Input: observed spill mask + detection time + weighted attribution simulations from Stage 2
  Output: weighted 24–48h future-spread probability cone/heatmap, for response planning
  Forecast logic: continue the best-fitting/weighted particles and their inferred drift parameters forward from detection time using forecast wind and currents. If attribution is unavailable, fall back to a generic-oil prior ensemble and clearly display the assumptions.
  Same forward OpenDrift engine as Stage 2/4/5's attribution core — now literally shared code, not just "near-zero extra work." The forecast is posterior-predictive when scores are calibrated, and scenario-weighted when they are still heuristic.

- [ ] **Stage 6 — Interface & Report**
  Output: map UI (slick, drift cone, ranked vessels), exportable evidence report (legal/NOS-DCP angle = USP)

## Quality-of-execution (inside the 3 buckets — not USP, just doing it right)
- Indian-waters (EEZ, monsoon currents) tuning
- Honest uncertainty UX (confidence intervals, not fake precision)
- Forward-per-candidate Bayesian attribution architecture (Stage 2/4/5 redesign) — matches field's best-known method (EMSA/Longépé precedent), none of 7 peer repos found use this
- Explainable evidence UI, fast AIS tooling

## USP (genuinely additive — extra capability beyond the 3 core buckets, often overlooked)
1. **Legal/evidentiary report** mapped to India's NOS-DCP / MARPOL Annex I / CLC — nobody else does this.
   Purpose: package pipeline outputs into a document formatted to match what a REAL claim (India's Merchant Shipping Act / 1992 Fund Convention, confirmed India is the largest contributor to this fund) actually requires as evidence — an evidence exhibit that feeds a real claim, not a legal filing itself. Confirmed from IOPC's own claims guidance: real claims need causation evidence (photos, satellite tracking, timestamped documentation linking oil to a vessel) — exactly what this pipeline produces as a byproduct.
   Contents, concretely:
   a. **Detection record** — SAR image timestamp, satellite pass ID, spill mask/geometry, confidence score, reference to source imagery. ("proof a spill happened")
   b. **Attribution record** — ranked suspect vessel(s) w/ MMSI/IMO number, Bayesian posterior confidence score, evidence breakdown shown transparently (proximity/trajectory/behavior/AIS-gap contributions) — not a black-box verdict. ("why we think this vessel did it")
   c. **Timeline** — detection time, estimated origin time/window, vessel's AIS track during that window incl. any AIS gaps/dark periods flagged explicitly.
   d. **Optional persistence evidence** (post-core enhancement, item 5e below) — if a suitable repeat SAR/EO pass exists, show how the observed extent changed over time. This is not required for the MVP evidence packet.
   e. **Explicit uncertainty disclosure** — confidence intervals, not false certainty (ties to honest-uncertainty principle below) — overclaiming certainty is worse for legal use than calibrated uncertainty, undermines credibility.
   f. **Explicit scope disclaimer** — "investigative evidence packet, not proof of liability" (mirrors peer repo NEXE-sudo's disclaimer pattern, which is good practice).
   Explicitly does NOT do: economic-loss valuation, damage cost estimates, actual claim submission — needs invoices/field-survey data outside pipeline's reach. Generates the "who and when" exhibit, not the "how much money" filing.
   Format: structured PDF/document export, timestamped, versioned, exportable — designed to attach directly to a real NOS-DCP incident file or IOPC claim without reformatting.
   Note: this is the one USP that's pure output-formatting/packaging of data buckets 1-2 already produce — no new algorithm needed, just correct document structure.
2. **Ecological/response-priority overlay** — cross-reference spill + Stage 3 forecast against sensitive zones to auto-flag response urgency. Answers "why does this spill matter," not just "where did it come from." **Data sourcing now resolved — see item 5, subsection 5d/5f below** (MPA + ports + GFW composite layer, since no national Indian dataset exists).
3. **Proactive gap/confidence disclosure** — explicitly surface "no AIS coverage here" / "cloud cover blocked confirmation" instead of silently degrading. Cheap, builds trust, almost nobody bothers with this.

## USP (continued)
4. **Repeat-offender pattern tracking** — persist attribution results (vessel MMSI -> ranked confidence per incident) across incidents in a small DB. Single-incident confidence can be weak (~40%); same vessel recurring as top-3 suspect across multiple incidents = strong cumulative signal. No new ML/physics, just persistence + aggregation lookup on existing pipeline output. Overlooked because hackathon demos run once, on one incident — real enforcement is pattern-over-time.

## USP (continued)
5. **Response & Post-Spill Subsystem** ("who did it" -> operational pivot + what happens after). Deep multi-agent research pass 2026-09-21, all numbers below directly fetched/quoted from primary PDFs (pdftotext, not search-snippet inferred) — supersedes the earlier fabricated-numbers version.

   **5a. India institutional structure** (partially primary-verified — indiancoastguard.gov.in itself blocked by cert error, flagged per-item):
   - NOS-DCP tiered: Tier 1 = port/terminal facility handles up to ~700 tonnes; above that, DGCG (Director General Coast Guard) as Central Coordinating Authority takes over, National On-Scene Commander = Director(Environment) at CG HQ for major spills. [Source: ITOPF country page, directly quoted — NOS-DCP PDF itself unreachable this session, treat tier/tonnage as ITOPF-summary-level not primary-text-confirmed.]
   - Region count UNRESOLVED: ITOPF/NOS-DCP-era source implies 3 regions; other search-derived source claims 5 regions (Gandhinagar/Mumbai/Chennai/Kolkata/Port Blair). Do not hardcode either until a clean primary fetch resolves this.
   - ONGC's own Tier-1 capability CONFIRMED via direct quote: 7 Multi-Support Vessels, 3000m inflatable boom w/ 6 power packs, 8 skimmers, 14 dispersant spray units, 15m³ dispersant stock, OSRL (UK) membership for Tier-3.
   - No official government-maintained OSRO registry found for India — likely absent, not just unverified.
   - Legal/liability CONFIRMED: India party to CLC 1969/92 + 1992 Fund Convention (now largest contributor, ~16%, per IOPC's own page) via Merchant Shipping Act 1958 — strict liability on shipowner. Real precedent: MSC Chitra case, Maharashtra Pollution Control Board served ₹3 crore advance-payment notice on shipowner.
   - **Framing correction (from earlier fact-check): ICG is coordinating authority, not sole cleanup executor** — actual execution shared across port authorities, State Pollution Control Boards, oil-industry response capability (e.g. ONGC's own fleet above).

   **5b. Existing decision-support tools landscape — confirms this is a genuine gap, not reinvention:**
   No open tool anywhere does "drift forecast -> tactic recommendation + priority zones." SIMAP and OSCAR (SINTEF) do this but are closed commercial black boxes. NOAA ERMA is a GIS map-overlay/situational-awareness viewer only, not a recommender. NOAA's own GNOME (trajectory) + ADIOS (oil weathering property lookup, ~1000+ oils, open-source on GitHub) are open but stop at physics, no tactic output. INCOIS runs India's real operational trajectory advisory system (WAVEWATCH III/ROMS/GNOME-based, issued real advisories e.g. Kerala Wan Hai 503 fire, June 2025) but also stops at trajectory forecasting — no tactic/priority layer. **Building tactic-recommendation + priority-zone ranking fills a real, confirmed-absent capability.**

   **5c. Real numeric decision data (verified via direct PDF fetch — replaces all earlier fabricated numbers):**
   - **Mechanical recovery**: effectiveness drops sharply beyond 0.6-0.9m wave height [NOAA ORR "Characteristics of Response Strategies," directly fetched]. Boom containment fails above current speeds 0.35-0.5 m/s (0.7-1 knot) [ITOPF TIP 5].
   - **Dispersant**: needs wind 4-12 m/s (8-25 knots) to work, becomes ineffective/unsafe beyond ~25kt wind/3m waves; oil viscosity ceiling 5,000-10,000 cSt at time of spill [ITOPF TIP 4, NOAA ORR].
   - **In-situ burn**: ignitable at 0.6-0.9m short-period waves, min oil thickness ~0.25cm, hard to ignite above 20kt wind (though sustained burns tolerate more once lit) [NOAA ORR].
   - **Weathering**: light crude can lose 50%+ volume to evaporation in first 24h; biodegradation is slow, <0.1%/day — don't rely on natural attenuation short-term [ITOPF TIP 2].
   - NOAA ORR's own document contains a real wind/wave/oil-thickness decision matrix (Figure 3, confirmed present) — **build the rule engine off this actual table, not invented thresholds.**
   - Real named framework: **SIMA (Spill Impact Mitigation Assessment)**, formerly NEBA — IPIECA/API/IOGP joint standard for weighing ecological/socio-economic tradeoffs when choosing tactics. Confirmed real and named; exact scoring matrix not yet accessed (qualitative framing only so far, needs one more fetch of the full guideline PDF before implementing).

   **5d. Ecological/priority-zone data — reality check on what's actually buildable:**
   - **Usable today**: Marine Protected Area boundaries via Protected Planet/WDPA API (free token, India-filterable, shapefile/geodatabase, monthly updated) — this is the one clean layer.
   - **Usable with extra work**: INCOIS Potential Fishing Zone data (public WebGIS, no confirmed clean API, would need scraping); Bhuvan (ISRO) coastal layers (registration-gated WMS, not open API); FSI mangrove stats (tabular PDF/data.gov.in, geospatial file unconfirmed, 403 on direct check).
   - **Does not exist publicly**: India has no national ESI (Environmental Sensitivity Index) dataset — only an academic pilot covering 7 talukas of Goa (NIO study, modeled on NOAA's method) and a similar Karnataka pilot. **Building even a rough proxy ESI layer would itself be a real contribution**, since not even INCOIS's operational system has this.
   - **Our own composite priority layer (decided 2026-09-21), 3 verified-real sources**: (1) MPA boundaries (WDPA/Protected Planet API, ecological) + (2) India port locations (~240+ named ports confirmed via Wikipedia list, no ready coordinate file — geocode names ourselves, one-time script, infrastructure/economic sensitivity) + (3) Global Fishing Watch fishing-effort API (free/non-commercial tier, API-key-gated, India EEZ queryable as region filter — economic-activity-density proxy, NOT a biodiversity/marine-life layer, label it correctly as such). This becomes our own genuine dataset filling the gap India's missing national ESI leaves, not a copy of anything existing.

   **5e. Optional post-spill evidence enhancement (only after the core pipeline is complete):**
   - Full NRDA (Natural Resource Damage Assessment) and full IOPC claims filing are explicitly OUT of scope — both are multi-year, field-survey/legal-heavy institutional processes (economic-loss itemization needs invoices/fishing-loss data outside our pipeline entirely).
   - **Optional enhancement**: if suitable repeat SAR/EO imagery is available, run the same detector, forecast the original mask to the follow-up timestamp using Stage 3, compare observed versus forecast extent, and label the result `persistent/consistent`, `changed/dispersed`, `inconclusive`, or `follow-up unavailable`.
   - The core evidence packet is still buildable without repeat imagery: it uses the initial dated SAR detection, attribution result, AIS timeline, forecast, and explicit uncertainty. This maps toward the causation-evidence piece of a real claim, explicitly NOT the economic-loss-valuation piece.
   - Precedent that SAR persistence-tracking works: Deepwater Horizon shoreline monitoring used 715 SAR images, 156 near-shore, correlated with ground-truth oiling surveys [flagged lower-confidence — direct PDF fetch blocked 403, sourced from search snippet only].

   **5f. Revised buildable feature set:**
   a. Rule-based tactic recommendation engine off NOAA ORR's real wind/wave/thickness matrix + ITOPF viscosity/wind thresholds (not invented numbers).
   b. Ecological priority overlay — MPA layer (real, WDPA API) as the reliable base; mangrove/fisheries/proxy-ESI as stretch goal given data limits.
   c. ICG station overlay — keep concept, but resolve region-count ambiguity via a real primary fetch before hardcoding; frame as "coordinating-authority contact points," not literal nearest-responder-by-distance (jurisdiction is state/UT or region-assigned, not proximity-based).
   d. Evidence-packet generator — initial SAR timeline + vessel attribution + forecast + imagery, formatted toward IOPC's actual causation-evidence requirements; repeat-SAR persistence timeline is optional and deferred until all core features are complete.
   e. Explicitly excluded: full OR-style optimal-intercept routing (active research topic, 2024 arXiv paper confirms), full NRDA automation, IOPC claim filing/economic-loss valuation, live asset-position tracking (no public API exists for this in India).

   Lesson carried forward: first research pass on this topic fabricated specific numbers presented as cited — always independently verify numeric claims against directly-fetched primary text before hardcoding, especially anything with a "cited to X" label that wasn't quote-checked.

## USP (continued)
6. **Sentinel-2 optical corroboration** — BUILT 2026-09-28 in `backend/pipeline/spill_detection/optical_confirm.py`. Independent second-sensor check on the SAR detection: queries the public AWS Open Data Sentinel-2 STAC catalog (`earth-search.aws.element84.com`, no account/API key needed — Copernicus Data Space Ecosystem was tried first but registration was unusable) for the nearest cloud-free pass within ±2 days of detection, checks cloud fraction over the slick itself via the SCL band, then compares NIR/RED reflectance inside the slick polygon vs. a surrounding water ring. Reports `confirmed` / `inconclusive` / `unavailable` — deliberately never `contradicted`, since a clear scene with no visible anomaly does not prove there was no oil (thin sheens, sun-glint, sub-pixel slicks are all invisible to this check); an unconfirmed result stays a disclosed gap (ties into USP 3), not a rebuttal. Wired into the pipeline as its own stage (`run_optical_confirm`), surfaced in `evidence.json`, the evidence-packet markdown/PDF, and the Case Files UI. No peer SIH26143 repo does multi-sensor corroboration — they all rely on SAR alone.
7. **SACEP cross-border notification trigger** — BUILT 2026-09-28 in `backend/pipeline/response/icg_stations.py` (`cross_border_check`) and wired into `response/pipeline.py`'s `respond()`. Checks the slick centroid and the Stage 3 forecast's furthest 0.5-probability contour against Sri Lanka/Bangladesh/Pakistan EEZ bounding boxes (same honest bbox-heuristic tradeoff as the existing ICG region overlay); when the drift forecast reaches a neighbour's waters, flags `cross_border` with the neighbouring authority and a SACEP regional-notification flag, citing the real 2020 Sri Lanka spill precedent where India assisted via SACEP. Extends USP 5's India-internal ICG overlay onto an international axis. Surfaced in `tactics.json`, the evidence packet, and a Case Files UI banner.

## Risks & open items (not yet resolved — check before final build/demo)
- **Stage 6 (interface) completely unresearched** — only a one-line placeholder exists. Needs its own pass.
- **No MVP/cut-line decided** — plan now spans 6 stages + 5 USPs, fairly wide scope. Haven't done a "if only 48h, what's cut first" pass. Do this before hackathon time pressure forces the decision badly.
- **Stage 2/4/5 (attribution engine)** — built and verified on synthetic data (2026-09-23). Remaining risks:
  - real-metocean behaviour is untested until the CMEMS/CDS accounts exist;
  - posteriors are heuristic, not calibrated.
- **ICG region count unresolved** (3 vs 5 regions, conflicting sources) — resolve via clean primary fetch (indiancoastguard.gov.in blocked by cert error every attempt this session, try `curl -k` or alternate path) before hardcoding into station-overlay feature.
- **SIMA (SIMA/NEBA) scoring matrix not yet accessed** — confirmed real/named framework but only the qualitative framing page was read, not the full guideline PDF with actual decision-matrix mechanics. Needed before implementing 5f-a properly.
- **GFW API is non-commercial-use-only** — fine for hackathon demo, would need a different license/agreement if this ever went beyond hackathon scope.
- **Repeat-SAR persistence enhancement is deferred** — follow-up acquisition availability and persistence evidence are not MVP dependencies.
- **Repeat-offender tracking (USP 4) and response layer (USP 5) both need a small persistent DB** — shared infra dependency, not yet designed (schema, storage choice) — trivial but undecided.

## Peer landscape reference (7 competing SIH26143 repos found)
Common pattern: Sentinel-1 SAR U-Net/DL segmentation -> OpenDrift hindcast -> AIS rank.
Notable per-repo ideas worth stealing: NEXE-sudo's explainable evidence rail + real metrics (IoU/F1/source-error) instead of fake accuracy; OilTrace's stack (PyTorch U-Net ResNet-34, OpenDrift, Polars/DuckDB for AIS, PostGIS); MARIS's evidence-fusion-with-uncertainty architecture; karanpatil's use of GFW API instead of raw AIS.

## Log
- 2026-09-21: initial deep-research pass done (SAR detection SOTA, AIS attribution methods, drift modeling, competitive landscape). See conversation history.
- 2026-09-23: Stage 1 completed. Stage 2 attribution built, with 28 tests and the twin-experiment acceptance passing. Demo switched to Chennai/Ennore 2017. Large binaries (raw SAFE, sigma0 GeoTIFFs, model weights) removed from git.
