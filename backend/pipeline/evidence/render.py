"""Canonical, diffable Markdown rendering for an evidence model."""


REGULATORY_FRAMING = (
    "This packet is formatted as a causation-evidence exhibit for a claim under India's "
    "National Oil Spill Disaster Contingency Plan (NOS-DCP), the Merchant Shipping Act 1958 "
    "(implementing the Civil Liability Convention 1969/1992 and the 1992 Fund Convention), "
    "and MARPOL Annex I. It packages the detection, attribution, timeline, and uncertainty "
    "evidence a real claim requires to show a spill occurred and who caused it. It is not a "
    "legal filing, a liability determination, or an economic-loss valuation. Per port-level "
    "Oil Spill Contingency Plans issued under NOS-DCP, claims for compensation are prepared "
    "per the IOPC Funds Claims Manual and forwarded to the Director General of Shipping, "
    "Mumbai, with a copy to the local Coast Guard."
)


def to_markdown(model: dict) -> str:
    disclosures = model.get("uncertainty", {}).get("disclosures", [])
    is_synthetic = any(item.get("category") == "synthetic_fixture" for item in disclosures)
    lines = [
        f"# Evidence Packet — {model['incident_id']}",
        f"*Generated {model['generated_at']}*",
    ]
    if is_synthetic:
        lines.extend([
            "",
            "> SIMULATED DATA NOTICE: vessel AIS tracks in this packet are a synthetic harness, "
            "not observed traffic. Do not present as evidence of vessel identity or position.",
        ])
    lines.extend([
        "",
        f"> {model['scope_disclaimer']}",
        "",
        "## Regulatory framing",
        f"- {REGULATORY_FRAMING}",
        "",
        "## Detection",
        f"- Detection time: {model['detection']['detection_time']}",
        f"- Blobs detected: {model['detection']['n_blobs']} (total {model['detection']['total_area_km2']} km²)",
        f"- Source scene: {model['detection']['source_scene']}",
        f"- Satellite pass ID: {model['detection'].get('satellite_pass_id') or 'not on file'}",
        f"- Confidence range: {model['detection']['confidence_range']}",
        "",
    ])
    optical = model.get("optical_confirmation")
    if optical is not None:
        lines.append("## Optical confirmation (Sentinel-2)")
        if optical["status"] in ("unavailable", "not_applicable"):
            lines.append(f"- {optical['status']}: {optical.get('reason')}")
        else:
            lines.append(
                f"- {optical['status']} — scene {optical['scene_id']} ({optical['scene_time']}), "
                f"cloud cover {optical.get('scene_cloud_cover_pct')}%, "
                f"relative NIR/RED dip {optical.get('relative_nir_red_dip')}"
            )
        lines.append("")
    lines.append("## Attribution")
    null_hypothesis = model["attribution"].get("null_hypothesis") or {}
    lines.append(
        f"- Null hypothesis (none of these vessels): posterior {null_hypothesis.get('posterior')}"
    )
    for item in model["attribution"].get("ranking", []):
        lines.append(
            f"- MMSI {item['mmsi']} / IMO {item.get('imo') or 'unknown'} ({item.get('name')}): "
            f"posterior {item['posterior']} — {item.get('label')}"
        )
        evidence = item.get("evidence") or {}
        priors = evidence.get("prior_terms") or {}
        if evidence or priors:
            lines.append(
                f"  - fit {evidence.get('fit')} (precision {evidence.get('precision')}, "
                f"recall {evidence.get('recall')}); priors: proximity/trajectory fit above, "
                f"AIS gap {priors.get('ais_gap')}, speed drop {priors.get('speed_drop')}, "
                f"course deviation {priors.get('course_dev')}, vessel type {priors.get('type')}"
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
        cross_border = tactics.get("cross_border")
        if cross_border:
            lines.append(
                f"- Transboundary: drift forecast reaches {cross_border['country']} waters — "
                f"SACEP regional notification triggered ({cross_border['authority']})"
            )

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

    provenance = model.get("provenance") or []
    if provenance:
        lines.extend(["", "## Chain of custody"])
        for item in provenance:
            lines.append(f"- {item['file']} ({item['bytes']} bytes): sha256 {item['sha256']}")

    lines.extend(
        [
            "",
            "## Certification",
            f"- Document ID: {model['incident_id']}-{model['generated_at']}",
            "- This packet was compiled automatically from the pipeline artifacts listed under "
            "Chain of custody. It is an investigative aid, not a certified survey or a legal "
            "determination of liability.",
        ]
    )
    return "\n".join(lines) + "\n"
