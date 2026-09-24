"""Normalize provider AIS exports into the Stage 2 CSV contract.

This module deliberately does not download data. Historical AIS is commonly
licensed or delivered through an authenticated order. It converts the CSV or
JSON export from that provider, records provenance beside the normalized file,
and leaves the raw export untouched for auditability.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd


OUTPUT_COLUMNS = [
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

_ALIASES = {
    "MMSI": ("mmsi", "ssvid", "vesselmmsi"),
    "BaseDateTime": ("basedatetime", "timestamp", "time", "dtg", "dtposutc", "tsposutc"),
    "LAT": ("lat", "latitude"),
    "LON": ("lon", "longitude"),
    "SOG": ("sog", "speed", "speedoverground"),
    "COG": ("cog", "course", "courseoverground"),
    "Heading": ("heading",),
    "VesselName": ("vesselname", "shipname", "name"),
    "IMO": ("imo",),
    "VesselType": ("vesseltype", "vesseltypecode", "shiptype"),
    "Length": ("length", "shiplength"),
}


def _key(value: Any) -> str:
    return "".join(character for character in str(value).lower() if character.isalnum())


def _rows_from_json(path: Path) -> list[dict[str, Any]]:
    document = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(document, dict) and isinstance(document.get("features"), list):
        records = document["features"]
    elif isinstance(document, dict) and isinstance(document.get("data"), list):
        records = document["data"]
    elif isinstance(document, list):
        records = document
    else:
        raise ValueError(f"{path} does not contain a list, data array, or GeoJSON features array")

    rows: list[dict[str, Any]] = []
    for item in records:
        if not isinstance(item, dict):
            continue
        row = dict(item.get("properties", item))
        geometry = item.get("geometry") or row.get("geometry") or row.get("position")
        if isinstance(geometry, dict):
            coordinates = geometry.get("coordinates")
            if isinstance(coordinates, (list, tuple)) and len(coordinates) >= 2:
                row.setdefault("longitude", coordinates[0])
                row.setdefault("latitude", coordinates[1])
        rows.append(row)
    return rows


def _read_source(path: Path) -> pd.DataFrame:
    if path.suffix.lower() in {".json", ".geojson"}:
        rows = _rows_from_json(path)
        return pd.DataFrame(rows)
    if path.suffix.lower() == ".csv":
        return pd.read_csv(path)
    raise ValueError(f"unsupported AIS input {path}; use .csv, .json, or .geojson")


def _column(frame: pd.DataFrame, canonical: str) -> pd.Series | None:
    by_key = {_key(column): column for column in frame.columns}
    for alias in _ALIASES[canonical]:
        original = by_key.get(_key(alias))
        if original is not None:
            return frame[original]
    return None


def _normalise_frame(frames: list[pd.DataFrame]) -> pd.DataFrame:
    if not frames:
        raise ValueError("no AIS rows were supplied")
    source = pd.concat(frames, ignore_index=True, sort=False)

    normalized: dict[str, pd.Series] = {}
    missing = []
    for canonical in OUTPUT_COLUMNS:
        values = _column(source, canonical)
        if values is None:
            if canonical in {"MMSI", "BaseDateTime", "LAT", "LON"}:
                missing.append(canonical)
            values = pd.Series(pd.NA, index=source.index)
        normalized[canonical] = values
    if missing:
        raise ValueError(f"missing required AIS fields: {sorted(missing)}")

    result = pd.DataFrame(normalized)
    for column in ("MMSI", "LAT", "LON", "SOG", "COG", "Heading", "IMO", "VesselType", "Length"):
        result[column] = pd.to_numeric(result[column], errors="coerce")
    result["MMSI"] = result["MMSI"].round().astype("Int64")
    result["BaseDateTime"] = pd.to_datetime(result["BaseDateTime"], utc=True, errors="coerce")
    result = result.dropna(subset=["MMSI", "BaseDateTime", "LAT", "LON"])
    result = result[result["LAT"].between(-90, 90) & result["LON"].between(-180, 180)]
    result.loc[result["SOG"] >= 102.3, "SOG"] = float("nan")
    result.loc[result["COG"] >= 360, "COG"] = float("nan")
    result = result.drop_duplicates(["MMSI", "BaseDateTime"])
    result = result.sort_values(["MMSI", "BaseDateTime"]).reset_index(drop=True)
    result["BaseDateTime"] = result["BaseDateTime"].map(lambda value: value.isoformat())
    return result[OUTPUT_COLUMNS]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def convert_file(
    inputs: list[str | Path],
    output: str | Path,
    *,
    source_name: str,
    source_url: str | None = None,
    retrieved_at: str | None = None,
    metadata_path: str | Path | None = None,
) -> dict[str, Any]:
    """Convert one or more provider exports and write a provenance sidecar."""
    paths = [Path(path) for path in inputs]
    frame = _normalise_frame([_read_source(path) for path in paths])
    output_path = Path(output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(output_path, index=False)

    metadata = {
        "schema": "MarineCadastre AccessAIS-compatible",
        "synthetic": False,
        "source": source_name,
        "source_url": source_url,
        "retrieved_at": retrieved_at or datetime.now(timezone.utc).isoformat(),
        "input_files": [path.name for path in paths],
        "rows": int(len(frame)),
        "mmsi": [int(value) for value in frame["MMSI"].drop_duplicates().tolist()],
        "coverage_start": frame["BaseDateTime"].min() if len(frame) else None,
        "coverage_end": frame["BaseDateTime"].max() if len(frame) else None,
        "sha256": _sha256(output_path),
    }
    sidecar = Path(metadata_path) if metadata_path else output_path.with_name("ais.metadata.json")
    sidecar.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    return metadata


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="+", type=Path, help="provider CSV/JSON/GeoJSON export(s)")
    parser.add_argument("--output", required=True, type=Path, help="normalized Stage 2 AIS CSV")
    parser.add_argument("--source", required=True, dest="source_name", help="provider/dataset name")
    parser.add_argument("--source-url", help="order or dataset URL")
    parser.add_argument("--retrieved-at", help="UTC ISO timestamp; defaults to now")
    parser.add_argument("--metadata", type=Path, help="provenance sidecar path")
    args = parser.parse_args()
    metadata = convert_file(
        args.inputs,
        args.output,
        source_name=args.source_name,
        source_url=args.source_url,
        retrieved_at=args.retrieved_at,
        metadata_path=args.metadata,
    )
    print(f"{metadata['rows']} AIS rows, {len(metadata['mmsi'])} vessel(s) -> {args.output}")
    print(f"provenance -> {args.metadata or args.output.with_name('ais.metadata.json')}")


if __name__ == "__main__":
    main()
