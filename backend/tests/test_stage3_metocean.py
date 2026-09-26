import numpy as np
import pandas as pd
import xarray as xr

from backend.pipeline.forecast import metocean


def test_gfs_cycle_is_the_previous_completed_six_hour_cycle():
    detection = pd.Timestamp("2026-09-24T14:15:00Z")

    assert metocean.gfs_cycle_for(detection) == pd.Timestamp("2026-09-24T06:00:00Z")


def test_gfs_filter_url_selects_regional_ten_metre_winds():
    cycle = pd.Timestamp("2026-09-24T06:00:00Z")
    valid = pd.Timestamp("2026-09-24T15:00:00Z")

    url = metocean.gfs_filter_url(cycle, valid, (70.0, 18.0, 72.0, 20.0))

    assert "filter_gfs_0p25.pl" in url
    assert "file=gfs.t06z.pgrb2.0p25.f009" in url
    assert "lev_10_m_above_ground=on" in url
    assert "var_UGRD=on" in url and "var_VGRD=on" in url
    assert "leftlon=70" in url and "rightlon=72" in url
    assert "toplat=20" in url and "bottomlat=18" in url
    assert "dir=%2Fgfs.20260924%2F06%2Fatmos" in url


def test_gfs_valid_times_bracket_requested_window():
    cycle = pd.Timestamp("2026-09-24T06:00:00Z")

    valid_times = metocean.gfs_valid_times(
        pd.Timestamp("2026-09-24T10:15:00Z"),
        pd.Timestamp("2026-09-24T17:15:00Z"),
        cycle,
    )

    assert valid_times == [
        pd.Timestamp("2026-09-24T09:00:00Z"),
        pd.Timestamp("2026-09-24T12:00:00Z"),
        pd.Timestamp("2026-09-24T15:00:00Z"),
        pd.Timestamp("2026-09-24T18:00:00Z"),
    ]


def test_normalize_gfs_wind_produces_open_drift_cf_dataset():
    source = xr.Dataset(
        {
            "u10": (("latitude", "longitude"), np.array([[1.0, 2.0], [3.0, 4.0]])),
            "v10": (("latitude", "longitude"), np.zeros((2, 2))),
        },
        coords={"latitude": [20.0, 19.0], "longitude": [70.0, 71.0]},
    )

    normalized = metocean.normalize_gfs_wind(
        source, pd.Timestamp("2026-09-24T15:00:00Z")
    )

    assert set(normalized.data_vars) == {"x_wind", "y_wind"}
    assert normalized.sizes == {"time": 1, "latitude": 2, "longitude": 2}
    assert list(normalized.latitude.values) == [19.0, 20.0]
    assert normalized.x_wind.attrs["standard_name"] == "eastward_wind"
    assert normalized.y_wind.attrs["standard_name"] == "northward_wind"
    np.testing.assert_allclose(normalized.x_wind.isel(time=0), [[3.0, 4.0], [1.0, 2.0]])


def test_fetch_gfs_wind_downloads_once_then_uses_cache(tmp_path):
    output = tmp_path / "gfs_wind.nc"
    downloads = []

    def fake_download(url, path):
        downloads.append((url, path))
        path.write_bytes(b"filtered-grib2")

    def fake_decode(path, valid_time):
        return xr.Dataset(
            {
                "x_wind": (("time", "latitude", "longitude"), [[[5.0]]]),
                "y_wind": (("time", "latitude", "longitude"), [[[2.0]]]),
            },
            coords={"time": [valid_time], "latitude": [19.0], "longitude": [71.0]},
        )

    kwargs = {
        "cycle": pd.Timestamp("2026-09-24T06:00:00Z"),
        "downloader": fake_download,
        "decoder": fake_decode,
        "request_interval_s": 0.0,
    }
    first = metocean.fetch_gfs_wind(
        (70.0, 18.0, 72.0, 20.0),
        pd.Timestamp("2026-09-24T10:15:00Z"),
        pd.Timestamp("2026-09-24T11:15:00Z"),
        str(output),
        **kwargs,
    )
    second = metocean.fetch_gfs_wind(
        (70.0, 18.0, 72.0, 20.0),
        pd.Timestamp("2026-09-24T10:15:00Z"),
        pd.Timestamp("2026-09-24T11:15:00Z"),
        str(output),
        **kwargs,
    )

    assert first == second == str(output)
    assert len(downloads) == 2
    with xr.open_dataset(output) as dataset:
        assert set(dataset.data_vars) == {"x_wind", "y_wind"}
