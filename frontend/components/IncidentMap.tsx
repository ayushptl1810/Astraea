"use client";

import { useEffect, useRef, useState } from "react";

import * as maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";

import type { GeoPoint, IncidentScene, RealVessel } from "@/utils/incidentTypes";
import {
  TRACE_END_HOURS,
  TRACE_START_HOURS,
} from "@/utils/replayTimeline";

type LayerKey = "slick" | "forecast" | "vessels";

type IncidentMapProps = {
  hours: number;
  layers: Record<LayerKey, boolean>;
  scene: IncidentScene;
};

function clamp(value: number, minimum: number, maximum: number) {
  return Math.min(maximum, Math.max(minimum, value));
}

function interpolatePath(path: GeoPoint[], progress: number): GeoPoint {
  if (path.length === 1) return path[0];
  const scaled = clamp(progress, 0, 1) * (path.length - 1);
  const startIndex = Math.min(path.length - 2, Math.floor(scaled));
  const segmentProgress = scaled - startIndex;
  const [startLongitude, startLatitude] = path[startIndex];
  const [endLongitude, endLatitude] = path[startIndex + 1];

  return [
    startLongitude + (endLongitude - startLongitude) * segmentProgress,
    startLatitude + (endLatitude - startLatitude) * segmentProgress,
  ];
}

function headingForPath(path: GeoPoint[], progress: number) {
  const current = interpolatePath(path, progress);
  const next = interpolatePath(path, Math.min(1, progress + 0.02));
  return (Math.atan2(next[0] - current[0], next[1] - current[1]) * 180) / Math.PI;
}

function replayMoment(hours: number) {
  if (hours < 0) return `${Math.abs(hours)}H BEFORE`;
  if (hours > 0) return `${hours}H AFTER`;
  return "EVIDENCE TIME";
}

function replayDirection(hours: number) {
  if (hours < 0) return "BACKWARD / APPROACH";
  if (hours > 0) return "FORWARD / AFTER FIX";
  return "SPILL ANCHOR / INCIDENT FIX";
}

function slickState(scene: IncidentScene, hours: number) {
  if (scene.finding) {
    if (hours < 0) return "PIPELINE LEAK / BEFORE THE SAR PASS";
    if (hours === 0) return "OIL FOOTPRINT / SAR ANCHOR";
    return `OIL DRIFTING / ${displayHours(hours)}H AFTER SAR`;
  }
  if (hours < scene.sourceArrivalHour) {
    return `PREDICTED SPILL ZONE / EVENT IN ${displayHours(scene.sourceArrivalHour - hours)}H`;
  }
  if (hours === scene.sourceArrivalHour) return "SPILL RELEASE / SOURCE AT FIX";
  if (scene.sourceArrivalHour < TRACE_START_HOURS) {
    return `BLACK SPILL / RELEASED ${displayHours(scene.sourceArrivalHour)}H AGO`;
  }
  if (hours < 0) return `OIL FOOTPRINT / PRE-SAR DRIFT · ${Math.abs(hours)}H BEFORE SAR`;
  if (hours === 0) {
    return "OIL FOOTPRINT / SAR ANCHOR";
  }
  if (scene.slickPath.length <= 1) return "DOCUMENTED SLICK / NO DRIFT TRACE";
  if (hours < TRACE_END_HOURS) return "SLICK EXPANDING FROM FIX";
  return "DOCUMENTED EXTENT REACHED";
}

function formatCoordinate(value: number, positive: string, negative: string) {
  return `${Math.abs(value).toFixed(4)}° ${value >= 0 ? positive : negative}`;
}

function displayHours(hours: number) {
  return Math.max(1, Math.round(Math.abs(hours)));
}

function nearestPathIndex(path: GeoPoint[], target: GeoPoint) {
  return path.reduce((closestIndex, point, index) => {
    const closest = path[closestIndex];
    const closestDistance = Math.hypot(
      closest[0] - target[0],
      closest[1] - target[1],
    );
    const distance = Math.hypot(point[0] - target[0], point[1] - target[1]);
    return distance < closestDistance ? index : closestIndex;
  }, 0);
}

function incidentPathParts(vessel: RealVessel, focus: GeoPoint) {
  const incidentIndex = nearestPathIndex(vessel.path, focus);
  return {
    approach: vessel.path.slice(0, incidentIndex + 1),
    forward: vessel.path.slice(incidentIndex),
  };
}

function vesselPositionAtTime(
  vessel: RealVessel,
  focus: GeoPoint,
  hours: number,
  sourceArrivalHour: number,
  holdAtFix = false,
) {
  const { approach, forward } = incidentPathParts(vessel, focus);
  if (hours < sourceArrivalHour) {
    return interpolatePath(
      approach,
      clamp(
        (hours - TRACE_START_HOURS) /
          (sourceArrivalHour - TRACE_START_HOURS),
        0,
        1,
      ),
    );
  }
  if (holdAtFix) return focus;
  if (hours <= 0) {
    return interpolatePath(
      approach,
      clamp((hours - TRACE_START_HOURS) / Math.abs(TRACE_START_HOURS), 0, 1),
    );
  }
  return interpolatePath(forward, clamp(hours / TRACE_END_HOURS, 0, 1));
}

function vesselHeadingAtTime(
  vessel: RealVessel,
  focus: GeoPoint,
  hours: number,
  sourceArrivalHour: number,
  holdAtFix = false,
) {
  const { approach, forward } = incidentPathParts(vessel, focus);
  if (holdAtFix && hours >= sourceArrivalHour) {
    return headingForPath(approach, 1);
  }
  const path = hours <= 0 ? approach : forward;
  const progress =
    hours < sourceArrivalHour ?
      clamp(
        (hours - TRACE_START_HOURS) /
          (sourceArrivalHour - TRACE_START_HOURS),
        0,
        1,
      )
    : hours <= 0 ?
      clamp((hours - TRACE_START_HOURS) / Math.abs(TRACE_START_HOURS), 0, 1)
    : clamp(hours / TRACE_END_HOURS, 0, 1);
  return headingForPath(path, progress);
}

function slickPosition(scene: IncidentScene, hours: number) {
  if (hours <= scene.sourceArrivalHour) return scene.focus;

  const elapsedSinceRelease = hours - scene.sourceArrivalHour;
  const totalTraceHours = TRACE_END_HOURS - scene.sourceArrivalHour;
  return interpolatePath(
    scene.slickPath,
    clamp(elapsedSinceRelease / totalTraceHours, 0, 1),
  );
}

function slickProgress(scene: IncidentScene, hours: number) {
  if (hours <= scene.sourceArrivalHour) return 0;
  return clamp(
    (hours - scene.sourceArrivalHour) /
      (TRACE_END_HOURS - scene.sourceArrivalHour),
    0,
    1,
  );
}

/** Forecast horizon shown at this replay moment: the first one at or beyond it. */
function activeForecastHours(scene: IncidentScene, hours: number) {
  if (!scene.pipeline || hours <= 0) return undefined;
  return scene.pipeline.forecast.find((h) => h.hours >= hours)?.hours;
}

/** Particle frame shown at this replay moment (source -> SAR -> forecast): latest 2 h frame at or before it. */
function activeHindcastFrame(scene: IncidentScene, hours: number) {
  const hindcast = scene.pipeline?.hindcast;
  if (!hindcast || hours < scene.sourceArrivalHour) return undefined;
  return hindcast.frames.filter((frame) => frame.hours <= hours).at(-1);
}

function centroid(points: GeoPoint[]): GeoPoint | undefined {
  if (points.length === 0) return undefined;
  const sum = points.reduce(([x, y], [px, py]) => [x + px, y + py], [0, 0]);
  return [sum[0] / points.length, sum[1] / points.length];
}

function oilAxesForArea(areaKm2: number) {
  const aspectRatio = 1.8;
  const semiMinor = Math.sqrt((areaKm2 * 1_000_000) / (Math.PI * aspectRatio));
  return {
    semiMajor: semiMinor * aspectRatio,
    semiMinor,
  };
}

function spreadForEvidence(scene: IncidentScene) {
  return scene.slickAreaKm2;
}

function shipIcon(selected: boolean) {
  const fill = selected ? "#c7f36b" : "#8be6d3";
  const stroke = selected ? "#f5ffd8" : "#d4fff5";
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="28" height="28" viewBox="0 0 28 28"><path d="M14 2.5 18.2 12H22l-2.5 4.1c-.8 1.3-2 2.2-3.5 2.7l-2 .6-2-.6c-1.5-.5-2.7-1.4-3.5-2.7L6 12h3.8L14 2.5Z" fill="${fill}" stroke="${stroke}" stroke-width="1.2"/><path d="M5 19.7c2.7 1.7 5.7 2.4 9 2.4s6.3-.7 9-2.4M7.5 23.3c2 1.1 4.2 1.6 6.5 1.6s4.5-.5 6.5-1.6" fill="none" stroke="${fill}" stroke-width="1.4" stroke-linecap="round"/></svg>`;
  return `data:image/svg+xml;charset=UTF-8,${encodeURIComponent(svg)}`;
}

/** Geographic ellipse ring (equirectangular approximation — fine at spill scale). */
function ellipseRing(
  center: GeoPoint,
  semiMajorMeters: number,
  semiMinorMeters: number,
  rotationDeg: number,
  steps = 64,
): GeoPoint[] {
  const [longitude, latitude] = center;
  const latitudeRadians = (latitude * Math.PI) / 180;
  const metersPerDegreeLat = 111_320;
  const metersPerDegreeLon = 111_320 * Math.cos(latitudeRadians) || 1;
  const rotationRadians = (rotationDeg * Math.PI) / 180;
  const ring: GeoPoint[] = [];
  for (let i = 0; i <= steps; i += 1) {
    const theta = (i / steps) * 2 * Math.PI;
    const x = semiMajorMeters * Math.cos(theta);
    const y = semiMinorMeters * Math.sin(theta);
    const rx = x * Math.cos(rotationRadians) - y * Math.sin(rotationRadians);
    const ry = x * Math.sin(rotationRadians) + y * Math.cos(rotationRadians);
    ring.push([longitude + rx / metersPerDegreeLon, latitude + ry / metersPerDegreeLat]);
  }
  return ring;
}

function closedRing(ring: GeoPoint[]): GeoPoint[] {
  if (ring.length === 0) return ring;
  const [firstLongitude, firstLatitude] = ring[0];
  const [lastLongitude, lastLatitude] = ring[ring.length - 1];
  if (firstLongitude === lastLongitude && firstLatitude === lastLatitude) return ring;
  return [...ring, ring[0]];
}

function polygonFeature(ring: GeoPoint[], properties: Record<string, unknown>): GeoJSON.Feature {
  return {
    type: "Feature",
    properties,
    geometry: { type: "Polygon", coordinates: [closedRing(ring)] },
  };
}

function emptyCollection(): GeoJSON.FeatureCollection {
  return { type: "FeatureCollection", features: [] };
}

function storyPoints(scene: IncidentScene, hours: number): GeoPoint[] {
  const horizon = activeForecastHours(scene, hours);
  const plume = activeHindcastFrame(scene, hours);
  if (scene.pipeline?.hindcast && hours < 0) {
    return [scene.focus, ...(plume?.points ?? [])];
  }
  if (scene.pipeline?.hindcast) {
    return [...scene.pipeline.detection.polygons.flat(), ...(plume?.points ?? [])];
  }
  if (scene.pipeline) {
    return [
      scene.focus,
      ...scene.pipeline.detection.polygons.flat(),
      ...(scene.pipeline.forecast.find((h) => h.hours === horizon)?.contour50.flat() ?? []),
    ];
  }
  return [scene.focus, slickPosition(scene, hours), ...(hours >= 0 ? scene.slickPath : [])];
}

function fitStory(map: maplibregl.Map, scene: IncidentScene, hours: number, immediate = false) {
  const shipPoint = vesselPositionAtTime(
    scene.selectedVesselData,
    scene.focus,
    hours,
    scene.sourceArrivalHour,
    true,
  );
  const points = [...storyPoints(scene, hours), shipPoint];
  const bounds = points.reduce(
    (acc, point) => acc.extend(point),
    new maplibregl.LngLatBounds(points[0], points[0]),
  );
  map.fitBounds(bounds, {
    padding: 96,
    maxZoom: 15,
    duration: immediate ? 1800 : 240,
    easing: (t: number) => 1 - (1 - t) ** 3,
  });
}

function makeLabelMarker(text: string, variant: "amber" | "cyan" | "accent" = "accent") {
  const element = document.createElement("div");
  element.className = `im-label im-label--${variant}`;
  element.textContent = text;
  return { element, marker: new maplibregl.Marker({ element, anchor: "bottom" }) };
}

function makeShipMarker(selected: boolean, labelText: string) {
  const element = document.createElement("div");
  element.className = "im-ship";
  element.innerHTML = `<img class="im-ship-icon" src="${shipIcon(selected)}" alt="" /><span class="im-ship-label"></span>`;
  const icon = element.querySelector<HTMLImageElement>(".im-ship-icon")!;
  const label = element.querySelector<HTMLSpanElement>(".im-ship-label")!;
  label.textContent = labelText;
  label.style.display = selected ? "" : "none";
  icon.style.width = selected ? "26px" : "18px";
  icon.style.height = selected ? "26px" : "18px";
  const marker = new maplibregl.Marker({ element, anchor: "center" });
  return { element, icon, label, marker };
}

export function IncidentMap({ hours, layers, scene }: IncidentMapProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const [status, setStatus] = useState<"loading" | "ready" | "error">("loading");

  const layerGroupsRef = useRef<Record<LayerKey, string[]>>({
    slick: [],
    forecast: [],
    vessels: [],
  });
  const markerGroupsRef = useRef<Record<LayerKey, HTMLElement[]>>({
    slick: [],
    forecast: [],
    vessels: [],
  });
  const markersRef = useRef<maplibregl.Marker[]>([]);

  const illustrativeRef = useRef(false);
  const slickLabelRef = useRef<{ element: HTMLElement; marker: maplibregl.Marker } | null>(null);
  const sourceFixRef = useRef<{ element: HTMLElement; marker: maplibregl.Marker } | null>(null);
  const approachLabelRef = useRef<HTMLElement | null>(null);
  const forwardLabelRef = useRef<HTMLElement | null>(null);
  const vesselMarkersRef = useRef<Array<{ vessel: RealVessel; icon: HTMLImageElement; label: HTMLSpanElement; marker: maplibregl.Marker }>>([]);
  const hindcastFramesRef = useRef<Array<{ hours: number; points: GeoPoint[] }>>([]);
  const initialHoursRef = useRef(0);

  const selectedPosition = vesselPositionAtTime(
    scene.selectedVesselData,
    scene.focus,
    hours,
    scene.sourceArrivalHour,
    true,
  );
  const traceMode = scene.aisRecords > 0 ? "AIS" : "VALIDATION";
  const selectedMarkerLabel = scene.finding ? "BACKTRACKED OIL" : scene.aisRecords > 0 ? "AIS TRACK" : "SOURCE ID";

  useEffect(() => {
    initialHoursRef.current = hours;
  }, [hours]);

  useEffect(() => {
    let cancelled = false;
    if (!containerRef.current) return;

    // Next's webpack build can't resolve the module worker maplibre-gl
    // creates via import.meta.url, so it's served as a static file instead
    // (copied by the predev/prebuild npm scripts) and pointed to directly.
    maplibregl.setWorkerUrl("/maplibre/maplibre-gl-worker.mjs");

    const map = new maplibregl.Map({
      container: containerRef.current,
      style: {
        version: 8,
        sources: {
          esri: {
            type: "raster",
            tiles: [
              "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
            ],
            tileSize: 256,
            attribution: "© Esri World Imagery",
          },
        },
        layers: [
          { id: "background", type: "background", paint: { "background-color": "#050809" } },
          { id: "esri", type: "raster", source: "esri" },
        ],
      },
      center: scene.focus,
      zoom: 11,
      attributionControl: false,
      dragRotate: false,
      pitchWithRotate: false,
      touchPitch: false,
    });
    mapRef.current = map;

    map.on("error", (event: maplibregl.ErrorEvent) => {
      console.error("MapLibre error", event.error);
    });

    map.once("load", () => {
      if (cancelled) return;

      const groups: Record<LayerKey, string[]> = { slick: [], forecast: [], vessels: [] };
      const markerGroups: Record<LayerKey, HTMLElement[]> = { slick: [], forecast: [], vessels: [] };
      const isPipeline = Boolean(scene.pipeline);
      illustrativeRef.current = !isPipeline;

      // --- Stage 1 detection polygons (pipeline scenes only) ---
      map.addSource("detection", {
        type: "geojson",
        data: isPipeline ?
          {
            type: "FeatureCollection",
            features: scene.pipeline!.detection.polygons.map((ring) => polygonFeature(ring, {})),
          }
        : emptyCollection(),
      });
      map.addLayer({
        id: "detection-fill",
        type: "fill",
        source: "detection",
        paint: { "fill-color": "#080909", "fill-opacity": 0.88 },
      });
      map.addLayer({
        id: "detection-outline",
        type: "line",
        source: "detection",
        paint: { "line-color": "#f08d88", "line-opacity": 0.95, "line-width": 1.5 },
      });
      groups.slick.push("detection-fill", "detection-outline");

      // --- illustrative ellipses (non-pipeline scenes) ---
      map.addSource("illustrative", { type: "geojson", data: emptyCollection() });
      map.addLayer({
        id: "illustrative-fill",
        type: "fill",
        source: "illustrative",
        paint: { "fill-color": ["get", "fillColor"], "fill-opacity": ["get", "fillOpacity"] },
      });
      map.addLayer({
        id: "illustrative-outline",
        type: "line",
        source: "illustrative",
        paint: { "line-color": ["get", "outlineColor"], "line-opacity": ["get", "outlineOpacity"], "line-width": 1.5 },
      });
      groups.slick.push("illustrative-fill", "illustrative-outline");
      groups.forecast.push("illustrative-fill", "illustrative-outline");

      // --- forecast contours (pipeline scenes only) ---
      map.addSource("forecast", {
        type: "geojson",
        // a drifting particle cloud replaces the 500 m cells where the scene has one and no source is traced
        data: isPipeline && !(scene.finding && scene.pipeline?.hindcast) ?
          {
            type: "FeatureCollection",
            features: scene.pipeline!.forecast.flatMap((horizon) => [
              ...horizon.contour90.map((ring) => polygonFeature(ring, { hours: horizon.hours, opacity: 0.14 })),
              ...horizon.contour50.map((ring) => polygonFeature(ring, { hours: horizon.hours, opacity: 0.55 })),
            ]),
          }
        : emptyCollection(),
      });
      map.addLayer({
        id: "forecast-fill",
        type: "fill",
        source: "forecast",
        filter: ["==", ["get", "hours"], -999],
        paint: { "fill-color": "#f0a18c", "fill-opacity": ["get", "opacity"] },
      });
      groups.forecast.push("forecast-fill");

      // --- oil particle clouds (hindcast) ---
      hindcastFramesRef.current = scene.pipeline?.hindcast?.frames ?? [];
      map.addSource("hindcast", {
        type: "geojson",
        data: {
          type: "FeatureCollection",
          features: hindcastFramesRef.current.flatMap((frame) =>
            frame.points.map((point) => ({
              type: "Feature" as const,
              properties: { frameHours: frame.hours },
              geometry: { type: "Point" as const, coordinates: point },
            })),
          ),
        },
      });
      map.addLayer({
        id: "hindcast-points",
        type: "circle",
        source: "hindcast",
        filter: ["==", ["get", "frameHours"], -999],
        paint: {
          "circle-radius": 3,
          "circle-color": "#141414",
          "circle-opacity": 0.95,
          "circle-stroke-color": "#f08d88",
          "circle-stroke-width": 1,
          "circle-stroke-opacity": 0.85,
        },
      });
      groups.slick.push("hindcast-points");

      // --- vessel tracks ---
      const trackFeatures: GeoJSON.Feature[] = [];
      scene.vessels.forEach((vessel) => {
        if (scene.finding) return; // no vessel is attributed, so no vessel track is drawn
        if (vessel.selected) {
          const { approach, forward } = incidentPathParts(vessel, scene.focus);
          trackFeatures.push({
            type: "Feature",
            properties: { color: "#c7f36b", opacity: 0.95, width: 3 },
            geometry: { type: "LineString", coordinates: approach },
          });
          trackFeatures.push({
            type: "Feature",
            properties: { color: "#8be6d3", opacity: 0.9, width: 2.4 },
            geometry: { type: "LineString", coordinates: forward },
          });
        } else {
          trackFeatures.push({
            type: "Feature",
            properties: { color: "#8be6d3", opacity: 0.18, width: 1 },
            geometry: { type: "LineString", coordinates: vessel.path },
          });
        }
      });
      map.addSource("tracks", { type: "geojson", data: { type: "FeatureCollection", features: trackFeatures } });
      map.addLayer({
        id: "tracks-line",
        type: "line",
        source: "tracks",
        layout: { "line-cap": "round", "line-join": "round" },
        paint: {
          "line-color": ["get", "color"],
          "line-opacity": ["get", "opacity"],
          "line-width": ["get", "width"],
        },
      });
      groups.vessels.push("tracks-line");

      layerGroupsRef.current = groups;

      // --- DOM markers: labels + ship icons ---
      const slickLabel = makeLabelMarker("OIL SPILL", "accent");
      slickLabel.marker.setLngLat(scene.focus).addTo(map);
      slickLabelRef.current = slickLabel;
      markerGroups.slick.push(slickLabel.element);

      const sourceFixLabel = makeLabelMarker(scene.finding?.releaseLabel ?? `${scene.selectedVessel} / INCIDENT FIX`, "accent");
      sourceFixLabel.marker.setLngLat(scene.focus).addTo(map);
      sourceFixRef.current = sourceFixLabel;
      markerGroups.vessels.push(sourceFixLabel.element);

      scene.vessels.forEach((vessel) => {
        if (scene.finding) return;
        if (vessel.selected) {
          const { approach, forward } = incidentPathParts(vessel, scene.focus);
          const approach0 = makeLabelMarker(`BACKWARD / ${approach.length} ${traceMode} FIXES`, "accent");
          approach0.marker.setLngLat(approach[0]).addTo(map);
          approach0.element.style.display = "none";
          approachLabelRef.current = approach0.element;
          markerGroups.vessels.push(approach0.element);

          const forward0 = makeLabelMarker(`FORWARD / ${forward.length} ${traceMode} FIXES`, "cyan");
          forward0.marker.setLngLat(forward[forward.length - 1]).addTo(map);
          forward0.element.style.display = "none";
          forwardLabelRef.current = forward0.element;
          markerGroups.vessels.push(forward0.element);
        }

        const initialPosition = vesselPositionAtTime(
          vessel,
          scene.focus,
          initialHoursRef.current,
          scene.sourceArrivalHour,
          Boolean(vessel.selected),
        );
        const label = vessel.selected ? `${vessel.id} / ${selectedMarkerLabel}` : `${vessel.id} / ${scene.aisRecords > 0 ? "AIS" : "CONTEXT"}`;
        const { element, icon, label: labelEl, marker } = makeShipMarker(Boolean(vessel.selected), label);
        marker.setLngLat(initialPosition).addTo(map);
        icon.style.transform = `rotate(${vesselHeadingAtTime(vessel, scene.focus, initialHoursRef.current, scene.sourceArrivalHour, Boolean(vessel.selected))}deg)`;
        element.style.display = vessel.selected ? "" : "none";
        vesselMarkersRef.current.push({ vessel, icon, label: labelEl, marker });
        markersRef.current.push(marker);
        markerGroups.vessels.push(element);
      });

      markerGroupsRef.current = markerGroups;

      window.setTimeout(() => {
        if (cancelled) return;
        fitStory(map, scene, initialHoursRef.current, true);
      }, 260);

      if (!cancelled) setStatus("ready");
    });

    return () => {
      cancelled = true;
      markersRef.current.forEach((marker) => marker.remove());
      markersRef.current = [];
      slickLabelRef.current?.marker.remove();
      slickLabelRef.current = null;
      sourceFixRef.current?.marker.remove();
      sourceFixRef.current = null;
      approachLabelRef.current = null;
      forwardLabelRef.current = null;
      vesselMarkersRef.current = [];
      hindcastFramesRef.current = [];
      map.remove();
      mapRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scene, selectedMarkerLabel, traceMode]);

  // camera follow — debounced so fast slider scrubbing doesn't fire
  // overlapping fitBounds animations that keep aborting each other's tile
  // loads before any of them finish (MapLibre's raster loader can wedge
  // if that happens too many times in a row).
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const timeout = window.setTimeout(() => fitStory(map, scene, hours), 120);
    return () => window.clearTimeout(timeout);
  }, [hours, scene]);

  // layer category on/off
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    Object.entries(layers).forEach(([key, visible]) => {
      layerGroupsRef.current[key as LayerKey].forEach((layerId) => {
        if (map.getLayer(layerId)) {
          map.setLayoutProperty(layerId, "visibility", visible ? "visible" : "none");
        }
      });
      markerGroupsRef.current[key as LayerKey].forEach((element) => {
        element.dataset.categoryHidden = visible ? "" : "true";
        element.style.display = visible ? (element.dataset.forceHidden === "true" ? "none" : "") : "none";
      });
    });
  }, [layers]);

  // time-based state
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !map.isStyleLoaded()) return;

    const [oilLongitude, oilLatitude] = slickPosition(scene, hours);
    const spillReleased = hours >= scene.sourceArrivalHour;
    const extentGrowth = hours <= scene.sourceArrivalHour ? 0.12 : 0.35 + slickProgress(scene, hours) * 0.65;
    const oilAxes = oilAxesForArea(spreadForEvidence(scene));

    if (illustrativeRef.current) {
      const footprintVisible = layers.slick && scene.slickPath.length > 1 && hours > scene.sourceArrivalHour;
      const envelopeVisible = spillReleased && layers.slick && layers.forecast;
      const features: GeoJSON.Feature[] = [
        polygonFeature(
          ellipseRing(scene.focus, oilAxes.semiMajor * 0.82, oilAxes.semiMinor * 0.82, -21),
          {
            fillColor: spillReleased ? "#080909" : "#777b7a",
            fillOpacity: spillReleased ? 0.9 : 0.18,
            outlineColor: spillReleased ? "#f08d88" : "#b7bbb8",
            outlineOpacity: spillReleased ? 0.62 : 0.42,
          },
        ),
      ];
      if (footprintVisible) {
        features.push(
          polygonFeature(
            ellipseRing([oilLongitude, oilLatitude], oilAxes.semiMajor * 0.82, oilAxes.semiMinor * 0.82, -21),
            { fillColor: "#e4574f", fillOpacity: 0.84, outlineColor: "#ffc0b8", outlineOpacity: 0.98 },
          ),
        );
      }
      if (envelopeVisible) {
        features.push(
          polygonFeature(
            ellipseRing(
              [oilLongitude, oilLatitude],
              oilAxes.semiMajor * 1.7 * extentGrowth,
              oilAxes.semiMinor * 1.7 * extentGrowth,
              -21,
            ),
            { fillColor: "#f0a18c", fillOpacity: 0.04, outlineColor: "#f0a18c", outlineOpacity: 0.36 },
          ),
        );
      }
      const source = map.getSource("illustrative") as maplibregl.GeoJSONSource | undefined;
      source?.setData({ type: "FeatureCollection", features });
    }

    if (scene.pipeline) {
      const hindcast = scene.pipeline.hindcast;
      const detectionOpacity = hindcast && hours > 0 ? 0.12 : 0.88;
      const detectionVisible = layers.slick && (hindcast ? hours >= 0 : spillReleased);
      if (map.getLayer("detection-fill")) {
        map.setPaintProperty("detection-fill", "fill-opacity", detectionVisible ? detectionOpacity : 0);
        map.setPaintProperty("detection-outline", "line-opacity", detectionVisible ? 0.95 : 0);
      }

      const frame = activeHindcastFrame(scene, hours);
      if (map.getLayer("hindcast-points")) {
        map.setFilter("hindcast-points", ["==", ["get", "frameHours"], frame?.hours ?? -999]);
      }

      const horizon = activeForecastHours(scene, hours);
      if (map.getLayer("forecast-fill")) {
        map.setFilter("forecast-fill", ["==", ["get", "hours"], horizon ?? -999]);
      }

      const oilCentre = frame ? centroid(frame.points) : undefined;
      if (oilCentre && slickLabelRef.current) {
        slickLabelRef.current.marker.setLngLat(oilCentre);
      }
    }

    if (slickLabelRef.current) {
      if (!scene.pipeline || !activeHindcastFrame(scene, hours)) {
        slickLabelRef.current.marker.setLngLat([oilLongitude, oilLatitude]);
      }
      slickLabelRef.current.element.textContent =
        scene.finding ? slickState(scene, hours)
        : hours < scene.sourceArrivalHour ?
          `PREDICTED SPILL ZONE / EVENT IN ${displayHours(scene.sourceArrivalHour - hours)}H`
        : hours === scene.sourceArrivalHour ?
          "SPILL RELEASE / SOURCE AT FIX"
        : hours < 0 && scene.slickPath.length > 1 ?
          "OIL FOOTPRINT / PRE-SAR DRIFT"
        : hours === 0 && scene.slickPath.length > 1 ?
          "OIL FOOTPRINT / SAR ANCHOR"
        : hours > 0 && scene.slickPath.length > 1 ?
          "OIL FOOTPRINT / FORWARD"
        : `BLACK SPILL / RELEASED ${displayHours(scene.sourceArrivalHour)}H AGO`;
    }

    if (sourceFixRef.current) {
      sourceFixRef.current.element.textContent =
        hours < scene.sourceArrivalHour ?
          `PREDICTED RELEASE ZONE / EVENT IN ${displayHours(scene.sourceArrivalHour - hours)}H`
        : hours === scene.sourceArrivalHour ?
          `${scene.finding?.releaseLabel ?? scene.selectedVessel} / RELEASE EVENT`
        : scene.finding ? scene.finding.releaseLabel
        : `${scene.selectedVessel} / REACHED FIX ${displayHours(hours - scene.sourceArrivalHour)}H AGO`;
    }
    if (approachLabelRef.current) {
      const hidden = !(hours < 0);
      approachLabelRef.current.dataset.forceHidden = hidden ? "true" : "";
      if (approachLabelRef.current.dataset.categoryHidden !== "true") {
        approachLabelRef.current.style.display = hidden ? "none" : "";
      }
    }
    if (forwardLabelRef.current) {
      const hidden = !(hours > 0);
      forwardLabelRef.current.dataset.forceHidden = hidden ? "true" : "";
      if (forwardLabelRef.current.dataset.categoryHidden !== "true") {
        forwardLabelRef.current.style.display = hidden ? "none" : "";
      }
    }

    vesselMarkersRef.current.forEach(({ vessel, icon, label, marker }) => {
      const position = vesselPositionAtTime(vessel, scene.focus, hours, scene.sourceArrivalHour, Boolean(vessel.selected));
      marker.setLngLat(position);
      icon.style.transform = `rotate(${vesselHeadingAtTime(vessel, scene.focus, hours, scene.sourceArrivalHour, Boolean(vessel.selected))}deg)`;
      if (vessel.selected) {
        label.textContent =
          hours < scene.sourceArrivalHour ?
            `${vessel.id} / APPROACHING RELEASE ZONE`
          : hours === scene.sourceArrivalHour ?
            `${vessel.id} / RELEASE EVENT`
          : `${vessel.id} / AT FIX · ${displayHours(hours - scene.sourceArrivalHour)}H AGO`;
      }
    });
  }, [hours, layers, scene]);

  return (
    <div className="cesium-viewer-host" ref={containerRef} data-status={status}>
      {status !== "ready" && (
        <div className="cesium-viewer-status">
          <span className="cesium-viewer-status-dot" />
          {status === "loading" ? "LOADING MAP" : "MAP UNAVAILABLE"}
        </div>
      )}
      <div className="cesium-scenario-hud" aria-label="Evidence status">
        <span>
          <i /> {replayDirection(hours)}
        </span>
        <span>{scene.finding ? "NO LISTED VESSEL" : scene.selectedVessel} / {selectedMarkerLabel}</span>
      </div>
      <div className="cesium-runtime-proof" aria-live="polite">
        <div className="cesium-runtime-proof-heading">
          <i /> {scene.finding ? "SLICK DRIFT" : `${traceMode} TRACE`} ACTIVE
        </div>
        <strong>{slickState(scene, hours)}</strong>
        <span>
          {formatCoordinate(selectedPosition[0], "E", "W")} &nbsp;·&nbsp;{" "}
          {formatCoordinate(selectedPosition[1], "N", "S")}
        </span>
        <small>
          {scene.motionDisclosure} ·{" "}
          {scene.finding ? "" : `${scene.selectedVesselData.path.length} sampled route fixes · `}
          {scene.aisEvidenceLabel} · {replayMoment(hours)}
        </small>
      </div>
      <div className="cesium-map-legend" aria-label="Map layer legend">
        <span>
          <i className="legend-swatch legend-swatch--spill" /> {scene.pipeline?.detector === "analyst" ? "Digitised slick / analyst" : scene.pipeline ? "Detected slick / Stage 1" : "Documented spill"}
        </span>
        {scene.pipeline?.hindcast && (
          <span>
            <i className="legend-swatch legend-swatch--spill" /> Oil particles / {scene.finding ? "backtracked → SAR → forecast" : "source → SAR → forecast"}
          </span>
        )}
        {!(scene.finding && scene.pipeline?.hindcast) && <span>
          <i className="legend-swatch legend-swatch--oil" /> {scene.pipeline ? "Forecast 50% / 90% particle cells / Stage 3" : scene.slickPath.length > 1 ? "Oil footprint / forward" : "Documented oil footprint"}
        </span>}
        {!scene.finding && (
          <>
            <span>
              <i className="legend-swatch legend-swatch--approach" /> {traceMode} approach /
              backward
            </span>
            <span>
              <i className="legend-swatch legend-swatch--forward" /> {traceMode} after fix /
              forward
            </span>
          </>
        )}
      </div>
      <div className="map-attribution">© Esri World Imagery · OpenStreetMap boundary data</div>
    </div>
  );
}
