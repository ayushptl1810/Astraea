"""Download NOAA MarineCadastre daily AIS and crop it to a bounding box.

Real, free, US-waters only (2009-2023). Output uses the Stage 2 CSV contract
(same columns as ais.synthetic.csv), so it can be passed straight to run_scene.

    PYTHONPATH=. venv/bin/python backend/scripts/fetch_noaa_ais.py \
        backend/data/real_cases/huntington-beach-2021/ais.csv \
        --start 2021-09-30 --end 2021-10-03 \
        --bbox -119.0 32.9 -117.3 34.0   # west south east north
"""

from __future__ import annotations

import argparse
import io
import tempfile
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

URL = "https://coast.noaa.gov/htdata/CMSP/AISDataHandler/{y}/AIS_{y}_{m:02d}_{d:02d}.zip"
COLUMNS = ["MMSI", "BaseDateTime", "LAT", "LON", "SOG", "COG", "Heading", "VesselName", "IMO", "VesselType", "Length"]


def fetch_day(day: pd.Timestamp, bbox: tuple[float, float, float, float]) -> pd.DataFrame:
    west, south, east, north = bbox
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / "day.zip"
        urllib.request.urlretrieve(URL.format(y=day.year, m=day.month, d=day.day), archive)
        with zipfile.ZipFile(archive) as zf:
            name = next(n for n in zf.namelist() if n.lower().endswith(".csv"))
            parts = []
            with zf.open(name) as handle:
                for chunk in pd.read_csv(io.TextIOWrapper(handle), usecols=COLUMNS, chunksize=500_000):
                    parts.append(chunk[chunk.LAT.between(south, north) & chunk.LON.between(west, east)])
    return pd.concat(parts, ignore_index=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out")
    parser.add_argument("--start", required=True)
    parser.add_argument("--end", required=True)
    parser.add_argument("--bbox", type=float, nargs=4, required=True, metavar=("W", "S", "E", "N"))
    args = parser.parse_args()
    frames = [fetch_day(day, tuple(args.bbox)) for day in pd.date_range(args.start, args.end)]
    result = pd.concat(frames, ignore_index=True).sort_values(["MMSI", "BaseDateTime"])
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(args.out, index=False)
    print(f"{len(result)} rows, {result.MMSI.nunique()} vessels -> {args.out}")


if __name__ == "__main__":
    main()
