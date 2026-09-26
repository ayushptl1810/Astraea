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

    priority = (model.get("response") or {}).get("priority")
    if priority is not None:
        lines.extend(["", "## Response priority", f"- Priority: {priority['priority']}"])
        lines.extend(f"- {driver}" for driver in priority.get("drivers", []))
        nearest = priority.get("nearest_protected_area")
        if nearest:
            lines.append(f"- Nearest protected area: {nearest['name']} ({nearest['distance_km']} km)")
        species = priority.get("species")
        if species:
            names = ", ".join(f"{item['name']} ({item['category']})" for item in species["threatened"][:5])
            lines.append(
                f"- Species recorded: {species['species_recorded']}, "
                f"IUCN-threatened: {species['threatened_count']}" + (f" — {names}" if names else "")
            )
        fishing = priority.get("fishing")
        if fishing:
            lines.append(
                f"- Fishing effort ({fishing['window']}): {fishing['fishing_hours']} h, "
                f"{fishing['vessels']} vessels"
            )

    tactics = (model.get("response") or {}).get("tactics")
    if tactics is not None:
        lines.extend(["", "## Response tactics"])
        authority = tactics.get("coordinating_authority")
        if authority:
            lines.append(
                f"- Coordinating authority: Indian Coast Guard {authority['region']} "
                f"({authority['headquarters']})"
            )
        conditions = tactics.get("conditions")
        if conditions:
            lines.append(
                f"- Sea state at detection: wind {conditions['wind_speed_ms']} m/s, "
                f"waves {conditions['wave_height_m']} m, current {conditions['current_speed_ms']} m/s"
            )
        for item in tactics.get("tactics") or []:
            lines.append(f"- {item['tactic']}: {item['confidence']} ({item['source']})")

    replay = model.get("replay")
    if replay is not None:
        lines.extend([
            "",
            "## Source-to-SAR replay",
            f"- Method: {replay['method']}",
            f"- Source event {replay['lead_hours']} h before the SAR pass; oil visible on SAR from "
            f"{replay['observed_from_hours']} h",
            f"- Reconnection to the source: median correction {replay['median_gap_km']} km, "
            f"{(replay['within_5km'] or 0):.0%} of particles within 5 km on drift alone",
        ])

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
