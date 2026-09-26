import numpy as np
import pytest
from shapely.geometry import MultiPolygon, box

from backend.pipeline.attribution.config import Config
from backend.pipeline.attribution.score import Scorer


SLICK = box(71.0, 19.0, 71.05, 19.03)
rng = np.random.default_rng(0)


def _on_slick(n, lon_max=71.05):
    return rng.uniform(71.0, lon_max, n), rng.uniform(19.0, 19.03, n)


def test_particles_on_slick_score_high_and_far_particles_zero():
    scorer = Scorer(SLICK, None, Config())
    lon, lat = _on_slick(500)
    good = scorer.score(lon, lat)
    assert good["precision"] == 1.0 and good["recall"] > 0.9 and good["fit"] > 0.9
    assert scorer.score(lon + 1.0, lat)["fit"] == 0.0


def test_half_covered_slick_has_partial_recall():
    lon, lat = _on_slick(500, lon_max=71.02)
    result = Scorer(SLICK, None, Config()).score(lon, lat)
    assert result["precision"] == 1.0 and 0.4 < result["recall"] < 0.85


def test_particles_outside_footprint_are_ignored_not_penalised():
    scorer = Scorer(SLICK, box(70.9, 18.9, 71.2, 19.2), Config())
    on_lon, on_lat = _on_slick(200)
    off_lon, off_lat = np.full(200, 72.0), np.full(200, 19.0)
    result = scorer.score(np.concatenate([on_lon, off_lon]), np.concatenate([on_lat, off_lat]))
    assert result["precision"] == 1.0 and result["observable_frac"] == pytest.approx(0.5)
    assert scorer.score(off_lon, off_lat) == {"precision": 0.0, "recall": 0.0, "fit": 0.0, "observable_frac": 0.0}


def test_nan_particles_and_multipolygon_slick():
    slick = MultiPolygon([SLICK, box(71.2, 19.0, 71.25, 19.03)])
    result = Scorer(slick, None, Config()).score(
        np.array([np.nan, 71.02, 71.22]), np.array([np.nan, 19.015, 19.015])
    )
    assert result["precision"] == 1.0 and result["observable_frac"] == pytest.approx(2 / 3)
