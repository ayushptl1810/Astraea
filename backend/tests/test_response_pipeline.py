import numpy as np
import pandas as pd
import xarray as xr

from response.pipeline import recommend_from_metocean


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
