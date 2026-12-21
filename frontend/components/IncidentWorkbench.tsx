"use client";

import Image from "next/image";
import { useEffect, useState, type ChangeEvent } from "react";

import { IncidentMap } from "@/components/IncidentMap";
import { useNavigationLoader } from "@/components/NavigationLoader";
import { DEFAULT_DEMO_SCENE_ID, fetchDemoScenes } from "@/utils/demoSceneApi";
import type { IncidentScene } from "@/utils/incidentTypes";
import {
  TRACE_END_HOURS,
  TRACE_START_HOURS,
  TRACE_STEP_HOURS,
  TRACE_TICK_MS,
} from "@/utils/replayTimeline";

type LayerKey = "slick" | "forecast" | "vessels";

const layerOptions: Array<{ id: LayerKey; label: string; color: string }> = [
  { id: "slick", label: "Documented slick", color: "lime" },
  { id: "forecast", label: "SAR extent (context)", color: "amber" },
  { id: "vessels", label: "AIS vessels / context", color: "cyan" },
];

function formatReplayTime(hours: number) {
  if (hours < 0) return `${Math.abs(hours)}H BEFORE`;
  if (hours > 0) return `${hours}H AFTER`;
  return "SPILL ANCHOR";
}

function displayHours(hours: number) {
  return Math.max(1, Math.round(Math.abs(hours)));
}

function replayStory(scene: IncidentScene, hours: number) {
  if (scene.finding) return scene.finding.story;
  if (hours < scene.sourceArrivalHour) {
    return `Trace backward from the spill: ${scene.selectedVessel} approaches the predicted release zone; the source event is ${displayHours(scene.sourceArrivalHour - hours)}H away.`;
  }
  if (scene.sourceArrivalHour < TRACE_START_HOURS) {
    return `${scene.selectedVessel} reached the release fix ${displayHours(scene.sourceArrivalHour)}H before SAR, outside this 48H lookback. The black spill is already established at the start of the replay.`;
  }
  if (hours < 0) {
    return `${scene.selectedVessel} reached the release fix ${displayHours(scene.sourceArrivalHour - hours)}H ago; the oil footprint is already drifting toward the SAR anchor.`;
  }
  if (hours > 0) return "Trace forward from the fixed source: the vessel remains at the release fix while the oil footprint moves through the forecast window.";
  return `${scene.selectedVessel} reached the release fix ${displayHours(scene.sourceArrivalHour)}H ago. The SAR scene is the evidence anchor.`;
}

export function IncidentWorkbench() {
  const [sceneId, setSceneId] = useState("");
  const [scenes, setScenes] = useState<IncidentScene[]>([]);
  const [backendState, setBackendState] = useState<"loading" | "ready" | "error">("loading");
  const [backendError, setBackendError] = useState("");
  const [hours, setHours] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [showLayers, setShowLayers] = useState(false);
  const [layers, setLayers] = useState<Record<LayerKey, boolean>>({
    slick: true,
    // Stage 3 probability cells duplicate the moving particles; opt-in via Layers
    forecast: false,
    vessels: true,
  });
  const scene = scenes.find((candidate) => candidate.id === sceneId) ?? scenes[0];
  const { start, finish } = useNavigationLoader();

  useEffect(() => {
    start();
    const controller = new AbortController();
    fetchDemoScenes(controller.signal)
      .then((loadedScenes) => {
        setScenes(loadedScenes);
        setSceneId((current) => current || loadedScenes.find((scene) => scene.id === DEFAULT_DEMO_SCENE_ID)?.id || loadedScenes[0].id);
        setBackendState("ready");
        finish();
      })
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        setBackendError(error instanceof Error ? error.message : "Unable to reach the backend scene catalog.");
        setBackendState("error");
        finish();
      });
    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!isPlaying) return;

    const timer = window.setInterval(() => {
      setHours((current) => {
        if (current >= TRACE_END_HOURS) {
          setIsPlaying(false);
          return TRACE_END_HOURS;
        }
        return Math.min(current + TRACE_STEP_HOURS, TRACE_END_HOURS);
      });
    }, TRACE_TICK_MS);

    return () => window.clearInterval(timer);
  }, [isPlaying]);

  const toggleLayer = (layer: LayerKey) => {
    setLayers((current) => ({ ...current, [layer]: !current[layer] }));
  };

  const handleReplayChange = (event: ChangeEvent<HTMLInputElement>) => {
    setHours(Number(event.target.value));
    setIsPlaying(false);
  };

  const handleReplayPlay = () => {
    if (isPlaying) {
      setIsPlaying(false);
      return;
    }
    if (hours >= TRACE_END_HOURS) setHours(TRACE_START_HOURS);
    setIsPlaying(true);
  };

  if (backendState === "loading" || !scene) {
    // The global route spinner (NavigationLoader) covers this; no need for
    // a second "waiting for backend" state to flash underneath it.
    return null;
  }

  if (backendState !== "ready") {
    return (
      <main className="workbench-page workbench-page--backend-gate">
        <div className="workbench-topbar">
          <div className="workbench-breadcrumb"><span className="workbench-signal-dot" aria-hidden="true" /><span>Incident workspace</span></div>
          <span className="workbench-live-pill"><span /> BACKEND REQUIRED</span>
        </div>
        <section className="backend-gate-card">
          <p className="workbench-kicker">INCIDENT API / UNAVAILABLE</p>
          <h1>Connect the backend to continue.</h1>
          <p>The frontend does not carry a fallback scene. Start the FastAPI service, then reload this page.</p>
          <code>cd backend &amp;&amp; uvicorn main:app --reload</code>
          <small>{backendError}</small>
        </section>
      </main>
    );
  }

  const traceMode = scene.aisRecords > 0 ? "AIS" : "VALIDATION";
  const analyst = scene.pipeline?.detector === "analyst";
  const extentLabel =
    analyst ? "digitised extent / analyst"
    : scene.pipeline ? "detected extent / Stage 1"
    : "documented extent";
  const layerLabel = (id: LayerKey, fallback: string) =>
    id === "vessels" && traceMode !== "AIS" ? "Vessel identity / route"
    : scene.pipeline && id === "slick" ? (analyst ? "Digitised slick (analyst)" : "Detected slick (Stage 1)")
    : scene.pipeline && id === "forecast" ? "Forecast footprint (Stage 3)"
    : fallback;

  return (
    <main className="workbench-page">
      <div className="workbench-topbar">
        <div className="workbench-breadcrumb">
          <span className="workbench-signal-dot" aria-hidden="true" />
          <span>Incident workspace</span>
          <span className="workbench-slash">/</span>
          <span className="workbench-muted">{scene.region}</span>
        </div>
        <div className="workbench-topbar-meta">
          <span className="workbench-live-pill"><span /> API / {scene.backend.mode.toUpperCase()}</span>
          <span className="workbench-live-pill"><span /> EVIDENCE REPLAY</span>
          <span>{scene.displayTime}</span>
        </div>
      </div>

      <div className="workbench-intro">
        <div>
          <p className="workbench-kicker">INCIDENT / {scene.id}</p>
          <h1>Follow the signal<br /><em>through the evidence.</em></h1>
        </div>
        <div className="workbench-intro-copy">
          <p>Start at the documented spill, then trace the source vessel backward into the incident and forward through the response window.</p>
        </div>
      </div>

      <section className="workbench-output-band" aria-label="Case finding">
        <div className="workbench-output-copy">
          <p className="workbench-kicker">CASE FINDING</p>
          <h2>{scene.finding?.headline ?? `${scene.selectedVessel} is the documented source vessel.`}</h2>
          <p>{scene.context}</p>
          <div className="finding-statuses" aria-label="Evidence status">
            <span><i aria-hidden="true" /> SAR scene loaded</span>
            <span><i aria-hidden="true" /> Vessel context matched</span>
            <span><i aria-hidden="true" /> Attribution boundary visible</span>
          </div>
        </div>
        <div className="workbench-output-metric"><strong>{scene.extentMetric}</strong><span>{extentLabel}</span></div>
        <div className="analysis-timeline analysis-timeline--compact">
          <div className="analysis-timeline-line" aria-hidden="true"><span /></div>
          <div className="timeline-row timeline-row--complete"><span className="timeline-dot" /><div><strong>SAR scene loaded</strong><small>{scene.displayTime}</small></div></div>
          <div className="timeline-row timeline-row--complete"><span className="timeline-dot" /><div><strong>Vessel context retained</strong><small>{scene.aisEvidenceLabel}</small></div></div>
          <div className="timeline-row timeline-row--active"><span className="timeline-dot" /><div><strong>Attribution boundary visible</strong><small>{scene.limitation}</small></div></div>
        </div>
        <div className="candidate-card candidate-card--output">
          <div className="candidate-card-top"><span>{scene.finding?.cardLabel ?? "DOCUMENTED SOURCE VESSEL"}</span><span>SAR + CONTEXT</span></div>
          <div className="candidate-name">{scene.finding?.cardName ?? scene.selectedVessel}</div>
          <div className="candidate-meta">{scene.finding?.cardMeta ?? <>MMSI {scene.mmsi}&nbsp;&nbsp;·&nbsp;&nbsp;{scene.vesselType}</>}</div>
          <div className="candidate-bar"><span style={{ width: scene.finding && scene.pipeline?.nullPosterior != null ? `${Math.round(scene.pipeline.nullPosterior * 100)}%` : "100%" }} /></div>
          {scene.finding && scene.pipeline && (
            <ul className="candidate-ranking" aria-label="Top ranked vessels">
              {scene.pipeline.topCandidates.slice(0, 3).map((candidate) => (
                <li key={candidate.mmsi}><span>{candidate.name ?? candidate.mmsi}</span><strong>{(candidate.posterior * 100).toFixed(1)}%</strong></li>
              ))}
            </ul>
          )}
          <div className="candidate-foot"><span>{scene.finding ? "Context" : "Evidence window"}</span><strong>{scene.finding?.cardFoot ?? scene.lastPing}</strong></div>
          <div className="scene-selector-wrap scene-selector-wrap--card">
            <label htmlFor="incident-scene">CHOOSE A DOCUMENTED SCENE</label>
            <select id="incident-scene" className="scene-selector" value={scene.id} onChange={(event) => { setSceneId(event.target.value); setHours(0); setIsPlaying(false); }}>
              {scenes.map((candidate, index) => <option key={candidate.id} value={candidate.id}>{String(index + 1).padStart(2, "0")} / {candidate.name}{candidate.realAis ? " · REAL CASE, real AIS" : ""}</option>)}
            </select>
            {scene.pipeline && <a className="candidate-case-link" href={`/case-files?case=${scene.id}`}>OPEN FULL CASE FILE →</a>}
            <small>BACKEND / {scene.backend.mode.toUpperCase()} · {scene.aisEvidenceLabel}</small>
          </div>
        </div>
      </section>

      <div className="workbench-grid workbench-grid--map-first">
        <aside className="workbench-sidebar workbench-sidebar--evidence">
          <div className="sidebar-case-context" aria-label="Active evidence">
            <div className="sidebar-case-context-heading"><span className="workbench-kicker">ACTIVE CASE</span><span className="context-status"><i /> {scene.sourceStatus}</span></div>
            <div className="sidebar-incident-context">
              <p className="workbench-kicker">DOCUMENTED INCIDENT</p>
              <h2>{scene.name}</h2>
              <p>{scene.context}</p>
            </div>
          </div>

          <div className="panel-heading"><div><p className="workbench-kicker">01 / SOURCE SIGNAL</p><h2>What the scene shows.</h2></div><span className="panel-status">{scene.sourceStatus}</span></div>

          <div className="sar-frame">
            <Image unoptimized src={scene.image} alt={scene.imageAlt} fill sizes="(max-width: 960px) 100vw, 320px" className="sar-image sar-image--real" />
            <div className="sar-overlay sar-overlay--top"><span>SAR / SCENE</span><span>PUBLIC CASE</span></div>
            <div className="sar-overlay sar-overlay--bottom"><span>{scene.latitude}</span><span>{scene.longitude}</span></div>
            <div className="sar-target" aria-hidden="true"><span /></div>
          </div>
          <p className="sar-caption">{scene.sourceLabel} / {scene.displayTime}</p>

          <dl className="evidence-facts">
            <div><dt>SAR capture</dt><dd>{scene.displayTime}</dd></div>
            <div><dt>{analyst ? "Digitised extent" : scene.pipeline ? "Detected extent" : "Documented extent"}</dt><dd>{scene.extentMetric}</dd></div>
          </dl>

          <div className="uncertainty-note uncertainty-note--real"><span className="note-mark">i</span><p>{scene.limitation}</p></div>
        </aside>

        <section className="globe-panel" aria-label={`${scene.name} evidence replay`}>
          <div className="globe-panel-header"><div><p className="workbench-kicker">02 / {scene.finding ? "SLICK DRIFT FROM THE SAR PASS" : `${traceMode} TRACE FROM THE SPILL`}</p><h2 className="globe-question">{scene.finding ? "Where the oil goes next." : "Trace backward. Trace forward."}</h2><p className="globe-story">{replayStory(scene, hours)}</p>{!scene.finding && <div className="globe-trace-logic" aria-label="Trace direction"><span className="globe-trace-logic-item globe-trace-logic-item--back"><i /> BACKWARD / APPROACH</span><span className="globe-trace-logic-anchor"><i /> SPILL ANCHOR</span><span className="globe-trace-logic-item globe-trace-logic-item--forward"><i /> FORWARD / AFTER</span></div>}<p className="globe-coordinates">{scene.eventTime} &nbsp; / &nbsp; {scene.latitude} &nbsp; {scene.longitude}</p></div><div className="globe-panel-actions"><button className="workbench-run-button" type="button" onClick={() => { setHours(TRACE_START_HOURS); setIsPlaying(true); }}><span className="workbench-run-icon" aria-hidden="true">↻</span>Trace both ways</button><button className={`layer-toggle ${showLayers ? "is-active" : ""}`} type="button" onClick={() => setShowLayers((current) => !current)} aria-expanded={showLayers}><span className="layer-toggle-icon" aria-hidden="true">◌</span>Layers</button></div></div>

          {showLayers && <div className="layer-popover"><p className="layer-popover-title">VISIBLE ON MAP</p>{layerOptions.map((layer) => <button className="layer-option" type="button" key={layer.id} onClick={() => toggleLayer(layer.id)} aria-pressed={layers[layer.id]}><span className={`layer-swatch layer-swatch--${layer.color}`} /><span>{layerLabel(layer.id, layer.label)}</span><span className={`layer-check ${layers[layer.id] ? "is-on" : ""}`}>{layers[layer.id] ? "✓" : ""}</span></button>)}</div>}

          <div className="globe-stage"><IncidentMap hours={hours} layers={layers} scene={scene} /></div>

          <div className="globe-footer"><div className="simulation-readout simulation-readout--moment"><div className="readout-value">{formatReplayTime(hours)}</div><div className="readout-label">{traceMode} trace moment</div></div><div className="simulation-controls"><button className="play-button" type="button" onClick={handleReplayPlay} aria-label={isPlaying ? `Pause ${traceMode} trace` : `Play ${traceMode} trace`}>{isPlaying ? "Ⅱ" : "▶"}</button><div className="replay-slider-shell"><div className="replay-slider-meta"><span>TRACE {traceMode} POSITION / 2H STEPS</span><strong>{hours > 0 ? `+${hours}H` : `${hours}H`}</strong></div><input className="replay-slider" type="range" min={TRACE_START_HOURS} max={TRACE_END_HOURS} step={TRACE_STEP_HOURS} value={hours} onChange={handleReplayChange} aria-label={`Trace ${traceMode} position from 48 hours before to 48 hours after the spill in 2 hour steps`} /><div className="range-labels"><span>48H BEFORE</span><span>SPILL ANCHOR</span><span>48H AFTER</span></div></div></div><div className="simulation-readout simulation-readout--right"><div className="readout-value">{scene.extentMetric}</div><div className="readout-label">{extentLabel}</div></div></div>
        </section>
      </div>

      <div className="workbench-bottomline"><div className="bottomline-source"><span className="bottomline-icon">↗</span><span>{scene.sourceStatus} evidence loaded</span></div><div className="bottomline-status"><span /> Evidence replay</div><div className="bottomline-source">Source&nbsp; {scene.source}</div></div>
    </main>
  );
}
