"use client";

import { useEffect, useRef, useState } from "react";

import type { Entity, PointPrimitiveCollection, Viewer } from "cesium";
import "cesium/Build/Cesium/Widgets/widgets.css";

import type { GeoPoint, IncidentScene, RealVessel } from "@/utils/incidentTypes";
import {
  TRACE_END_HOURS,
  TRACE_START_HOURS,
} from "@/utils/replayTimeline";

type LayerKey = "slick" | "forecast" | "vessels" | "protected";

type CesiumGlobeProps = {
  hours: number;
  layers: Record<LayerKey, boolean>;
  scene: IncidentScene;
};

declare global {
  interface Window {
    CESIUM_BASE_URL?: string;
  }
}

type VesselMarker = {
  entity: Entity;
  path: GeoPoint[];
};

function degreesArray(points: GeoPoint[]) {
  return points.flatMap(([longitude, latitude]) => [longitude, latitude]);
}

function color(Cesium: typeof import("cesium"), value: string, alpha = 1) {
  return Cesium.Color.fromCssColorString(value).withAlpha(alpha);
}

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
  return Math.atan2(next[1] - current[1], next[0] - current[0]);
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

  // Start drift at the source event. 0H is the SAR anchor, not the moment
  // the oil suddenly begins moving.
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

function replayCamera(
  Cesium: typeof import("cesium"),
  scene: IncidentScene,
  selectedVessel: RealVessel,
  hours: number,
) {
  const shipPoint = Cesium.Cartesian3.fromDegrees(
    ...vesselPositionAtTime(
      selectedVessel,
      scene.focus,
      hours,
      scene.sourceArrivalHour,
      true,
    ),
    0,
  );
  const horizon = activeForecastHours(scene, hours);
  const plume = activeHindcastFrame(scene, hours);
  const storyPoints: GeoPoint[] =
    scene.pipeline?.hindcast && hours < 0 ?
      // before the SAR pass, follow the oil: the source plus the particles released so far
      [scene.focus, ...(plume?.points ?? [])]
    : scene.pipeline?.hindcast ?
      // at and after the SAR pass: the SAR slick plus where its oil has moved to
      [...scene.pipeline.detection.polygons.flat(), ...(plume?.points ?? [])]
    : scene.pipeline ?
      [
        scene.focus,
        ...scene.pipeline.detection.polygons.flat(),
        ...(scene.pipeline.forecast.find((h) => h.hours === horizon)?.contour50.flat() ?? []),
      ]
    : [scene.focus, slickPosition(scene, hours), ...(hours >= 0 ? scene.slickPath : [])];
  const oilPoints = storyPoints.map((point) => Cesium.Cartesian3.fromDegrees(...point, 0));

  const bounds = Cesium.BoundingSphere.fromPoints([...oilPoints, shipPoint]);
  // Fit the whole evidence story, not only the currently selected marker.
  // A little extra range is only added once the story becomes geographically
  // wide; close incidents retain the previous tight zoom.
  const wideStory = bounds.radius > 40_000;
  const zoomOutFactor = wideStory ? 4.2 : 3.2;
  const minimumRange = bounds.radius < 8_000 ? 7_000 : 12_000;
  return { bounds, range: Math.max(bounds.radius * zoomOutFactor, minimumRange) };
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

export function CesiumGlobe({ hours, layers, scene }: CesiumGlobeProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const viewerRef = useRef<Viewer | null>(null);
  const groupsRef = useRef<Record<LayerKey, Entity[]>>({
    slick: [],
    forecast: [],
    vessels: [],
    protected: [],
  });
  const oilFootprintRef = useRef<Entity | null>(null);
  const oilAnchorRef = useRef<Entity | null>(null);
  const slickLabelRef = useRef<Entity | null>(null);
  const extentEnvelopeRef = useRef<Entity | null>(null);
  // real pipeline geometry (only when the scene has a registered run)
  const detectionRef = useRef<Entity[]>([]);
  const forecastRef = useRef<Array<{ hours: number; entity: Entity }>>([]);
  const hindcastRef = useRef<Array<{ hours: number; collection: PointPrimitiveCollection }>>([]);
  const sourceFixRef = useRef<Entity | null>(null);
  const approachLabelRef = useRef<Entity | null>(null);
  const forwardLabelRef = useRef<Entity | null>(null);
  const vesselMarkersRef = useRef<VesselMarker[]>([]);
  const initialHoursRef = useRef(0);
  const focusAnimationRef = useRef<number | null>(null);
  const [status, setStatus] = useState<"loading" | "ready" | "error">(
    "loading",
  );
  const selectedPosition = vesselPositionAtTime(
    scene.selectedVesselData,
    scene.focus,
    hours,
    scene.sourceArrivalHour,
    true,
  );
  const traceMode = scene.aisRecords > 0 ? "AIS" : "VALIDATION";
  const selectedMarkerLabel = scene.aisRecords > 0 ? "DOCUMENTED AIS" : "SOURCE ID";

  useEffect(() => {
    initialHoursRef.current = hours;
  }, [hours]);

  useEffect(() => {
    let cancelled = false;

    async function initialize() {
      if (!containerRef.current) return;

      try {
        window.CESIUM_BASE_URL = "/Cesium/";
        const Cesium = await import("cesium");

        if (cancelled || !containerRef.current) return;

        const viewer = new Cesium.Viewer(containerRef.current, {
          animation: false,
          baseLayerPicker: false,
          baseLayer: new Cesium.ImageryLayer(
            new Cesium.UrlTemplateImageryProvider({
              url: "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
              credit: "© Esri World Imagery",
            }),
          ),
          fullscreenButton: false,
          geocoder: false,
          homeButton: false,
          infoBox: false,
          navigationHelpButton: false,
          sceneModePicker: false,
          selectionIndicator: false,
          shouldAnimate: false,
          timeline: false,
          terrainProvider: new Cesium.EllipsoidTerrainProvider(),
          // Render only on change (camera, tiles, requestRender) instead of 60fps.
          requestRenderMode: true,
          maximumRenderTimeChange: Infinity,
          // Camera looks straight down, so sky/sun/moon never show; skip loading them.
          skyBox: false,
        });
        if (viewer.scene.sun) viewer.scene.sun.show = false;
        if (viewer.scene.moon) viewer.scene.moon.show = false;

        viewerRef.current = viewer;
        // Cesium's built-in credit strip is hidden here because the page keeps
        // the required OpenStreetMap attribution in its own quiet footer.
        viewer.cesiumWidget.creditContainer.setAttribute("aria-hidden", "true");
        viewer.cesiumWidget.creditContainer.setAttribute(
          "style",
          "display:none",
        );
        viewer.scene.backgroundColor =
          Cesium.Color.fromCssColorString("#050809");
        viewer.scene.globe.baseColor =
          Cesium.Color.fromCssColorString("#092028");
        viewer.scene.globe.enableLighting = false;
        viewer.scene.fog.enabled = false;
        if (viewer.scene.skyAtmosphere) {
          viewer.scene.skyAtmosphere.show = true;
        }
        viewer.scene.postProcessStages.fxaa.enabled = true;
        viewer.camera.setView({
          destination: Cesium.Cartesian3.fromDegrees(
            ...scene.focus,
            45000,
          ),
          orientation: {
            heading: Cesium.Math.toRadians(0),
            pitch: Cesium.Math.toRadians(-90),
            roll: 0,
          },
        });

        const groups: Record<LayerKey, Entity[]> = {
          slick: [],
          forecast: [],
          vessels: [],
          protected: [],
        };
        const activeVessels = scene.vessels;
        const initialOilPosition = slickPosition(scene, initialHoursRef.current);
        const initialOilAxes = oilAxesForArea(spreadForEvidence(scene));

        if (scene.pipeline) {
          // Stage 1 detected slick polygons, then Stage 3 50% forecast contours per horizon
          scene.pipeline.detection.polygons.forEach((ring, index) => {
            const entity = viewer.entities.add({
              name: `Detected slick ${index + 1} (Stage 1)`,
              polygon: {
                hierarchy: Cesium.Cartesian3.fromDegreesArray(degreesArray(ring)),
                height: 0,
                material: color(Cesium, "#080909", 0.88),
                outline: true,
                outlineColor: color(Cesium, "#f08d88", 0.95),
              },
            });
            groups.slick.push(entity);
            detectionRef.current.push(entity);
          });
          // oil particles on their way from the source into the SAR slick, one cloud per 2 h frame
          scene.pipeline.hindcast?.frames.forEach((frame) => {
            const collection = new Cesium.PointPrimitiveCollection();
            collection.show = false;
            frame.points.forEach(([longitude, latitude]) => {
              collection.add({
                position: Cesium.Cartesian3.fromDegrees(longitude, latitude, 30),
                color: color(Cesium, "#141414", 0.95),
                outlineColor: color(Cesium, "#f08d88", 0.85),
                outlineWidth: 1,
                pixelSize: 5,
              });
            });
            viewer.scene.primitives.add(collection);
            hindcastRef.current.push({ hours: frame.hours, collection });
          });
          scene.pipeline.forecast.forEach((horizon) => {
            // 90% cells faint underneath, 50% cells solid on top
            [
              { rings: horizon.contour90, label: "90%", alpha: 0.14 },
              { rings: horizon.contour50, label: "50%", alpha: 0.55 },
            ].forEach(({ rings, label, alpha }) => {
              rings.forEach((ring) => {
                const entity = viewer.entities.add({
                  name: `Forecast +${horizon.hours}H (${label} of particles)`,
                  show: false,
                  polygon: {
                    hierarchy: Cesium.Cartesian3.fromDegreesArray(degreesArray(ring)),
                    height: 0,
                    material: color(Cesium, "#f0a18c", alpha),
                  },
                });
                groups.forecast.push(entity);
                forecastRef.current.push({ hours: horizon.hours, entity });
              });
            });
          });
          scene.pipeline.priorityAreas.forEach((area) => {
            area.polygons.forEach((ring, index) => {
              const entity = viewer.entities.add({
                name: `${area.name} protected area`,
                polygon: {
                  hierarchy: new Cesium.PolygonHierarchy(
                    Cesium.Cartesian3.fromDegreesArray(degreesArray(ring)),
                  ),
                  height: 0,
                  material: color(Cesium, area.overlaps ? "#f08d88" : "#ffc36b", area.overlaps ? 0.2 : 0.1),
                  outline: true,
                  outlineColor: color(Cesium, area.overlaps ? "#f08d88" : "#ffc36b", 0.88),
                },
              });
              groups.protected.push(entity);
              if (index === 0) {
                entity.name = `${area.name} protected area boundary`;
              }
            });
          });
        }

        const oilAnchor = viewer.entities.add({
            name: "Documented black oil footprint",
          position: Cesium.Cartesian3.fromDegrees(...scene.focus, 40),
          ellipse: {
            material: color(Cesium, "#080909", 0.9),
            outline: true,
            outlineColor: color(Cesium, "#f08d88", 0.62),
            semiMajorAxis: initialOilAxes.semiMajor * 0.82,
            semiMinorAxis: initialOilAxes.semiMinor * 0.82,
            rotation: Cesium.Math.toRadians(-21),
          },
        });
        groups.slick.push(oilAnchor);
        oilAnchorRef.current = oilAnchor;

        const oilFootprint = viewer.entities.add({
          name: "Forward moving oil footprint",
          position: Cesium.Cartesian3.fromDegrees(...initialOilPosition, 120),
          ellipse: {
            height: 240,
            material: color(Cesium, "#e4574f", 0.84),
            outline: true,
            outlineColor: color(Cesium, "#ffc0b8", 0.98),
            semiMajorAxis: initialOilAxes.semiMajor * 0.82,
            semiMinorAxis: initialOilAxes.semiMinor * 0.82,
            rotation: Cesium.Math.toRadians(-21),
          },
        });
        groups.slick.push(oilFootprint);
        oilFootprintRef.current = oilFootprint;

        const slickLabel = viewer.entities.add({
          name: "Documented oil spill label",
          position: Cesium.Cartesian3.fromDegrees(...initialOilPosition, 1100),
          label: {
            backgroundColor: color(Cesium, "#07110f", 0.94),
            fillColor: color(Cesium, "#f08d88"),
            font: "600 10px Satoshi, sans-serif",
            horizontalOrigin: Cesium.HorizontalOrigin.CENTER,
            outlineColor: color(Cesium, "#07110f"),
            outlineWidth: 2,
            pixelOffset: new Cesium.Cartesian2(0, -30),
            showBackground: true,
            style: Cesium.LabelStyle.FILL_AND_OUTLINE,
              text:
              initialHoursRef.current > scene.sourceArrivalHour && scene.slickPath.length > 1 ?
                "OIL FOOTPRINT / TRACE"
              : `OIL SPILL / ${scene.extentMetric.toUpperCase()}`,
          },
        });
        groups.slick.push(slickLabel);
        slickLabelRef.current = slickLabel;

        const extentEnvelope = viewer.entities.add({
          name: "SAR extent context",
          position: Cesium.Cartesian3.fromDegrees(...initialOilPosition, 60),
          ellipse: {
            material: color(Cesium, "#f0a18c", 0.04),
            outline: true,
            outlineColor: color(Cesium, "#f0a18c", 0.36),
            semiMajorAxis: initialOilAxes.semiMajor * 1.7,
            semiMinorAxis: initialOilAxes.semiMinor * 1.7,
            rotation: Cesium.Math.toRadians(-21),
          },
        });
        groups.forecast.push(extentEnvelope);
        extentEnvelopeRef.current = extentEnvelope;

        if (scene.pipeline) {
          // real Stage 1 / Stage 3 geometry replaces the illustrative ellipses
          for (const entity of [oilAnchor, oilFootprint, extentEnvelope]) viewer.entities.remove(entity);
          groups.slick = groups.slick.filter((entity) => entity !== oilAnchor && entity !== oilFootprint);
          groups.forecast = groups.forecast.filter((entity) => entity !== extentEnvelope);
          oilAnchorRef.current = null;
          oilFootprintRef.current = null;
          extentEnvelopeRef.current = null;
        }

        const sourceFix = viewer.entities.add({
          name: `${scene.selectedVessel} incident fix`,
          position: Cesium.Cartesian3.fromDegrees(
            ...scene.focus,
            980,
          ),
          label: {
            backgroundColor: color(Cesium, "#07110f", 0.92),
            fillColor: color(Cesium, "#c7f36b"),
            font: "600 10px Satoshi, sans-serif",
            horizontalOrigin: Cesium.HorizontalOrigin.CENTER,
            outlineColor: color(Cesium, "#07110f"),
            outlineWidth: 2,
            pixelOffset: new Cesium.Cartesian2(0, 26),
            showBackground: true,
            style: Cesium.LabelStyle.FILL_AND_OUTLINE,
            text: `${scene.selectedVessel} / INCIDENT FIX`,
          },
          point: {
            color: color(Cesium, "#c7f36b"),
            outlineColor: color(Cesium, "#c7f36b", 0.24),
            outlineWidth: 8,
            pixelSize: 6,
          },
        });
        groups.vessels.push(sourceFix);
        sourceFixRef.current = sourceFix;

        activeVessels.forEach((vessel: RealVessel) => {
          if (vessel.selected) {
            const incidentIndex = nearestPathIndex(
              vessel.path,
              scene.focus,
            );
            const approachPath = vessel.path.slice(0, incidentIndex + 1);
            const forwardPath = vessel.path.slice(incidentIndex);

            const approachTrack = viewer.entities.add({
              name: `${vessel.id} ${traceMode} approach to spill`,
              polyline: {
                material: color(Cesium, "#c7f36b", 0.95),
                positions: Cesium.Cartesian3.fromDegreesArray(
                  degreesArray(approachPath),
                ),
                width: 5,
              },
            });
            const forwardTrack = viewer.entities.add({
              name: `${vessel.id} ${traceMode} continuation after spill`,
              polyline: {
                material: color(Cesium, "#8be6d3", 0.9),
                positions: Cesium.Cartesian3.fromDegreesArray(
                  degreesArray(forwardPath),
                ),
                width: 4,
              },
            });
            const approachLabel = viewer.entities.add({
              name: `${vessel.id} approach trace label`,
              position: Cesium.Cartesian3.fromDegrees(...approachPath[0], 920),
              label: {
                backgroundColor: color(Cesium, "#07110f", 0.92),
                fillColor: color(Cesium, "#c7f36b"),
                font: "600 10px Satoshi, sans-serif",
                horizontalOrigin: Cesium.HorizontalOrigin.LEFT,
                pixelOffset: new Cesium.Cartesian2(14, -18),
                show: false,
                showBackground: true,
                style: Cesium.LabelStyle.FILL,
                text: `BACKWARD / ${approachPath.length} ${traceMode} FIXES`,
              },
            });
            const forwardLabel = viewer.entities.add({
              name: `${vessel.id} post-incident trace label`,
              position: Cesium.Cartesian3.fromDegrees(
                ...forwardPath[forwardPath.length - 1],
                920,
              ),
              label: {
                backgroundColor: color(Cesium, "#07110f", 0.92),
                fillColor: color(Cesium, "#8be6d3"),
                font: "600 10px Satoshi, sans-serif",
                horizontalOrigin: Cesium.HorizontalOrigin.LEFT,
                pixelOffset: new Cesium.Cartesian2(18, -72),
                show: false,
                showBackground: true,
                style: Cesium.LabelStyle.FILL,
                text: `FORWARD / ${forwardPath.length} ${traceMode} FIXES`,
              },
            });
            approachLabelRef.current = approachLabel;
            forwardLabelRef.current = forwardLabel;
            groups.vessels.push(
              approachTrack,
              forwardTrack,
              approachLabel,
              forwardLabel,
            );
          } else {
            const track = viewer.entities.add({
              name: `${vessel.id} ${traceMode} track`,
              polyline: {
                material: color(Cesium, "#8be6d3", 0.18),
                positions: Cesium.Cartesian3.fromDegreesArray(
                  degreesArray(vessel.path),
                ),
                width: 1.2,
              },
            });
            groups.vessels.push(track);
          }
          const initialPosition = vesselPositionAtTime(
            vessel,
            scene.focus,
            initialHoursRef.current,
            scene.sourceArrivalHour,
            Boolean(vessel.selected),
          );
          const marker = viewer.entities.add({
            name: `${vessel.id} · MMSI ${vessel.mmsi}`,
            show: Boolean(vessel.selected),
            position: Cesium.Cartesian3.fromDegrees(...initialPosition, 650),
            billboard: {
              disableDepthTestDistance: Number.POSITIVE_INFINITY,
              image: shipIcon(Boolean(vessel.selected)),
              rotation: vesselHeadingAtTime(
                vessel,
                scene.focus,
                initialHoursRef.current,
                scene.sourceArrivalHour,
                Boolean(vessel.selected),
              ),
              scale: vessel.selected ? 0.72 : 0.56,
              verticalOrigin: Cesium.VerticalOrigin.CENTER,
            },
            point: {
              color:
                vessel.selected ?
                  color(Cesium, "#c7f36b")
                : color(Cesium, "#8be6d3"),
              outlineColor:
                vessel.selected ?
                  color(Cesium, "#c7f36b", 0.2)
                : color(Cesium, "#8be6d3", 0.12),
              outlineWidth: vessel.selected ? 7 : 3,
              pixelSize: vessel.selected ? 5 : 3,
            },
            label: {
              fillColor:
                vessel.selected ?
                  color(Cesium, "#c7f36b")
                : color(Cesium, "#d4fff5"),
              font:
                vessel.selected ?
                  "600 10px Satoshi, sans-serif"
                : "500 9px Satoshi, sans-serif",
              horizontalOrigin: Cesium.HorizontalOrigin.LEFT,
              pixelOffset:
                vessel.selected ?
                  new Cesium.Cartesian2(15, 4)
                : new Cesium.Cartesian2(12, -7),
              show: vessel.selected,
              showBackground: true,
              backgroundColor: color(
                Cesium,
                vessel.selected ? "#07110f" : "#07110f",
                vessel.selected ? 0.92 : 0.72,
              ),
              style: Cesium.LabelStyle.FILL,
              text:
                vessel.selected ?
                  `${vessel.id} / ${selectedMarkerLabel}`
                : `${vessel.id} / ${scene.aisRecords > 0 ? "AIS" : "CONTEXT"}`,
            },
          });
          groups.vessels.push(marker);
          vesselMarkersRef.current.push({ entity: marker, path: vessel.path });
        });

        groupsRef.current = groups;
        focusAnimationRef.current = window.setTimeout(() => {
          if (cancelled || viewer.isDestroyed()) return;
          const { bounds, range } = replayCamera(
            Cesium,
            scene,
            scene.selectedVesselData,
            initialHoursRef.current,
          );

          viewer.camera.flyToBoundingSphere(bounds, {
            offset: new Cesium.HeadingPitchRange(
              Cesium.Math.toRadians(0),
              Cesium.Math.toRadians(-90),
              range,
            ),
            duration: 1.8,
            easingFunction: Cesium.EasingFunction.QUADRATIC_IN_OUT,
          });
        }, 320);

        if (!cancelled) setStatus("ready");
      } catch (error) {
        console.error("Failed to initialize Cesium viewer", error);
        if (!cancelled) setStatus("error");
      }
    }

    void initialize();

    return () => {
      cancelled = true;
      if (focusAnimationRef.current)
        window.clearTimeout(focusAnimationRef.current);
      viewerRef.current?.destroy();
      viewerRef.current = null;
      oilFootprintRef.current = null;
      oilAnchorRef.current = null;
      slickLabelRef.current = null;
      extentEnvelopeRef.current = null;
      sourceFixRef.current = null;
      approachLabelRef.current = null;
      forwardLabelRef.current = null;
      vesselMarkersRef.current = [];
      detectionRef.current = [];
      forecastRef.current = [];
      hindcastRef.current = [];
    };
  }, [scene, selectedMarkerLabel, traceMode]);

  useEffect(() => {
    let cancelled = false;

    void import("cesium").then((Cesium) => {
      const viewer = viewerRef.current;
      if (cancelled || !viewer || viewer.isDestroyed()) return;

      viewer.camera.cancelFlight();
      const { bounds, range } = replayCamera(Cesium, scene, scene.selectedVesselData, hours);
      viewer.camera.flyToBoundingSphere(bounds, {
        offset: new Cesium.HeadingPitchRange(
          Cesium.Math.toRadians(0),
          Cesium.Math.toRadians(-90),
          range,
        ),
        duration: 0.24,
        easingFunction: Cesium.EasingFunction.QUADRATIC_IN_OUT,
      });
    });

    return () => {
      cancelled = true;
    };
  }, [hours, scene]);

  useEffect(() => {
    Object.entries(layers).forEach(([key, visible]) => {
      groupsRef.current[key as LayerKey].forEach((entity) => {
        entity.show = visible;
      });
    });

    void import("cesium").then((Cesium) => {
      const [oilLongitude, oilLatitude] = slickPosition(scene, hours);
      const oilAxes = oilAxesForArea(spreadForEvidence(scene));
      const oilPosition = Cesium.Cartesian3.fromDegrees(
        oilLongitude,
        oilLatitude,
        100,
      );
      const slickLabelPosition = Cesium.Cartesian3.fromDegrees(
        oilLongitude,
        oilLatitude,
        1100,
      );
      const spillReleased = hours >= scene.sourceArrivalHour;
      const slickActive = spillReleased && layers.slick;
      // Keep a tiny non-zero geometry while the slick is hidden; Cesium cannot
      // normalize an ellipse with zero axes during its render pass.
      const extentGrowth =
        hours <= scene.sourceArrivalHour ? 0.12 : 0.35 + slickProgress(scene, hours) * 0.65;

      if (oilAnchorRef.current) {
        oilAnchorRef.current.show = layers.slick;
        oilAnchorRef.current.name = spillReleased ?
          "Documented black oil footprint"
        : "Predicted release zone";
        oilAnchorRef.current.position = new Cesium.ConstantPositionProperty(
          Cesium.Cartesian3.fromDegrees(...scene.focus, 40),
        );
        if (oilAnchorRef.current.ellipse) {
          oilAnchorRef.current.ellipse.material = new Cesium.ColorMaterialProperty(
            color(Cesium, spillReleased ? "#080909" : "#777b7a", spillReleased ? 0.9 : 0.18),
          );
          oilAnchorRef.current.ellipse.outlineColor = new Cesium.ConstantProperty(
            color(Cesium, spillReleased ? "#f08d88" : "#b7bbb8", spillReleased ? 0.62 : 0.42),
          );
        }
      }
      if (oilFootprintRef.current) {
        oilFootprintRef.current.show =
          slickActive && scene.slickPath.length > 1 && hours > scene.sourceArrivalHour;
        oilFootprintRef.current.position = new Cesium.ConstantPositionProperty(
          oilPosition,
        );
      }
      if (slickLabelRef.current) {
        slickLabelRef.current.show = layers.slick;
        slickLabelRef.current.position = new Cesium.ConstantPositionProperty(
          slickLabelPosition,
        );
        if (slickLabelRef.current.label) {
          slickLabelRef.current.label.text = new Cesium.ConstantProperty(
            hours < scene.sourceArrivalHour ?
              `PREDICTED SPILL ZONE / EVENT IN ${displayHours(scene.sourceArrivalHour - hours)}H`
            : hours === scene.sourceArrivalHour ?
              "SPILL RELEASE / SOURCE AT FIX"
            : hours < 0 && scene.slickPath.length > 1 ?
              "OIL FOOTPRINT / PRE-SAR DRIFT"
            : hours === 0 && scene.slickPath.length > 1 ?
              "OIL FOOTPRINT / SAR ANCHOR"
            : hours > 0 && scene.slickPath.length > 1 ?
              "OIL FOOTPRINT / FORWARD"
            : `BLACK SPILL / RELEASED ${displayHours(scene.sourceArrivalHour)}H AGO`,
          );
        }
      }
      if (extentEnvelopeRef.current) {
        extentEnvelopeRef.current.show = slickActive && layers.forecast;
        extentEnvelopeRef.current.position =
          new Cesium.ConstantPositionProperty(oilPosition);
      }
      if (sourceFixRef.current?.label) {
        sourceFixRef.current.label.text = new Cesium.ConstantProperty(
          hours < scene.sourceArrivalHour ?
            `PREDICTED RELEASE ZONE / EVENT IN ${displayHours(scene.sourceArrivalHour - hours)}H`
          : hours === scene.sourceArrivalHour ?
            `${scene.selectedVessel} / RELEASE EVENT`
          : `${scene.selectedVessel} / REACHED FIX ${displayHours(hours - scene.sourceArrivalHour)}H AGO`,
        );
        sourceFixRef.current.label.pixelOffset = new Cesium.ConstantProperty(
          new Cesium.Cartesian2(0, hours < 0 ? -34 : 26),
        );
      }
      if (approachLabelRef.current) approachLabelRef.current.show = hours < 0;
      if (forwardLabelRef.current) forwardLabelRef.current.show = hours > 0;

      vesselMarkersRef.current.forEach(({ entity, path }) => {
        const vessel = scene.vessels.find((candidate) => candidate.path === path);
        if (!vessel) return;
        const [longitude, latitude] = vesselPositionAtTime(
          vessel,
          scene.focus,
          hours,
          scene.sourceArrivalHour,
          Boolean(vessel.selected),
        );
        entity.position = new Cesium.ConstantPositionProperty(
          Cesium.Cartesian3.fromDegrees(longitude, latitude, 650),
        );
        if (entity.billboard) {
          entity.billboard.rotation = new Cesium.ConstantProperty(
            vesselHeadingAtTime(
              vessel,
              scene.focus,
              hours,
              scene.sourceArrivalHour,
              Boolean(vessel.selected),
            ),
          );
        }
        if (entity.label && vessel.selected) {
          entity.label.text = new Cesium.ConstantProperty(
            hours < scene.sourceArrivalHour ?
              `${vessel.id} / APPROACHING RELEASE ZONE`
            : hours === scene.sourceArrivalHour ?
              `${vessel.id} / RELEASE EVENT`
            : `${vessel.id} / AT FIX · ${displayHours(hours - scene.sourceArrivalHour)}H AGO`,
          );
        }
      });

      if (scene.pipeline) {
        // the SAR detection exists once the spill is released; the forecast contour
        // shown is the first horizon at or beyond the replay moment
        const hindcast = scene.pipeline.hindcast;
        // with a hindcast the SAR outline appears at the SAR pass, when the particles land on it,
        // then fades to a reference footprint while the same oil drifts on
        detectionRef.current.forEach((entity) => {
          entity.show = layers.slick && (hindcast ? hours >= 0 : spillReleased);
          if (entity.polygon) {
            entity.polygon.material = new Cesium.ColorMaterialProperty(
              color(Cesium, "#080909", hindcast && hours > 0 ? 0.12 : 0.88),
            );
          }
        });
        const frame = activeHindcastFrame(scene, hours);
        const frameHours = frame?.hours;
        const oilCentre = frame ? centroid(frame.points) : undefined;
        if (oilCentre && slickLabelRef.current) {
          slickLabelRef.current.position = new Cesium.ConstantPositionProperty(
            Cesium.Cartesian3.fromDegrees(...oilCentre, 1100),
          );
        }
        hindcastRef.current.forEach(({ hours: h, collection }) => {
          collection.show = layers.slick && h === frameHours;
        });
        const horizon = activeForecastHours(scene, hours);
        forecastRef.current.forEach(({ hours: h, entity }) => {
          entity.show = layers.forecast && h === horizon;
        });
      }

      if (oilFootprintRef.current?.ellipse) {
        oilFootprintRef.current.ellipse.semiMajorAxis =
          new Cesium.ConstantProperty(oilAxes.semiMajor * 0.82);
        oilFootprintRef.current.ellipse.semiMinorAxis =
          new Cesium.ConstantProperty(oilAxes.semiMinor * 0.82);
      }
      if (extentEnvelopeRef.current?.ellipse) {
        extentEnvelopeRef.current.ellipse.semiMajorAxis =
          new Cesium.ConstantProperty(oilAxes.semiMajor * 1.7 * extentGrowth);
        extentEnvelopeRef.current.ellipse.semiMinorAxis =
          new Cesium.ConstantProperty(oilAxes.semiMinor * 1.7 * extentGrowth);
      }
      // requestRenderMode: entity edits don't always schedule a frame on their own.
      viewerRef.current?.scene.requestRender();
    });
  }, [hours, layers, scene]);

  return (
    <div className="cesium-viewer-host" ref={containerRef} data-status={status}>
      {status !== "ready" && (
        <div className="cesium-viewer-status">
          <span className="cesium-viewer-status-dot" />
          {status === "loading" ?
            "INITIALIZING CESIUM GLOBE"
          : "GLOBE UNAVAILABLE"}
        </div>
      )}
      <div className="cesium-scenario-hud" aria-label="Evidence status">
        <span>
          <i /> {replayDirection(hours)}
        </span>
        <span>{scene.selectedVessel} / {selectedMarkerLabel}</span>
      </div>
      <div className="cesium-runtime-proof" aria-live="polite">
        <div className="cesium-runtime-proof-heading">
          <i /> {traceMode} TRACE ACTIVE
        </div>
        <strong>{slickState(scene, hours)}</strong>
        <span>
          {formatCoordinate(selectedPosition[0], "E", "W")} &nbsp;·&nbsp;{" "}
          {formatCoordinate(selectedPosition[1], "N", "S")}
        </span>
        <small>
          {scene.motionDisclosure} · {scene.selectedVesselData.path.length} sampled
          route fixes · {scene.aisEvidenceLabel} · {replayMoment(hours)}
        </small>
      </div>
      <div className="cesium-map-legend" aria-label="Globe layer legend">
        <span>
          <i className="legend-swatch legend-swatch--spill" /> {scene.pipeline?.detector === "analyst" ? "Digitised slick / analyst" : scene.pipeline ? "Detected slick / Stage 1" : "Documented spill"}
        </span>
        {scene.pipeline?.hindcast && (
          <span>
            <i className="legend-swatch legend-swatch--spill" /> Oil particles / source → SAR → forecast
          </span>
        )}
        <span>
          <i className="legend-swatch legend-swatch--oil" /> {scene.pipeline ? "Forecast 50% / 90% particle cells / Stage 3" : scene.slickPath.length > 1 ? "Oil footprint / forward" : "Documented oil footprint"}
        </span>
        <span>
          <i className="legend-swatch legend-swatch--approach" /> {traceMode} approach /
          backward
        </span>
        <span>
          <i className="legend-swatch legend-swatch--forward" /> {traceMode} after fix /
          forward
        </span>
      </div>
      <div className="map-attribution">© Esri World Imagery · OpenStreetMap boundary data</div>
    </div>
  );
}
