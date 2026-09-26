import json

import pandas as pd
import pytest

from backend.pipeline.attribution.ais_import import convert_file


def test_convert_spire_positions_json_to_stage2_csv_and_metadata(tmp_path):
    source = tmp_path / "spire.json"
    source.write_text(
        json.dumps(
            {
                "data": [
                    {
                        "mmsi": 247594000,
                        "timestamp": "2019-03-13T18:12:47+00:00",
                        "geometry": {"type": "Point", "coordinates": [-5.7, 46.1]},
                        "speed": 12.5,
                        "course": 282.0,
                        "heading": 280.0,
                    }
                ]
            }
        )
    )
    output = tmp_path / "ais.csv"

    metadata = convert_file(
        [source],
        output,
        source_name="Spire Maritime Historical Positions",
        source_url="https://example.test/order/123",
    )

    frame = pd.read_csv(output)
    assert list(frame.columns) == [
        "MMSI",
        "BaseDateTime",
        "LAT",
        "LON",
        "SOG",
        "COG",
        "Heading",
        "VesselName",
        "IMO",
        "VesselType",
        "Length",
    ]
    assert frame.iloc[0][["MMSI", "LAT", "LON", "SOG", "COG"]].tolist() == [
        247594000,
        46.1,
        -5.7,
        12.5,
        282.0,
    ]
    assert metadata["synthetic"] is False
    assert metadata["rows"] == 1
    assert metadata["mmsi"] == [247594000]
    assert json.loads(output.with_name("ais.metadata.json").read_text())["sha256"] == metadata["sha256"]


def test_convert_accepts_marinecadastre_aliases_and_drops_invalid_rows(tmp_path):
    source = tmp_path / "marinecadastre.csv"
    source.write_text(
        "mmsi,base_date_time,lat,lon,sog,cog\n"
        "111,2025-03-01T00:00:00Z,19.0,71.0,10,90\n"
        "111,2025-03-01T00:01:00Z,91,181,102.3,360\n"
    )
    output = tmp_path / "ais.csv"

    metadata = convert_file([source], output, source_name="NOAA MarineCadastre")

    frame = pd.read_csv(output)
    assert len(frame) == 1
    assert frame.loc[0, "BaseDateTime"] == "2025-03-01T00:00:00+00:00"
    assert metadata["rows"] == 1


def test_convert_rejects_missing_position_fields(tmp_path):
    source = tmp_path / "bad.csv"
    source.write_text("mmsi,timestamp,latitude\n1,2025-01-01,0\n")

    with pytest.raises(ValueError, match="missing required AIS fields"):
        convert_file([source], tmp_path / "ais.csv", source_name="test")
