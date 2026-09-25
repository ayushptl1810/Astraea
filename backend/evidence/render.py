"""Canonical, diffable Markdown rendering for an evidence model."""


def to_markdown(model: dict) -> str:
    lines = [
        f"# Evidence Packet — {model['incident_id']}",
        f"*Generated {model['generated_at']}*",
        "",
        f"> {model['scope_disclaimer']}",
        "",
        "## Detection",
        f"- Detection time: {model['detection']['detection_time']}",
        f"- Blobs detected: {model['detection']['n_blobs']} (total {model['detection']['total_area_km2']} km²)",
        f"- Source scene: {model['detection']['source_scene']}",
        f"- Confidence range: {model['detection']['confidence_range']}",
        "",
        "## Attribution",
    ]
    null_hypothesis = model["attribution"].get("null_hypothesis") or {}
    lines.append(
        f"- Null hypothesis (none of these vessels): posterior {null_hypothesis.get('posterior')}"
    )
    for item in model["attribution"].get("ranking", []):
        lines.append(
            f"- MMSI {item['mmsi']} ({item.get('name')}): "
            f"posterior {item['posterior']} — {item.get('label')}"
        )

    lines.extend(["", "## Timeline"])
    for window in model["timeline"].get("candidate_windows", []):
        gaps = f", AIS gaps: {window['ais_gaps']}" if window["ais_gaps"] else ""
        lines.append(
            f"- MMSI {window['mmsi']}: candidate release window {window['window']}{gaps}"
        )

    if model.get("repeat_offender") is not None:
        lines.extend(["", "## Repeat-offender history"])
        for mmsi, sightings in model["repeat_offender"].items():
            lines.append(f"- MMSI {mmsi}: {len(sightings)} recorded sighting(s)")

    if model.get("forecast") is not None:
        forecast = model["forecast"]
        lines.extend(["", "## Forecast (Stage 3)", f"- Mode: {forecast.get('mode')}"])
        for horizon in forecast.get("horizons", []):
            lines.append(
                f"- +{horizon['hours']}h: spread {horizon['spread_km2']} km², "
                f"beached {horizon['beached_fraction']}"
            )

    lines.extend(
        [
            "",
            "## Uncertainty",
            f"- {model['uncertainty']['calibration_note']}",
        ]
    )
    for disclosure in model["uncertainty"].get("disclosures", []):
        lines.append(
            f"- [{disclosure['severity']}/{disclosure['category']}] {disclosure['message']}"
        )

    lines.extend(["", "## Scope", f"- {model['scope_disclaimer']}"])
    return "\n".join(lines) + "\n"
