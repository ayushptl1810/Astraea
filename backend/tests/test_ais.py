import numpy as np
import pandas as pd
import pytest

from backend.pipeline.attribution import ais
from backend.pipeline.attribution.config import Config


CSV = """MMSI,BaseDateTime,LAT,LON,SOG,COG,Heading,VesselName,IMO,VesselType,Length
111,2025-03-01T00:00:00,19.0,71.0,10.0,90.0,90,A,IMO1,80,200
111,2025-03-01T00:10:00,19.0,71.05,10.0,90.0,90,A,IMO1,80,200
111,2025-03-01T01:00:00,19.0,71.10,4.0,90.0,90,A,IMO1,80,200
222,2025-03-01T00:00:00,91.0,181.0,102.3,360.0,511,B,,30,50
222,2025-03-01T00:05:00,25.0,60.0,102.3,360.0,511,B,,30,50
"""


@pytest.fixture
def csv_path(tmp_path):
    path = tmp_path / "ais.csv"
    path.write_text(CSV)
    return path


def test_load_parses_utc_and_drops_sentinels(csv_path):
    df = ais.load_ais(csv_path)
    assert str(df["BaseDateTime"].dt.tz) == "UTC"
    assert len(df[df.MMSI == 222]) == 1
    assert df.loc[df.MMSI == 222, "SOG"].isna().all()
    assert df.loc[df.MMSI == 222, "COG"].isna().all()


def test_load_rejects_missing_columns(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("MMSI,LAT,LON\n1,0,0\n")
    with pytest.raises(ValueError, match="BaseDateTime"):
        ais.load_ais(path)


def test_prefilter_keeps_only_reachable_vessels_in_window(csv_path):
    df = ais.load_ais(csv_path)
    detection_time = pd.Timestamp("2025-03-01T02:00:00Z")
    tracks = ais.prefilter(df, 71.0, 19.0, 1000.0, detection_time, Config(max_age_h=12))
    assert list(tracks) == [111]


def test_position_at_interpolates_and_is_nan_outside(csv_path):
    track = ais.load_ais(csv_path).query("MMSI == 111")
    lon, lat = ais.position_at(track, pd.DatetimeIndex(["2025-03-01T00:05:00Z", "2025-03-01T05:00:00Z"]))
    assert lon[0] == pytest.approx(71.025)
    assert np.isnan(lon[1])


def test_behaviour_features_flag_gap_speed_drop_and_tanker(csv_path):
    track = ais.load_ais(csv_path).query("MMSI == 111")
    assert ais.behaviour_features(track, Config()) == {
        "ais_gap": 1.0,
        "speed_drop": 1.0,
        "course_dev": 0.0,
        "type": 1.0,
    }
    assert ais.gaps(track, Config()) == [("2025-03-01T00:10:00+00:00", "2025-03-01T01:00:00+00:00")]
