"use client";

import { useEffect, useState } from "react";

import {
  DEFAULT_DEMO_SCENE_ID,
  fetchDemoScenes,
  fetchIncidentPdf,
  fetchIncidentJson,
} from "@/utils/demoSceneApi";
import { useNavigationLoader } from "@/components/NavigationLoader";
import { PriorityOverlay } from "@/components/PriorityOverlay";
import type { FishingHotspot, IncidentScene, PriorityArea, Tactics } from "@/utils/incidentTypes";

type Candidate = { mmsi: number; name: string | null; posterior: number; label: string };
type Evidence = {
  incident_id: string;
  scope_disclaimer: string;
  detection: { detection_time: string; n_blobs: number; total_area_km2: number };
  optical_confirmation: {
    status: "confirmed" | "inconclusive" | "unavailable" | "not_applicable";
    reason?: string;
    scene_id?: string;
  } | null;
  attribution: { ranking: Candidate[]; null_hypothesis: { posterior: number } | null };
  uncertainty: { calibration_note: string };
};
type Priority = {
  priority: string;
  drivers: string[];
  overlapping_protected_areas: string[];
  nearest_protected_area?: { name: string; distance_km: number } | null;
  protected_areas: PriorityArea[];
  species: { species_recorded: number; threatened_count: number; threatened: Array<{ name: string; category: string }> } | null;
  fishing: { fishing_hours: number; vessels: number; hotspots?: FishingHotspot[] } | null;
  sources?: Record<string, string>;
};
type CaseData = { scene: IncidentScene; evidence: Evidence; priority: Priority; tactics: Tactics };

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

  const { start, finish } = useNavigationLoader();

  useEffect(() => {
    start();
    const controller = new AbortController();
    fetchDemoScenes(controller.signal)
      .then((scenes) => {
        const withRuns = scenes.filter((candidate) => candidate.pipeline);
        setCases(withRuns);
        if (withRuns.length === 0) {
          setState("empty");
          finish();
        } else {
          const requested = new URLSearchParams(window.location.search).get("case");
          setSelectedId(
            withRuns.find((candidate) => candidate.id === requested)?.id ??
              withRuns.find((candidate) => candidate.id === DEFAULT_DEMO_SCENE_ID)?.id ??
              withRuns[0].id,
          );
        }
      })
      .catch((reason: unknown) => {
        if (reason instanceof DOMException && reason.name === "AbortError") return;
        setError(reason instanceof Error ? reason.message : "Unable to reach the backend.");
        setState("error");
        finish();
      });
    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const scene = cases.find((candidate) => candidate.id === selectedId);
    if (!scene?.pipeline) return;
    const controller = new AbortController();
    (async () => {
      const id = scene.pipeline!.incidentId;
      const [evidence, priority, tactics] = await Promise.all([
        fetchIncidentJson<Evidence>(id, "evidence", controller.signal),
        fetchIncidentJson<Priority>(id, "priority", controller.signal),
        fetchIncidentJson<Tactics>(id, "tactics", controller.signal),
      ]);
      setData({ scene, evidence, priority, tactics });
      setState("ready");
      finish();
    })().catch((reason: unknown) => {
      if (reason instanceof DOMException && reason.name === "AbortError") return;
      setError(reason instanceof Error ? reason.message : "Unable to reach the backend.");
      setState("error");
      finish();
    });
    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cases, selectedId]);

  if (state === "loading") {
    // The global route spinner (NavigationLoader) covers this; no need for
    // a second "waiting for backend" state to flash underneath it.
    return null;
  }

  if (state !== "ready" || !data) {
    return (
      <main className="workbench-page workbench-page--backend-gate">
        <section className="backend-gate-card">
          <p className="workbench-kicker">CASE FILES / {state === "empty" ? "NO RUN" : "UNAVAILABLE"}</p>
          <h1>{state === "empty" ? "No pipeline run is registered yet." : "Connect the backend to continue."}</h1>
          {state === "error" && <><code>venv/bin/uvicorn backend.main:app --reload</code><small>{error}</small></>}
        </section>
      </main>
    );
  }

  const { scene, evidence, priority, tactics } = data;
  const download = async () => {
    setDownloadState("downloading");
    setDownloadError("");
    try {
      // Fetch by the store's incident id; evidence.incident_id is the packet's own
      // timestamp/coordinate label and 404s against the API. It still names the file.
      const pdf = await fetchIncidentPdf(scene.pipeline!.incidentId);
      const url = URL.createObjectURL(pdf);
      const link = document.createElement("a");
      link.href = url;
      link.download = `evidence-${evidence.incident_id}.pdf`;
      link.click();
      // Revoking synchronously can cancel the download in Safari/Firefox.
      setTimeout(() => URL.revokeObjectURL(url), 10_000);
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
                    <option key={candidate.id} value={candidate.id}>{String(index + 1).padStart(2, "0")} / {candidate.name}{candidate.realAis ? " · REAL CASE, real AIS" : ""}</option>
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

      <section className="case-row">
        <div className="case-col">
          <p className="workbench-kicker">01 / EVIDENCE PACKET</p>
          <h2>What was detected, and who could have done it.</h2>
          <dl className="evidence-facts">
            <div><dt>Slick detected</dt><dd>{evidence.detection.total_area_km2} km² · {evidence.detection.n_blobs} {evidence.detection.n_blobs === 1 ? "piece" : "pieces"}</dd></div>
            <div><dt>SAR pass</dt><dd>{new Date(evidence.detection.detection_time).toUTCString()}</dd></div>
            <div><dt>None of these vessels</dt><dd>{pct(evidence.attribution.null_hypothesis?.posterior ?? 0)}</dd></div>
            {evidence.optical_confirmation && evidence.optical_confirmation.status !== "not_applicable" && (
              <div>
                <dt>Optical corroboration (S2)</dt>
                <dd data-status={evidence.optical_confirmation.status}>
                  {words(evidence.optical_confirmation.status)}
                  {evidence.optical_confirmation.reason && ` — ${evidence.optical_confirmation.reason}`}
                </dd>
              </div>
            )}
          </dl>
          <table className="case-table">
            <thead><tr><th>Vessel</th><th>MMSI</th><th>Weight</th><th>Label</th></tr></thead>
            <tbody>{evidence.attribution.ranking.slice(0, 5).map((c) => <tr key={c.mmsi}><td>{c.name ?? "unknown"}</td><td>{c.mmsi}</td><td>{pct(c.posterior)}</td><td>{c.label}</td></tr>)}</tbody>
          </table>
          <p className="case-note">{evidence.uncertainty.calibration_note}. {evidence.scope_disclaimer}</p>
        </div>

        <div className="case-col">
          <p className="workbench-kicker">02 / RESPONSE</p>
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
          {tactics.cross_border && (
            <p className="case-note case-note--alert">
              Drift reaches {tactics.cross_border.country}&apos;s waters: SACEP regional notification triggered
              ({tactics.cross_border.authority}).
            </p>
          )}
        </div>
      </section>

      <section className="case-section case-section--priority">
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
            fishingHotspots={priority.fishing?.hotspots ?? []}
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
            {priority.sources && <p className="case-note">Sources: {Object.values(priority.sources).join(" · ")}</p>}
          </div>
        </div>
      </section>
    </main>
  );
}
