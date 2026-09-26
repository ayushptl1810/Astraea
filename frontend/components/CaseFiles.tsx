"use client";

import { useEffect, useState } from "react";

import {
  DEFAULT_DEMO_SCENE_ID,
  fetchDemoScenes,
  fetchIncidentPdf,
  fetchIncidentJson,
  fetchRepeatOffenders,
} from "@/utils/demoSceneApi";
import { PriorityOverlay } from "@/components/PriorityOverlay";
import type { IncidentScene, PriorityArea } from "@/utils/incidentTypes";

type Disclosure = { severity: string; category: string; message: string };
type Candidate = { mmsi: number; name: string | null; posterior: number; label: string };
type Evidence = {
  incident_id: string;
  scope_disclaimer: string;
  detection: { detection_time: string; n_blobs: number; total_area_km2: number };
  attribution: { ranking: Candidate[]; null_hypothesis: { posterior: number } | null };
  uncertainty: { calibration_note: string; disclosures: Disclosure[] };
};
type Priority = {
  priority: string;
  drivers: string[];
  overlapping_protected_areas: string[];
  nearest_protected_area?: { name: string; distance_km: number } | null;
  protected_areas: PriorityArea[];
  species: { species_recorded: number; threatened_count: number; threatened: Array<{ name: string; category: string }> } | null;
  fishing: { fishing_hours: number; vessels: number } | null;
  gaps?: string[];
  sources?: Record<string, string>;
};
type Tactics = {
  conditions: { wind_speed_ms: number; wave_height_m: number; current_speed_ms: number } | null;
  tactics: Array<{ tactic: string; confidence: string; source: string }> | null;
  coordinating_authority: { region: string; headquarters: string } | null;
};
type RepeatOffender = { mmsi: number; name: string | null; n_incidents: number; cumulative_posterior: number };

type CaseData = { scene: IncidentScene; evidence: Evidence; priority: Priority; tactics: Tactics; repeat: RepeatOffender[] };

const pct = (value: number) => `${(value * 100).toFixed(1)}%`;
const words = (value: string) => value.replaceAll("_", " ");

export function CaseFiles() {
  const [state, setState] = useState<"loading" | "ready" | "empty" | "error">("loading");
  const [error, setError] = useState("");
  const [data, setData] = useState<CaseData | null>(null);
  const [cases, setCases] = useState<IncidentScene[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [downloadState, setDownloadState] = useState<"idle" | "downloading" | "error">("idle");
  const [downloadError, setDownloadError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    fetchDemoScenes(controller.signal)
      .then((scenes) => {
        const withRuns = scenes.filter((candidate) => candidate.pipeline);
        setCases(withRuns);
        if (withRuns.length === 0) setState("empty");
        else setSelectedId(withRuns.find((candidate) => candidate.id === DEFAULT_DEMO_SCENE_ID)?.id ?? withRuns[0].id);
      })
      .catch((reason: unknown) => {
        if (reason instanceof DOMException && reason.name === "AbortError") return;
        setError(reason instanceof Error ? reason.message : "Unable to reach the backend.");
        setState("error");
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const scene = cases.find((candidate) => candidate.id === selectedId);
    if (!scene?.pipeline) return;
    const controller = new AbortController();
    (async () => {
      const id = scene.pipeline!.incidentId;
      const [evidence, priority, tactics, repeat] = await Promise.all([
        fetchIncidentJson<Evidence>(id, "evidence", controller.signal),
        fetchIncidentJson<Priority>(id, "priority", controller.signal),
        fetchIncidentJson<Tactics>(id, "tactics", controller.signal),
        fetchRepeatOffenders<RepeatOffender>(controller.signal),
      ]);
      setData({ scene, evidence, priority, tactics, repeat });
      setState("ready");
    })().catch((reason: unknown) => {
      if (reason instanceof DOMException && reason.name === "AbortError") return;
      setError(reason instanceof Error ? reason.message : "Unable to reach the backend.");
      setState("error");
    });
    return () => controller.abort();
  }, [cases, selectedId]);

  if (state !== "ready" || !data) {
    return (
      <main className="workbench-page workbench-page--backend-gate">
        <section className="backend-gate-card">
          <p className="workbench-kicker">CASE FILES / {state === "loading" ? "CONNECTING" : state === "empty" ? "NO RUN" : "UNAVAILABLE"}</p>
          <h1>{state === "loading" ? "Loading the case file." : state === "empty" ? "No pipeline run is registered yet." : "Connect the backend to continue."}</h1>
          {state === "error" && <><code>venv/bin/uvicorn backend.main:app --reload</code><small>{error}</small></>}
        </section>
      </main>
    );
  }

  const { scene, evidence, priority, tactics, repeat } = data;
  const download = async () => {
    setDownloadState("downloading");
    setDownloadError("");
    try {
      const pdf = await fetchIncidentPdf(evidence.incident_id);
      const url = URL.createObjectURL(pdf);
      const link = document.createElement("a");
      link.href = url;
      link.download = `evidence-${evidence.incident_id}.pdf`;
      link.click();
      URL.revokeObjectURL(url);
      setDownloadState("idle");
    } catch (reason: unknown) {
      setDownloadError(reason instanceof Error ? reason.message : "Unable to create the PDF.");
      setDownloadState("error");
    }
  };

  return (
    <main className="workbench-page case-files">
      <div className="workbench-intro">
        <div>
          <p className="workbench-kicker">CASE FILE / {scene.id}</p>
          <h1>Maritime incident<br /><em>from detection to response.</em></h1>
        </div>
        <div className="workbench-intro-copy">
          <p>Every number below is a pipeline output on the real Sentinel-1 scene ({scene.displayTime}), served by the backend. What the system could not see is stated, not hidden.</p>
          <div className="case-file-actions">
            {cases.length > 1 && (
              <div className="scene-selector-wrap">
                <label htmlFor="case-file-scene">CHOOSE A CASE</label>
                <select id="case-file-scene" className="scene-selector" value={selectedId} onChange={(event) => setSelectedId(event.target.value)}>
                  {cases.map((candidate, index) => (
                    <option key={candidate.id} value={candidate.id}>{String(index + 1).padStart(2, "0")} / {candidate.name}</option>
                  ))}
                </select>
              </div>
            )}
            <button className="workbench-run-button" type="button" onClick={download} disabled={downloadState === "downloading"}>
              {downloadState === "downloading" ? "Preparing PDF..." : "Download evidence packet (.pdf)"}
            </button>
            {downloadError && <small className="case-file-download-error">{downloadError}</small>}
          </div>
        </div>
      </div>

      <section className="case-grid">
        <article className="case-card">
          <p className="workbench-kicker">01 / EVIDENCE PACKET</p>
          <h2>What was detected, and who could have done it.</h2>
          <dl className="evidence-facts">
            <div><dt>Slick detected</dt><dd>{evidence.detection.total_area_km2} km² · {evidence.detection.n_blobs} {evidence.detection.n_blobs === 1 ? "piece" : "pieces"}</dd></div>
            <div><dt>SAR pass</dt><dd>{new Date(evidence.detection.detection_time).toUTCString()}</dd></div>
            <div><dt>None of these vessels</dt><dd>{pct(evidence.attribution.null_hypothesis?.posterior ?? 0)}</dd></div>
          </dl>
          <table className="case-table">
            <thead><tr><th>Vessel</th><th>MMSI</th><th>Weight</th><th>Label</th></tr></thead>
            <tbody>{evidence.attribution.ranking.slice(0, 5).map((c) => <tr key={c.mmsi}><td>{c.name ?? "unknown"}</td><td>{c.mmsi}</td><td>{pct(c.posterior)}</td><td>{c.label}</td></tr>)}</tbody>
          </table>
          <p className="case-note">{evidence.uncertainty.calibration_note}. {evidence.scope_disclaimer}</p>
        </article>

        <article className="case-card">
          <p className="workbench-kicker">02 / WHAT WE COULD NOT SEE</p>
          <h2>Gaps, disclosed up front.</h2>
          <ul className="case-disclosures">
            {evidence.uncertainty.disclosures.map((d) => (
              <li key={d.message} data-severity={d.severity}><span>{d.severity} / {words(d.category)}</span>{d.message}</li>
            ))}
          </ul>
        </article>

        <article className="case-card case-card--priority">
          <p className="workbench-kicker">03 / ECOLOGICAL PRIORITY</p>
          <div className="priority-heading">
            <div>
              <h2>Priority: <em data-priority={priority.priority}>{priority.priority.toUpperCase()}</em></h2>
              <p className="case-note">Protected boundaries, biodiversity records, and fishing pressure are shown together so the score has a visible reason.</p>
            </div>
            <span className="priority-score" data-priority={priority.priority}>{priority.priority.toUpperCase()} RESPONSE</span>
          </div>
          <div className="priority-layout">
            <PriorityOverlay
              areas={priority.protected_areas ?? []}
              focus={scene.focus}
              slickPolygons={scene.pipeline?.detection.polygons ?? []}
            />
            <div className="priority-details">
              <ul className="case-list">{priority.drivers.map((d) => <li key={d}>{d}</li>)}</ul>
              <div className="priority-metrics" aria-label="Priority indicators">
                <div><strong>{priority.protected_areas?.length ?? 0}</strong><span>protected areas in view</span></div>
                <div><strong>{priority.species?.threatened_count ?? 0}</strong><span>IUCN-threatened species</span></div>
                <div><strong>{priority.fishing ? `${Math.round(priority.fishing.fishing_hours)} h` : "—"}</strong><span>fishing effort / last year</span></div>
              </div>
              <div className="priority-area-list">
                <p className="priority-subhead">PROTECTED AREAS IN OVERLAY</p>
                {priority.protected_areas?.length ? (
                  <ul>
                    {priority.protected_areas.slice(0, 6).map((area) => (
                      <li key={area.osm_id ?? area.name}><span className={area.overlaps ? "is-overlap" : ""} />{area.name}<small>{area.overlaps ? "SLICK OVERLAP" : "IN SEARCH AREA"}</small></li>
                    ))}
                  </ul>
                ) : (
                  <p className="case-note">No protected-area boundary was returned for this scene. The priority score is carried by the other disclosed indicators.</p>
                )}
              </div>
              {priority.species && priority.species.threatened.length > 0 && (
                <p className="case-note">Threatened: {priority.species.threatened.slice(0, 6).map((s) => `${s.name} (${s.category})`).join(", ")}</p>
              )}
              {priority.gaps && priority.gaps.length > 0 && <p className="case-note priority-gap">Data gap: {priority.gaps.join(" · ")}</p>}
              {priority.sources && <p className="case-note">Sources: {Object.values(priority.sources).join(" · ")}</p>}
            </div>
          </div>
        </article>

        <article className="case-card">
          <p className="workbench-kicker">04 / RESPONSE</p>
          <h2>What the sea state allows.</h2>
          {tactics.conditions && (
            <dl className="evidence-facts">
              <div><dt>Wind</dt><dd>{tactics.conditions.wind_speed_ms} m/s</dd></div>
              <div><dt>Waves</dt><dd>{tactics.conditions.wave_height_m} m</dd></div>
              <div><dt>Current</dt><dd>{tactics.conditions.current_speed_ms} m/s</dd></div>
            </dl>
          )}
          <ul className="case-list">
            {(tactics.tactics ?? []).map((t) => <li key={t.tactic}><strong>{words(t.tactic)}</strong> — {t.confidence}<small>{t.source}</small></li>)}
          </ul>
          <p className="case-note">
            {tactics.coordinating_authority
              ? `Coordinating authority: Indian Coast Guard ${tactics.coordinating_authority.region} (${tactics.coordinating_authority.headquarters}).`
              : "No Indian Coast Guard region applies: this incident is outside Indian waters."}
          </p>
        </article>

        <article className="case-card">
          <p className="workbench-kicker">05 / REPEAT OFFENDERS</p>
          <h2>Vessels that keep turning up.</h2>
          {repeat.length === 0
            ? <p className="case-note">No vessel appears as a candidate in two or more recorded incidents yet. The register fills as more incidents are processed.</p>
            : <table className="case-table"><thead><tr><th>Vessel</th><th>MMSI</th><th>Incidents</th><th>Cumulative</th></tr></thead><tbody>{repeat.map((r) => <tr key={r.mmsi}><td>{r.name ?? "unknown"}</td><td>{r.mmsi}</td><td>{r.n_incidents}</td><td>{r.cumulative_posterior.toFixed(2)}</td></tr>)}</tbody></table>}
        </article>
      </section>
    </main>
  );
}
