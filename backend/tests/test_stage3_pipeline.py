import json

import numpy as np
import pandas as pd
import xarray as xr
from shapely.geometry import box

from backend.pipeline.attribution import metocean
from backend.pipeline.forecast import pipeline
from backend.pipeline.forecast.config import ForecastConfig


FAST = ForecastConfig(horizons_h=(6, 12), n_particles_null=60)
SLICK = box(71.0, 19.0, 71.02, 19.01)


def _incident(
    tmp_path,
    *,
    with_particles: bool,
    features=None,
    null_posterior=1.0,
    ranking=None,
):
    incident = tmp_path / "incident_01"
    incident.mkdir()
    features = features if features is not None else [
        {"type": "Feature", "geometry": SLICK.__geo_interface__, "properties": {}}
    ]
    (incident / "stage1.geojson").write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "detection_time": "2025-03-01T06:00:00",
                "features": features,
            }
        )
    )
    (incident / "attribution.json").write_text(
        json.dumps(
            {
                "detection_time": "2025-03-01T06:00:00",
                "null_hypothesis": {"posterior": null_posterior},
                "ranking": ranking or [],
            }
        )
    )
    if with_particles:
        n = 20
        xr.Dataset(
            {
                "lon": ("particle", np.full(n, 71.01)),
                "lat": ("particle", np.full(n, 19.005)),
                "wind_drift_factor": ("particle", np.full(n, 0.03)),
                "mmsi": ("particle", np.full(n, 111)),
                "weight": ("particle", np.full(n, (1 - null_posterior) / n)),
            }
        ).to_netcdf(incident / "particles_at_detection.nc")
    return incident


def test_run_incident_no_slick_writes_empty_forecast(tmp_path):
    incident = _incident(tmp_path, with_particles=False, features=[])

    result = pipeline.run_incident(
        str(incident),
        str(tmp_path / "out"),
        readers=metocean.constant_readers(),
        metocean_label="constant",
        cfg=FAST,
    )

    assert result["horizons"] == []
    assert result["disclosures"]
    assert not (tmp_path / "out" / "forecast_density.nc").exists()


def test_run_incident_no_candidates_is_pure_null(tmp_path):
    incident = _incident(tmp_path, with_particles=False, null_posterior=1.0)

    result = pipeline.run_incident(
        str(incident),
        str(tmp_path / "out"),
        readers=metocean.constant_readers(),
        metocean_label="constant",
        cfg=FAST,
    )

    assert result["components"] == {"vessels": [], "null_weight": 1.0}
    assert len(result["horizons"]) == 2
    assert all(horizon["centroid"] is not None for horizon in result["horizons"])


def test_missing_particles_forces_pure_null_even_if_stale_posterior_exists(tmp_path):
    incident = _incident(tmp_path, with_particles=False, null_posterior=0.7)

    result = pipeline.run_incident(
        str(incident),
        str(tmp_path / "out"),
        readers=metocean.constant_readers(),
        metocean_label="constant",
        cfg=FAST,
    )

    assert result["components"] == {"vessels": [], "null_weight": 1.0}
    assert any("100% null" in disclosure for disclosure in result["disclosures"])


def test_mixture_weights_are_not_renormalized_away_from_null(tmp_path):
    ranking = [{"mmsi": 111, "posterior": 0.062, "name": "SYN", "label": "possible source"}]
    incident = _incident(
        tmp_path,
        with_particles=True,
        null_posterior=0.744,
        ranking=ranking,
    )

    result = pipeline.run_incident(
        str(incident),
        str(tmp_path / "out"),
        readers=metocean.constant_readers(),
        metocean_label="constant",
        cfg=FAST,
    )

    assert result["components"]["null_weight"] == 0.744
    assert result["components"]["vessels"] == [{"mmsi": 111, "weight": 0.062}]


def test_beached_fraction_reported_and_particles_retained(tmp_path):
    incident = _incident(tmp_path, with_particles=False, null_posterior=1.0)
    readers = metocean.constant_readers((0.0, 0.0), (20.0, 0.0))

    result = pipeline.run_incident(
        str(incident),
        str(tmp_path / "out"),
        readers=readers,
        metocean_label="constant",
        cfg=FAST,
    )

    with xr.open_dataset(tmp_path / "out" / "forecast_density.nc") as density:
        for horizon in result["horizons"]:
            assert horizon["beached_fraction"] >= 0.0
            frame = density.sel(hours=horizon["hours"])
            assert float(frame.density.sum()) > 0.99


def test_pipeline_writes_backtest_metadata_and_density_transform(tmp_path):
    incident = _incident(tmp_path, with_particles=False)

    result = pipeline.run_incident(
        str(incident),
        str(tmp_path / "out"),
        readers=metocean.constant_readers(),
        metocean_label="constant",
        mode="reanalysis-backtest",
        cfg=FAST,
    )

    assert result["mode"] == "reanalysis-backtest"
    assert result["calibration"].startswith("heuristic:")
    assert (tmp_path / "out" / "forecast.json").exists()
    with xr.open_dataset(tmp_path / "out" / "forecast_density.nc") as density:
        assert len(density.attrs["transform"]) == 6


def test_forecast_mode_uses_cmems_and_gfs_readers(monkeypatch):
    from backend.pipeline.forecast import metocean as forecast_metocean

    calls = []
    expected_readers = metocean.constant_readers()

    def fake_real_readers(*args):
        calls.append(args)
        return expected_readers

    monkeypatch.setattr(forecast_metocean, "real_readers", fake_real_readers)
    disclosures = []

    readers, label, effective_mode = pipeline._metocean(
        SLICK,
        pd.Timestamp("2026-09-24T06:00:00Z"),
        FAST,
        disclosures,
        mode="forecast",
    )

    assert readers is expected_readers
    assert label == "cmems-forecast+gfs"
    assert effective_mode == "forecast"
    # metocean box is sized by the farthest plausible drift over the horizon
    assert calls and calls[0][0] == metocean.drift_bounds(SLICK, max(FAST.horizons_h))
    assert calls[0][-1].endswith(f"_fwd{max(FAST.horizons_h):g}h")
    assert disclosures == []


def test_forecast_mode_falls_back_to_reanalysis_when_live_source_fails(monkeypatch):
    from backend.pipeline.forecast import metocean as forecast_metocean

    monkeypatch.setattr(
        forecast_metocean,
        "real_readers",
        lambda *args: (_ for _ in ()).throw(RuntimeError("GFS unavailable")),
    )
    expected_readers = metocean.constant_readers()
    monkeypatch.setattr(pipeline.metocean, "real_readers", lambda *args: expected_readers)
    disclosures = []

    readers, label, effective_mode = pipeline._metocean(
        SLICK,
        pd.Timestamp("2026-09-24T06:00:00Z"),
        FAST,
        disclosures,
        mode="forecast",
    )

    assert readers is expected_readers
    assert label == "cmems+era5"
    assert effective_mode == "reanalysis-backtest"
    assert any("Live forecast metocean failed" in disclosure for disclosure in disclosures)


def test_twin_forecast_stays_anchored_near_independent_continuation(tmp_path):
    """A confident synthetic culprit should dominate the forward mixture."""

    import pandas as pd
    from shapely.geometry import Point, shape

    from backend.pipeline.attribution import ais as attribution_ais
    from backend.pipeline.attribution import candidates as attribution_candidates
    from backend.pipeline.attribution import metocean as attribution_metocean
    from backend.pipeline.attribution import simulate as attribution_simulate
    from backend.pipeline.attribution.config import Config
    from backend.pipeline.attribution.synthetic import NOMINAL_CURRENT, NOMINAL_WIND, T_TWIN, twin

    twin_dir = tmp_path / "twin"
    twin_result = twin(1, str(twin_dir), cfg=Config(max_age_h=36, n_particles=20))
    assert twin_result["culprit_rank1"]

    readers = attribution_metocean.constant_readers(NOMINAL_CURRENT, NOMINAL_WIND)
    forecast = pipeline.run_incident(
        str(twin_dir),
        str(tmp_path / "forecast"),
        readers=readers,
        metocean_label="constant (twin nominal)",
        cfg=FAST,
    )

    attribution = json.loads((twin_dir / "attribution.json").read_text())
    top = attribution["ranking"][0]
    mmsi = int(top["mmsi"])
    t0, t1 = (pd.Timestamp(value) for value in top["best_release_window"])
    release = attribution_candidates.Candidate(0, mmsi, t0, t1)
    ais_frame = attribution_ais.load_ais(str(twin_dir / "ais.csv"))
    tracks = {mmsi: frame for mmsi, frame in ais_frame.groupby("MMSI")}

    for horizon in forecast["horizons"]:
        future = T_TWIN + pd.Timedelta(hours=horizon["hours"])
        seeds = attribution_candidates.make_seeds(
            [release],
            tracks,
            future,
            50,
            Config(),
            np.random.default_rng(2),
        )
        longitude, latitude = attribution_simulate.run(seeds, readers, future, Config())
        mean_point = Point(float(np.nanmean(longitude)), float(np.nanmean(latitude)))
        contour90 = shape(horizon["contours"]["0.9"])
        assert contour90.buffer(0.5).contains(mean_point)
