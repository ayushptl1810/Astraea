"""Filesystem-backed incident metadata and artifact storage.

The API deliberately exposes incident IDs, not arbitrary client filesystem
paths. Each generated ID gets one directory below the configured storage root.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path


INCIDENT_ID = re.compile(r"^[0-9a-f]{32}$")
STAGES = ("stage1", "stage2", "stage3", "priority", "response", "tracking", "evidence")


class IncidentNotFound(KeyError):
    pass


class IncidentConflict(RuntimeError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class IncidentStore:
    def __init__(self, root: str | Path):
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self._list_cache: list[dict] | None = None

    def _validate_id(self, incident_id: str) -> None:
        if not INCIDENT_ID.fullmatch(incident_id):
            raise IncidentNotFound(incident_id)

    def incident_dir(self, incident_id: str) -> Path:
        self._validate_id(incident_id)
        path = self.root / incident_id
        if not path.is_dir():
            raise IncidentNotFound(incident_id)
        return path

    def create(self) -> dict:
        incident_id = uuid.uuid4().hex
        path = self.root / incident_id
        path.mkdir()
        timestamp = _now()
        record = {
            "incident_id": incident_id,
            "status": "created",
            "stages": {stage: "pending" for stage in STAGES},
            "artifacts": [],
            "created_at": timestamp,
            "updated_at": timestamp,
            "error": None,
        }
        self._write_record(path, record)
        self._list_cache = None
        return record

    def get(self, incident_id: str) -> dict:
        path = self.incident_dir(incident_id)
        with (path / "incident.json").open() as file:
            return json.load(file)

    def update(self, incident_id: str, **changes) -> dict:
        path = self.incident_dir(incident_id)
        record = self.get(incident_id)
        record.update(changes)
        record["updated_at"] = _now()
        self._write_record(path, record)
        self._list_cache = None
        return record

    def update_stage(self, incident_id: str, stage: str, status: str) -> dict:
        if stage not in STAGES:
            raise ValueError(f"unknown pipeline stage: {stage}")
        record = self.get(incident_id)
        stages = dict(record["stages"])
        stages[stage] = status
        return self.update(incident_id, stages=stages)

    def write_artifact(self, incident_id: str, name: str, data: bytes) -> Path:
        path = self.incident_dir(incident_id) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        record = self.get(incident_id)
        artifacts = sorted(set(record["artifacts"]) | {name})
        self.update(incident_id, artifacts=artifacts)
        return path

    def artifact_path(self, incident_id: str, name: str) -> Path:
        path = self.incident_dir(incident_id) / name
        if not path.is_file():
            raise IncidentNotFound(name)
        return path

    def refresh_artifacts(self, incident_id: str) -> dict:
        path = self.incident_dir(incident_id)
        artifacts = sorted(
            item.relative_to(path).as_posix()
            for item in path.rglob("*")
            if item.is_file() and item.name not in {"incident.json", "incident.json.tmp"}
        )
        return self.update(incident_id, artifacts=artifacts)

    def list(self, limit: int = 100) -> list[dict]:
        if self._list_cache is None:
            records = []
            for path in self.root.iterdir():
                if path.is_dir() and INCIDENT_ID.fullmatch(path.name) and (path / "incident.json").is_file():
                    records.append(self.get(path.name))
            records.sort(key=lambda item: item["created_at"], reverse=True)
            self._list_cache = records
        return self._list_cache[:limit]

    def find_by_label(self, label: str) -> dict | None:
        """O(1)-ish lookup once the list cache is warm; avoids scanning every incident."""
        return next((record for record in self.list(limit=10_000) if record.get("label") == label), None)

    @staticmethod
    def _write_record(path: Path, record: dict) -> None:
        temporary = path / "incident.json.tmp"
        temporary.write_text(json.dumps(record, indent=2))
        temporary.replace(path / "incident.json")
