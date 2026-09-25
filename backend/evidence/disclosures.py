"""USP 3: classify Stage 2/3 free-text disclosures.

The upstream pipelines keep their original messages. This module adds a stable
severity/category layer for reports and a future UI without changing those
upstream output schemas.
"""

from dataclasses import dataclass


_PATTERNS: tuple[tuple[str, str, str], ...] = (
    ("reported no slick", "no_detection", "blocker"),
    ("No AIS vessel could have reached", "no_ais_coverage", "caveat"),
    ("particles per candidate cut", "dense_traffic", "info"),
    ("Metocean download failed", "metocean_fallback", "caveat"),
    ("AIS silent", "ais_gap", "info"),
    ("scene footprint from Stage 1", "no_detection", "info"),
    ("detections grouped into", "dense_traffic", "info"),
)


@dataclass(frozen=True)
class Disclosure:
    severity: str
    category: str
    message: str


def classify(raw: list[str]) -> list[Disclosure]:
    """Classify messages in input order, preserving each message verbatim."""

    result = []
    for message in raw:
        category, severity = "other", "info"
        for substring, matched_category, matched_severity in _PATTERNS:
            if substring in message:
                category, severity = matched_category, matched_severity
                break
        result.append(Disclosure(severity=severity, category=category, message=message))
    return result


def stage1_known_issue() -> Disclosure:
    """Return the current real-scene Stage 1 blocker until ``issue.md`` closes."""

    return Disclosure(
        severity="blocker",
        category="stage1_known_issue",
        message=(
            "Stage 1 detections on real Sentinel-1 scenes are currently known to be displaced "
            "40-100km from documented incident locations (see issue.md). Attribution and "
            "forecast results below inherit that error unless this report was generated from "
            "a synthetic or twin-experiment fixture."
        ),
    )
