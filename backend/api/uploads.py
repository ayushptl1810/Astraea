"""Bounded, allow-listed upload handling for incident creation."""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass

from fastapi import UploadFile


@dataclass
class UploadError(ValueError):
    message: str
    status_code: int = 422

    def __str__(self) -> str:
        return self.message


async def read_upload(
    upload: UploadFile,
    *,
    allowed_suffixes: set[str],
    max_bytes: int,
) -> bytes:
    filename = (upload.filename or "").lower()
    if not any(filename.endswith(suffix) for suffix in allowed_suffixes):
        raise UploadError(f"{upload.filename!r} has an unsupported file extension")

    chunks: list[bytes] = []
    total = 0
    while chunk := await upload.read(1024 * 1024):
        total += len(chunk)
        if total > max_bytes:
            raise UploadError(f"{upload.filename!r} exceeds the upload size limit", status_code=413)
        chunks.append(chunk)
    await upload.close()
    if not chunks:
        raise UploadError(f"{upload.filename!r} is empty")
    return b"".join(chunks)


def validate_stage1_geojson(data: bytes) -> None:
    try:
        document = json.loads(data)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise UploadError("stage1_geojson must be valid JSON") from error
    if (
        not isinstance(document, dict)
        or document.get("type") != "FeatureCollection"
        or not isinstance(document.get("features"), list)
    ):
        raise UploadError("stage1_geojson must be a GeoJSON FeatureCollection")


def validate_ais_csv(data: bytes) -> None:
    try:
        text = data.decode("utf-8-sig")
        header = next(csv.reader(io.StringIO(text)))
    except (UnicodeDecodeError, StopIteration, csv.Error) as error:
        raise UploadError("ais_csv must be a readable CSV") from error
    required = {"MMSI", "BaseDateTime", "LAT", "LON", "SOG", "COG"}
    missing = sorted(required - set(header))
    if missing:
        raise UploadError(f"ais_csv is missing required columns: {missing}")
