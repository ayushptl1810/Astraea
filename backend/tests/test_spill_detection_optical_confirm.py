import json
from types import SimpleNamespace

import pandas as pd
import pytest

from backend.pipeline.spill_detection import optical_confirm

STAGE1 = {
    "features": [
        {"geometry": {"type": "Polygon", "coordinates": [[[0, 0], [0, 1], [1, 1], [1, 0], [0, 0]]]}}
    ]
}


@pytest.fixture
def stage1_path(tmp_path):
    path = tmp_path / "stage1.geojson"
    path.write_text(json.dumps(STAGE1))
    return str(path)


def test_confirm_not_applicable_when_no_slick(tmp_path):
    path = tmp_path / "stage1.geojson"
    path.write_text(json.dumps({"features": []}))
    result = optical_confirm.confirm(str(path), pd.Timestamp("2020-01-01", tz="UTC"))
    assert result["status"] == "not_applicable"


def test_confirm_unavailable_when_no_scene_found(stage1_path, monkeypatch):
    monkeypatch.setattr(optical_confirm, "_search_scene", lambda bbox, t: None)
    result = optical_confirm.confirm(stage1_path, pd.Timestamp("2020-01-01", tz="UTC"))
    assert result["status"] == "unavailable"
    assert "no Sentinel-2 pass" in result["reason"]


def test_confirm_unavailable_when_aoi_cloud_cover_high(stage1_path, monkeypatch):
    item = SimpleNamespace(id="S2X", datetime=pd.Timestamp("2020-01-01", tz="UTC"), properties={"eo:cloud_cover": 10.0})
    monkeypatch.setattr(optical_confirm, "_search_scene", lambda bbox, t: item)
    monkeypatch.setattr(optical_confirm, "_cloud_fraction", lambda item, geom: 0.9)
    result = optical_confirm.confirm(stage1_path, pd.Timestamp("2020-01-01", tz="UTC"))
    assert result["status"] == "unavailable"
    assert "cloud cover" in result["reason"]


def test_confirm_confirmed_on_strong_nir_red_dip(stage1_path, monkeypatch):
    item = SimpleNamespace(id="S2X", datetime=pd.Timestamp("2020-01-01", tz="UTC"), properties={"eo:cloud_cover": 5.0})
    monkeypatch.setattr(optical_confirm, "_search_scene", lambda bbox, t: item)
    monkeypatch.setattr(optical_confirm, "_cloud_fraction", lambda item, geom: 0.1)
    monkeypatch.setattr(
        optical_confirm,
        "_spectral_anomaly",
        lambda item, geom: {"interior_nir_red": 0.5, "surrounding_nir_red": 1.0},
    )
    result = optical_confirm.confirm(stage1_path, pd.Timestamp("2020-01-01", tz="UTC"))
    assert result["status"] == "confirmed"


def test_confirm_inconclusive_on_weak_dip_never_contradicted(stage1_path, monkeypatch):
    item = SimpleNamespace(id="S2X", datetime=pd.Timestamp("2020-01-01", tz="UTC"), properties={"eo:cloud_cover": 5.0})
    monkeypatch.setattr(optical_confirm, "_search_scene", lambda bbox, t: item)
    monkeypatch.setattr(optical_confirm, "_cloud_fraction", lambda item, geom: 0.1)
    monkeypatch.setattr(
        optical_confirm,
        "_spectral_anomaly",
        lambda item, geom: {"interior_nir_red": 0.95, "surrounding_nir_red": 1.0},
    )
    result = optical_confirm.confirm(stage1_path, pd.Timestamp("2020-01-01", tz="UTC"))
    assert result["status"] == "inconclusive"
