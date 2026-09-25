"""USP 4: persist and aggregate Stage 2 vessel rankings across incidents."""

import argparse
import json
import sqlite3
from datetime import datetime, timezone


_SCHEMA = """
CREATE TABLE IF NOT EXISTS incidents (
    incident_id TEXT PRIMARY KEY,
    detection_time TEXT NOT NULL,
    source TEXT,
    ingested_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sightings (
    incident_id TEXT NOT NULL,
    mmsi INTEGER NOT NULL,
    name TEXT,
    posterior REAL NOT NULL,
    label TEXT,
    FOREIGN KEY (incident_id) REFERENCES incidents(incident_id)
);
CREATE INDEX IF NOT EXISTS sightings_mmsi_idx ON sightings(mmsi);
"""


def _connect(db_path: str) -> sqlite3.Connection:
    connection = sqlite3.connect(db_path)
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(_SCHEMA)
    return connection


def ingest(db_path: str, attribution_json_path: str) -> None:
    with open(attribution_json_path) as file:
        attribution = json.load(file)
    incident_id = attribution.get("incident_id")
    if not incident_id:
        raise ValueError("attribution.json must contain a non-empty incident_id")

    with _connect(db_path) as connection:
        connection.execute("DELETE FROM sightings WHERE incident_id = ?", (incident_id,))
        connection.execute(
            """INSERT OR REPLACE INTO incidents
               (incident_id, detection_time, source, ingested_at)
               VALUES (?, ?, ?, ?)""",
            (
                incident_id,
                attribution["detection_time"],
                attribution.get("source"),
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        connection.executemany(
            """INSERT INTO sightings (incident_id, mmsi, name, posterior, label)
               VALUES (?, ?, ?, ?, ?)""",
            [
                (
                    incident_id,
                    int(item["mmsi"]),
                    item.get("name"),
                    float(item["posterior"]),
                    item.get("label"),
                )
                for item in attribution.get("ranking", [])
            ],
        )


def history(db_path: str, mmsi: int) -> list[dict]:
    with _connect(db_path) as connection:
        rows = connection.execute(
            """SELECT s.incident_id, s.mmsi, s.name, s.posterior, s.label,
                      i.detection_time
               FROM sightings AS s
               JOIN incidents AS i ON s.incident_id = i.incident_id
               WHERE s.mmsi = ?
               ORDER BY datetime(i.detection_time) DESC""",
            (int(mmsi),),
        ).fetchall()
    columns = ("incident_id", "mmsi", "name", "posterior", "label", "detection_time")
    return [dict(zip(columns, row)) for row in rows]


def repeat_offenders(
    db_path: str,
    min_incidents: int = 2,
    min_posterior: float = 0.3,
) -> list[dict]:
    if min_incidents < 1:
        raise ValueError("min_incidents must be positive")
    if not 0.0 <= min_posterior <= 1.0:
        raise ValueError("min_posterior must be between 0 and 1")

    with _connect(db_path) as connection:
        rows = connection.execute(
            """SELECT mmsi, MAX(name), COUNT(DISTINCT incident_id), SUM(posterior)
               FROM sightings
               WHERE posterior >= ?
               GROUP BY mmsi
               HAVING COUNT(DISTINCT incident_id) >= ?
               ORDER BY SUM(posterior) DESC""",
            (min_posterior, min_incidents),
        ).fetchall()
    return [
        {
            "mmsi": int(mmsi),
            "name": name,
            "n_incidents": int(n_incidents),
            "cumulative_posterior": float(cumulative),
        }
        for mmsi, name, n_incidents, cumulative in rows
    ]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("attribution_json_path")
    parser.add_argument("db_path")
    args = parser.parse_args()
    ingest(args.db_path, args.attribution_json_path)
    print(f"ingested -> {args.db_path}")
