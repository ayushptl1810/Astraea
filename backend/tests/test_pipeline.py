import json

import pandas as pd

from backend.pipeline.attribution import metocean, pipeline, synthetic
from backend.pipeline.attribution.config import Config


FAST = Config(max_age_h=36, n_particles=20)
SLICK = {
    "type": "Polygon",
    "coordinates": [[[71.0, 19.0], [71.05, 19.0], [71.05, 19.03], [71.0, 19.03], [71.0, 19.0]]],
}


def _stage1(tmp_path, features):
    path = tmp_path / "stage1.geojson"
    path.write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "detection_time": "2025-03-01T06:00:00",
                "features": features,
            }
        )
    )
    return path


def _ais(tmp_path, lon, lat):
    path = tmp_path / "ais.csv"
    times = pd.date_range("2025-03-01T00:00", "2025-03-01T06:00", freq="10min")
    pd.DataFrame(
        {"MMSI": 1, "BaseDateTime": times, "LAT": lat, "LON": lon, "SOG": 12.0, "COG": 90.0}
    ).to_csv(path, index=False)
    return path


def test_no_slick_gives_null_and_no_crash(tmp_path):
    output = pipeline.run(
        _stage1(tmp_path, []),
        _ais(tmp_path, 71.0, 19.0),
        tmp_path / "out",
        readers=metocean.constant_readers(),
        metocean_label="constant",
        cfg=FAST,
    )
    assert output["ranking"] == [] and output["null_hypothesis"]["posterior"] == 1.0
    assert json.loads((tmp_path / "out" / "attribution.json").read_text())["disclosures"]


def test_no_vessel_in_reach_gives_null(tmp_path):
    feature = {"type": "Feature", "geometry": SLICK, "properties": {}}
    output = pipeline.run(
        _stage1(tmp_path, [feature]),
        _ais(tmp_path, 60.0, 25.0),
        tmp_path / "out",
        readers=metocean.constant_readers(),
        metocean_label="constant",
        cfg=FAST,
    )
    assert output["detection_time"] == "2025-03-01T06:00:00+00:00"
    assert output["ranking"] == [] and output["null_hypothesis"]["posterior"] == 1.0


def test_twin_experiment_recovers_culprit(tmp_path):
    result = synthetic.twin(0, str(tmp_path), cfg=FAST)
    assert result["culprit_rank1"], result
    assert result["t0_err_min"] <= FAST.release_step_min + FAST.time_step_min, result
    assert (tmp_path / "particles_at_detection.nc").exists()


def test_twin_without_culprit_does_not_accuse(tmp_path):
    result = synthetic.twin(0, str(tmp_path), cfg=FAST, remove_culprit=True)
    assert result["top_posterior"] < FAST.confident_posterior, result


def _box(lon0, lon1, lat0=19.0, lat1=19.03):
    ring = [[lon0, lat0], [lon1, lat0], [lon1, lat1], [lon0, lat1], [lon0, lat0]]
    return {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [ring]}, "properties": {}}


def test_cluster_features_merges_near_blobs_and_splits_far_ones():
    big, near, far = _box(71.0, 71.05), _box(71.058, 71.06), _box(71.25, 71.26)  # near ~0.8 km, far ~21 km
    clusters = pipeline.cluster_features([far, big, near], gap_m=2500)
    assert len(clusters) == 2
    assert clusters[0] == [big, near]  # largest total area first
    assert clusters[1] == [far]


def test_run_scene_one_attribution_per_incident_and_one_metocean_fetch(tmp_path, monkeypatch):
    fetches = []

    def fake_real_readers(*args):
        fetches.append(args)
        return metocean.constant_readers()

    monkeypatch.setattr(metocean, "real_readers", fake_real_readers)
    stage1 = _stage1(tmp_path, [_box(71.0, 71.05), _box(71.25, 71.26)])
    scene = pipeline.run_scene(stage1, _ais(tmp_path, 60.0, 25.0), tmp_path / "out", cfg=FAST)
    assert len(fetches) == 1  # shared across incidents, not one download per cluster
    assert scene["metocean"] == "cmems+era5"
    assert [i["incident"] for i in scene["incidents"]] == ["incident_01", "incident_02"]
    for incident in scene["incidents"]:
        result = json.loads((tmp_path / "out" / incident["attribution"]).read_text())
        assert result["null_hypothesis"]["posterior"] == 1.0
    assert json.loads((tmp_path / "out" / "scene.json").read_text())["n_blobs"] == 2


def test_run_scene_no_slick(tmp_path):
    scene = pipeline.run_scene(_stage1(tmp_path, []), _ais(tmp_path, 71.0, 19.0), tmp_path / "out",
                               readers=metocean.constant_readers(), cfg=FAST)
    assert scene["incidents"] == [] and scene["disclosures"]


def _box(lon0, lon1, lat0=19.0, lat1=19.03):
    ring = [[lon0, lat0], [lon1, lat0], [lon1, lat1], [lon0, lat1], [lon0, lat0]]
    return {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [ring]}, "properties": {}}


def test_cluster_features_merges_near_blobs_and_splits_far_ones():
    big, near, far = _box(71.0, 71.05), _box(71.058, 71.06), _box(71.25, 71.26)  # near ~0.8 km, far ~21 km
    clusters = pipeline.cluster_features([far, big, near], gap_m=2500)
    assert len(clusters) == 2
    assert clusters[0] == [big, near]  # largest total area first
    assert clusters[1] == [far]


def test_run_scene_one_attribution_per_incident_and_one_metocean_fetch(tmp_path, monkeypatch):
    fetches = []

    def fake_real_readers(*args):
        fetches.append(args)
        return metocean.constant_readers()

    monkeypatch.setattr(metocean, "real_readers", fake_real_readers)
    stage1 = _stage1(tmp_path, [_box(71.0, 71.05), _box(71.25, 71.26)])
    scene = pipeline.run_scene(stage1, _ais(tmp_path, 60.0, 25.0), tmp_path / "out", cfg=FAST)
    assert len(fetches) == 1  # shared across incidents, not one download per cluster
    assert scene["metocean"] == "cmems+era5"
    assert [i["incident"] for i in scene["incidents"]] == ["incident_01", "incident_02"]
    for incident in scene["incidents"]:
        result = json.loads((tmp_path / "out" / incident["attribution"]).read_text())
        assert result["null_hypothesis"]["posterior"] == 1.0
    assert json.loads((tmp_path / "out" / "scene.json").read_text())["n_blobs"] == 2


def test_run_scene_no_slick(tmp_path):
    scene = pipeline.run_scene(_stage1(tmp_path, []), _ais(tmp_path, 71.0, 19.0), tmp_path / "out",
                               readers=metocean.constant_readers(), cfg=FAST)
    assert scene["incidents"] == [] and scene["disclosures"]
