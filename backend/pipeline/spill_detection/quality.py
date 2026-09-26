"""Safety checks for Stage 1 model output.

The checkpoint is trained on cropped benchmark tiles and is not calibrated as a
probability model for arbitrary full Sentinel-1 scenes. A high per-pixel score
therefore is not enough to justify handing a broad, fragmented mask to vessel
attribution. This module keeps the raw candidate metrics in the GeoJSON while
withholding suspect geometry from Stage 2 when the scene-level output is not
credible enough to act on.
"""

from typing import Any, Sequence

import numpy as np


# Conservative defaults for an uncalibrated full-scene checkpoint. These are
# deliberately explicit and easy to replace after a real-scene validation set is
# available; they are a safety gate, not a claim about oil-spill physics.
MAX_FEATURES = 10
MAX_DETECTION_FRACTION = 0.005
MAX_VH_FLOOR_FRACTION = 0.5


def assess_detection_quality(
    features: Sequence[dict[str, Any]],
    mask: np.ndarray,
    valid: np.ndarray,
    image: np.ndarray,
    *,
    db_min: float = -35.0,
    max_features: int = MAX_FEATURES,
    max_detection_fraction: float = MAX_DETECTION_FRACTION,
    max_vh_floor_fraction: float = MAX_VH_FLOOR_FRACTION,
) -> dict[str, Any]:
    """Assess whether model candidates are safe to pass to Stage 2."""
    valid = np.asarray(valid, dtype=bool)
    mask = np.asarray(mask, dtype=bool)
    if valid.shape != mask.shape:
        raise ValueError("valid and mask must have the same shape")
    if image.ndim != 3 or image.shape[:2] != valid.shape or image.shape[2] < 2:
        raise ValueError("image must have shape (height, width, at least 2)")

    observed_pixels = int(valid.sum())
    detected_pixels = int((mask & valid).sum())
    detection_fraction = detected_pixels / observed_pixels if observed_pixels else 0.0
    vh = image[..., 1]
    vh_floor_fraction = float(np.mean(vh[valid] <= db_min)) if observed_pixels else 0.0
    candidate_area_m2 = float(sum(float(feature.get("area_m2", 0.0)) for feature in features))

    reasons: list[str] = []
    if features and not observed_pixels:
        reasons.append("no_valid_pixels")
    if features and len(features) > max_features:
        reasons.append("fragmented_output")
    if detection_fraction > max_detection_fraction:
        reasons.append("broad_output")
    if vh_floor_fraction > max_vh_floor_fraction:
        reasons.append("vh_floor_saturation")

    status = "no_detection" if not features else ("low_confidence" if reasons else "ok")
    return {
        "status": status,
        "candidate_count": len(features),
        "candidate_area_m2": candidate_area_m2,
        "observed_pixels": observed_pixels,
        "detected_pixels": detected_pixels,
        "detection_fraction": detection_fraction,
        "vh_floor_fraction": vh_floor_fraction,
        "reasons": reasons,
        "stage2_action": "withhold_geometry" if status == "low_confidence" else "pass_geometry",
    }


def accepted_features(features: Sequence[dict[str, Any]], quality: dict[str, Any]) -> list[dict[str, Any]]:
    """Return only geometry that passed the scene-level quality gate."""
    if quality.get("status") == "low_confidence":
        return []
    return list(features)
