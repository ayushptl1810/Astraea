import numpy as np
import pandas as pd
import pytest

from backend.pipeline.attribution import ais, synthetic
from backend.pipeline.attribution.config import Config


T = pd.Timestamp("2025-03-01T06:00Z")


def test_make_traffic_schema_and_speed():
    df = synthetic.make_traffic(71.0, 19.0, T, 5, 12, np.random.default_rng(0))
    assert set(ais.REQUIRED) <= set(df.columns) and df.MMSI.nunique() == 5
    one = df[df.MMSI == df.MMSI.iloc[0]]
    distance = ais.haversine_m(one.LON.iloc[0], one.LAT.iloc[0], one.LON.iloc[-1], one.LAT.iloc[-1])
    assert distance / (12 * 3600) == pytest.approx(one.SOG.iloc[0] * 0.514444, rel=0.02)


def test_plant_culprit_adds_detectable_behaviour_and_survives_csv(tmp_path):
    df = synthetic.make_traffic(71.0, 19.0, T, 5, 12, np.random.default_rng(0))
    culprit = int(df.MMSI.iloc[0])
    planted = synthetic.plant_culprit(df, culprit, T - pd.Timedelta(hours=5))
    features = ais.behaviour_features(planted[planted.MMSI == culprit], Config())
    assert features["ais_gap"] == 1.0 and features["speed_drop"] == 1.0 and features["type"] == 1.0
    planted.to_csv(tmp_path / "a.csv", index=False)
    assert len(ais.load_ais(tmp_path / "a.csv")) == len(planted)
