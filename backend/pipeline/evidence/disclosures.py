"""USP 3: classify Stage 2/3 free-text disclosures.

The upstream pipelines keep their original messages. This module adds a stable
severity/category layer for reports and a future UI without changing those
upstream output schemas.
"""

from dataclasses import dataclass


_PATTERNS: tuple[tuple[str, str, str], ...] = (
    ("reported no slick", "no_detection", "blocker"),
    ("withheld low-confidence geometry", "stage1_low_confidence", "blocker"),
    ("No AIS vessel could have reached", "no_ais_coverage", "caveat"),
    ("particles per candidate cut", "dense_traffic", "info"),
    ("Metocean download failed", "metocean_fallback", "caveat"),
    ("AIS silent", "ais_gap", "info"),
    ("scene footprint from Stage 1", "no_scene_footprint", "info"),
    ("detections grouped into", "dense_traffic", "info"),
    ("Response data unavailable", "response_data_gap", "caveat"),
    ("Optical confirmation unavailable", "optical_confirmation_unavailable", "caveat"),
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


def detector_method(detector: str | None) -> Disclosure | None:
    """State how slick outlines were produced and what that method cannot see."""

    if detector == "analyst":
        return Disclosure(
            severity="caveat",
            category="detector_method",
            message=(
                "The slick outline was digitised by an analyst from the Sentinel-1 image, not "
                "detected automatically: the dark-spot detector did not accept this faint sheen. "
                "Its extent follows the visible trail and carries digitising uncertainty."
            ),
        )
    if detector != "darkspot":
        return None
    return Disclosure(
        severity="caveat",
        category="detector_method",
        message=(
            "Slick outlines come from rule-based SAR dark-spot detection (at least 4 dB of "
            "backscatter damping with a sharp boundary, not touching land or swath edges), "
            "not from a trained classifier. Natural films and sharp low-wind areas can still "
            "pass; faint sheens damping less than ~3 dB are not detected."
        ),
    )


UNSEEN_RELEASE_MIN_H = 6.0  # below this the observed oil spans essentially the whole release


def replay_disclosures(hindcast: dict) -> list[Disclosure]:
    """What the source -> SAR replay imposes, and which release period SAR cannot confirm."""

    if "source" in hindcast and hindcast["source"] is None:  # forward-only replay: explicit null, not just absent
        return [
            Disclosure(
                severity="caveat",
                category="unbridged_replay",
                message=(
                    "The release point is not published, so the oil is not traced to a source. Particles seeded in the "
                    "detected slick are backtracked (advection only) before the SAR pass and drifted forward after it, "
                    "under CMEMS/ERA5; the backtrack shows where this oil came from, not who released it."
                ),
            )
        ]
    reconnection = hindcast.get("reconnection") or {}
    items = [
        Disclosure(
            severity="caveat",
            category="replay_bridge",
            message=(
                "The source-to-SAR replay backtracks the observed slick with CMEMS/ERA5 drift and bridges "
                f"each particle to the documented source; median correction {reconnection.get('median_gap_km', 0):g} km "
                f"({reconnection.get('within_5km', 0):.0%} of particles reconnect within 5 km on drift alone)."
            ),
        )
    ]
    lead = float(hindcast.get("leadHours") or 0.0)
    observed_from = hindcast.get("observedFromHours")
    if observed_from is not None and lead + float(observed_from) >= UNSEEN_RELEASE_MIN_H:
        items.append(
            Disclosure(
                severity="caveat",
                category="observed_release_window",
                message=(
                    f"The oil visible on SAR dates to the last ~{-float(observed_from):.0f} h before the pass; oil "
                    f"released in the first ~{lead + float(observed_from):.0f} h after the source event is not visible "
                    "on the image (possibly delayed surfacing from the wreck, or too thin to detect)."
                ),
            )
        )
    return items


def synthetic_fixture() -> Disclosure:
    """Flag reports whose vessels/AIS are simulated so attribution is never read as real."""

    return Disclosure(
        severity="caveat",
        category="synthetic_fixture",
        message=(
            "Vessels and AIS tracks in this report are simulated (twin experiment or synthetic "
            "AIS harness), not historical AIS; the attribution section demonstrates the method "
            "and is not evidence against any real vessel."
        ),
    )
