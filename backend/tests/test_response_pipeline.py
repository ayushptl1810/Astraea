import json

import numpy as np
import pandas as pd
import xarray as xr

from backend.pipeline.response.pipeline import recommend_from_metocean


def _write_dataset(path, values, variable, dims=("time", "latitude", "longitude")):
    xr.Dataset(
        {variable: (dims, np.asarray(values, dtype=np.float32))},
        coords={
            "time": pd.date_range("2025-03-01", periods=1, freq="h"),
            "latitude": [19.0],
            "longitude": [71.0],
        },
    ).to_netcdf(path)


def _write_components(path, components):
    xr.Dataset(
        {
            variable: (("time", "latitude", "longitude"), np.asarray(values, dtype=np.float32))
            for variable, values in components.items()
        },
        coords={
            "time": pd.date_range("2025-03-01", periods=1, freq="h"),
            "latitude": [19.0],
            "longitude": [71.0],
        },
    ).to_netcdf(path)


def test_recommend_from_metocean_reads_wind_wave_and_current_components(tmp_path):
    wind = tmp_path / "wind.nc"
    waves = tmp_path / "waves.nc"
    currents = tmp_path / "currents.nc"
    _write_components(wind, {"u10": [[[8.0]]], "v10": [[[0.0]]]})
    _write_dataset(waves, [[[0.5]]], "swh")
    _write_components(currents, {"uo": [[[0.2]]], "vo": [[[0.0]]]})

    result = recommend_from_metocean(
        str(wind), str(waves), str(currents), longitude=71.0, latitude=19.0
    )

    assert any(item["tactic"] == "mechanical_recovery" for item in result)
    assert any(item["tactic"] == "dispersant" for item in result)


def _write_grid(path, variable, values):
    xr.Dataset(
        {variable: (("time", "latitude", "longitude"), np.asarray([values], dtype=np.float32))},
        coords={
            "time": pd.date_range("2025-03-01", periods=1, freq="h"),
            "latitude": [19.0, 19.25],
            "longitude": [71.0, 71.25],
        },
    ).to_netcdf(path)


def test_land_masked_nearest_cell_falls_back_to_nearby_sea_mean(tmp_path):
    from backend.pipeline.response.pipeline import _sample

    path = tmp_path / "waves.nc"
    _write_grid(path, "swh", [[np.nan, 1.0], [2.0, 3.0]])  # nearest cell (19.0, 71.0) is land
    assert _sample(str(path), ("swh",), 71.0, 19.0) == 2.0


def _incident(tmp_path, lon=72.8, lat=18.9):
    incident = tmp_path / "incident"
    incident.mkdir()
    ring = [[lon, lat], [lon + 0.01, lat], [lon + 0.01, lat + 0.01], [lon, lat + 0.01], [lon, lat]]
    feature = {"type": "Feature", "properties": {}, "geometry": {"type": "Polygon", "coordinates": [ring]}}
    (incident / "stage1.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [feature]}))
    (incident / "attribution.json").write_text(
        json.dumps({"incident_id": "inc1", "detection_time": "2025-03-01T00:00:00+00:00"})
    )
    return incident


def test_respond_writes_conditions_tactics_and_authority(tmp_path, monkeypatch):
    from backend.pipeline.attribution import metocean
    from backend.pipeline.response.pipeline import respond

    def fake(filler):
        def fetch(bbox, t_start, t_end, path):
            filler(path)
            return path

        return fetch

    monkeypatch.setattr(metocean, "fetch_wind", fake(lambda p: _write_components(p, {"u10": [[[8.0]]], "v10": [[[0.0]]]})))
    monkeypatch.setattr(metocean, "fetch_currents", fake(lambda p: _write_components(p, {"uo": [[[0.2]]], "vo": [[[0.0]]]})))
    monkeypatch.setattr(metocean, "fetch_waves", fake(lambda p: _write_dataset(p, [[[0.5]]], "swh")))

    result = respond(str(_incident(tmp_path)), str(tmp_path / "cache"))
    assert result["conditions"] == {"wind_speed_ms": 8.0, "wave_height_m": 0.5, "current_speed_ms": 0.2}
    assert any(item["tactic"] == "mechanical_recovery" for item in result["tactics"])
    assert result["coordinating_authority"]["region"] == "West"
    assert result["gaps"] == []


def test_respond_reports_metocean_failure_as_gap(tmp_path, monkeypatch):
    from backend.pipeline.attribution import metocean
    from backend.pipeline.response.pipeline import respond

    def broken(*args):
        raise ConnectionError("CDS unreachable")

    monkeypatch.setattr(metocean, "fetch_wind", broken)
    result = respond(str(_incident(tmp_path, lon=48.7, lat=28.4)), str(tmp_path / "cache"))
    assert result["tactics"] is None and result["coordinating_authority"] is None
    assert any("CDS unreachable" in gap for gap in result["gaps"])
    assert any("outside Indian waters" in gap for gap in result["gaps"])


def test_covering_cache_reuses_stage2_file_that_contains_the_slick(tmp_path):
    import pandas as pd
    from shapely.geometry import Point

    from backend.pipeline.response.pipeline import _covering

    when = pd.Timestamp("2021-10-03T01:49:52", tz="UTC")
    inside = tmp_path / "20211003T014952_33.711_-118.170_wind.nc"
    xr.Dataset(
        {"u10": (("time", "latitude", "longitude"), np.zeros((2, 2, 2)))},
        coords={"time": pd.to_datetime(["2021-10-02", "2021-10-04"]), "latitude": [33.0, 34.0], "longitude": [-119.0, -117.0]},
    ).to_netcdf(inside)
    assert _covering(str(tmp_path), when, "wind", Point(-117.98, 33.62)) == str(inside)
    assert _covering(str(tmp_path), when, "wind", Point(-110.0, 33.62)) is None
