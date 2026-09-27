"use client";

import { useEffect, useRef, useState } from "react";

import type { Entity, Viewer } from "cesium";
import "cesium/Build/Cesium/Widgets/widgets.css";

import type { FishingHotspot, GeoPoint, PriorityArea } from "@/utils/incidentTypes";

type PriorityOverlayProps = {
  areas: PriorityArea[];
  focus: GeoPoint;
  slickPolygons: GeoPoint[][];
  fishingHotspots?: FishingHotspot[];
};

// Protected areas are hard-edged bounded polygons; fishing effort is a
// continuous density, not a boundary. Rendering it as flat grid squares reads
// as a second set of "regions" and fights the polygon layer visually, so it's
// a soft radial heat blob instead, and only for cells with real weight — a
// wall of low-value tiles just looks like clutter, not a signal.
const FISHING_HEAT_COLOR = "#5ab8ff"; // blue: distinct from the rose/amber/lime already on this map
const FISHING_HEAT_MIN_WEIGHT = 0.25; // hide the long tail of near-zero cells
const FISHING_HEAT_RADIUS_DEG = 0.09; // a bit larger than the 0.1deg cell so blobs blend

function significantHotspots(cells: FishingHotspot[]): FishingHotspot[] {
  const maxHours = Math.max(0, ...cells.map((cell) => cell.hours));
  return cells.filter((cell) => (maxHours > 0 ? cell.hours / maxHours : 0) >= FISHING_HEAT_MIN_WEIGHT);
}

function heatTexture(color: string): string {
  const svg =
    `<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100" viewBox="0 0 100 100">` +
    `<defs><radialGradient id="g" cx="50%" cy="50%" r="50%">` +
    `<stop offset="0%" stop-color="${color}" stop-opacity="0.85"/>` +
    `<stop offset="60%" stop-color="${color}" stop-opacity="0.35"/>` +
    `<stop offset="100%" stop-color="${color}" stop-opacity="0"/>` +
    `</radialGradient></defs>` +
    `<circle cx="50" cy="50" r="50" fill="url(#g)"/></svg>`;
  return "data:image/svg+xml;charset=UTF-8," + encodeURIComponent(svg);
}

function degreesArray(points: GeoPoint[]) {
  return points.flatMap(([longitude, latitude]) => [longitude, latitude]);
}

function areaRings(area: PriorityArea): GeoPoint[][] {
  if (area.geometry.type === "Polygon") {
    return area.geometry.coordinates.map((ring) =>
      ring.map(([longitude, latitude]) => [longitude, latitude] as GeoPoint),
    );
  }
  return area.geometry.coordinates.flatMap((polygon) =>
    polygon.map((ring) =>
      ring.map(([longitude, latitude]) => [longitude, latitude] as GeoPoint),
    ),
  );
}

function centerOf(points: GeoPoint[]): GeoPoint | undefined {
  if (points.length === 0) return undefined;
  const [longitude, latitude] = points.reduce(
    ([totalLongitude, totalLatitude], [pointLongitude, pointLatitude]) => [
      totalLongitude + pointLongitude,
      totalLatitude + pointLatitude,
    ],
    [0, 0],
  );
  return [longitude / points.length, latitude / points.length];
}

export function PriorityOverlay({ areas, focus, slickPolygons, fishingHotspots = [] }: PriorityOverlayProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const viewerRef = useRef<Viewer | null>(null);
  const [status, setStatus] = useState<"loading" | "ready" | "error">("loading");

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
        viewer.cesiumWidget.creditContainer.setAttribute("aria-hidden", "true");
        viewer.cesiumWidget.creditContainer.setAttribute("style", "display:none");
        viewer.scene.backgroundColor = Cesium.Color.fromCssColorString("#050809");
        viewer.scene.globe.baseColor = Cesium.Color.fromCssColorString("#092028");
        viewer.scene.globe.enableLighting = false;
        viewer.scene.fog.enabled = false;
        if (viewer.scene.skyAtmosphere) viewer.scene.skyAtmosphere.show = true;
        viewer.scene.postProcessStages.fxaa.enabled = true;

        const entities: Entity[] = [];
        const boundsPoints = [Cesium.Cartesian3.fromDegrees(...focus, 0)];

        areas.forEach((area) => {
          const rings = areaRings(area);
          rings.forEach((ring, index) => {
            if (ring.length < 4) return;
            boundsPoints.push(...ring.map(([longitude, latitude]) => Cesium.Cartesian3.fromDegrees(longitude, latitude, 0)));
            entities.push(viewer.entities.add({
              name: `${area.name} protected area`,
              polygon: {
                hierarchy: new Cesium.PolygonHierarchy(Cesium.Cartesian3.fromDegreesArray(degreesArray(ring))),
                height: 0,
                material: Cesium.Color.fromCssColorString(area.overlaps ? "#f08d88" : "#ffc36b").withAlpha(area.overlaps ? 0.22 : 0.12),
                outline: true,
                outlineColor: Cesium.Color.fromCssColorString(area.overlaps ? "#f08d88" : "#ffc36b").withAlpha(0.9),
              },
            }));
            if (index === 0) {
              const labelPoint = centerOf(ring);
              if (labelPoint) {
                entities.push(viewer.entities.add({
                  name: `${area.name} label`,
                  position: Cesium.Cartesian3.fromDegrees(...labelPoint, 850),
                  label: {
                    backgroundColor: Cesium.Color.fromCssColorString("#07110f").withAlpha(0.9),
                    fillColor: Cesium.Color.fromCssColorString(area.overlaps ? "#f08d88" : "#ffc36b"),
                    font: "600 9px Satoshi, sans-serif",
                    horizontalOrigin: Cesium.HorizontalOrigin.CENTER,
                    outlineColor: Cesium.Color.fromCssColorString("#07110f"),
                    outlineWidth: 2,
                    pixelOffset: new Cesium.Cartesian2(0, -8),
                    showBackground: true,
                    style: Cesium.LabelStyle.FILL_AND_OUTLINE,
                    text: area.overlaps ? "SLICK OVERLAP" : "PROTECTED AREA",
                  },
                }));
              }
            }
          });
        });

        slickPolygons.forEach((ring, index) => {
          if (ring.length < 4) return;
          boundsPoints.push(...ring.map(([longitude, latitude]) => Cesium.Cartesian3.fromDegrees(longitude, latitude, 30)));
          entities.push(viewer.entities.add({
            name: `Detected slick ${index + 1}`,
            polygon: {
              hierarchy: new Cesium.PolygonHierarchy(Cesium.Cartesian3.fromDegreesArray(degreesArray(ring))),
              height: 30,
              material: Cesium.Color.fromCssColorString("#080909").withAlpha(0.88),
              outline: true,
              outlineColor: Cesium.Color.fromCssColorString("#f08d88").withAlpha(1),
            },
          }));
        });

        const shownHotspots = significantHotspots(fishingHotspots);
        if (shownHotspots.length > 0) {
          const maxHours = Math.max(...fishingHotspots.map((cell) => cell.hours));
          const heatImage = heatTexture(FISHING_HEAT_COLOR);
          shownHotspots.forEach((cell) => {
            const weight = maxHours > 0 ? cell.hours / maxHours : 0;
            const west = cell.lon - FISHING_HEAT_RADIUS_DEG;
            const south = cell.lat - FISHING_HEAT_RADIUS_DEG;
            const east = cell.lon + FISHING_HEAT_RADIUS_DEG;
            const north = cell.lat + FISHING_HEAT_RADIUS_DEG;
            boundsPoints.push(
              Cesium.Cartesian3.fromDegrees(west, south, 0),
              Cesium.Cartesian3.fromDegrees(east, north, 0),
            );
            entities.push(viewer.entities.add({
              name: `Fishing effort ${cell.hours.toFixed(0)} h`,
              position: Cesium.Cartesian3.fromDegrees(cell.lon, cell.lat, 0),
              billboard: {
                image: heatImage,
                scale: 0.6 + weight * 0.9,
                sizeInMeters: false,
                verticalOrigin: Cesium.VerticalOrigin.CENTER,
                horizontalOrigin: Cesium.HorizontalOrigin.CENTER,
                disableDepthTestDistance: Number.POSITIVE_INFINITY,
              },
            }));
          });
        }

        entities.push(viewer.entities.add({
          name: "Incident focus",
          position: Cesium.Cartesian3.fromDegrees(...focus, 700),
          point: {
            color: Cesium.Color.fromCssColorString("#c7f36b"),
            outlineColor: Cesium.Color.fromCssColorString("#07110f"),
            outlineWidth: 3,
            pixelSize: 7,
          },
        }));

        const bounds = Cesium.BoundingSphere.fromPoints(boundsPoints);
        viewer.camera.flyToBoundingSphere(bounds, {
          offset: new Cesium.HeadingPitchRange(
            Cesium.Math.toRadians(0),
            Cesium.Math.toRadians(-90),
            Math.max(bounds.radius * 2.8, 12000),
          ),
          duration: 0.9,
          easingFunction: Cesium.EasingFunction.QUADRATIC_IN_OUT,
        });

        if (!cancelled) setStatus("ready");
      } catch (error) {
        console.error("Failed to initialize priority overlay", error);
        if (!cancelled) setStatus("error");
      }
    }

    // Below the fold: don't pay for Cesium + a second WebGL context until it's near view.
    const observer = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) return;
      observer.disconnect();
      void initialize();
    }, { rootMargin: "400px" });
    if (containerRef.current) observer.observe(containerRef.current);

    return () => {
      cancelled = true;
      observer.disconnect();
      viewerRef.current?.destroy();
      viewerRef.current = null;
    };
  }, [areas, focus, slickPolygons, fishingHotspots]);

  const shownHotspotCount = significantHotspots(fishingHotspots).length;

  return (
    <div className="priority-map" aria-label="Ecological priority overlay map" role="img">
      <div className="priority-map-host" ref={containerRef} data-status={status} />
      {status !== "ready" && (
        <div className="priority-map-status">
          <span />{status === "loading" ? "INITIALIZING PRIORITY OVERLAY" : "OVERLAY UNAVAILABLE"}
        </div>
      )}
      <div className="priority-map-heading">
        <span><i /> ECOLOGICAL PRIORITY OVERLAY</span>
        <strong>
          {areas.length ? `${areas.length} BOUNDARIES` : "NO BOUNDARIES"}
          {shownHotspotCount > 0 ? ` · ${shownHotspotCount} FISHING HOTSPOTS` : ""}
        </strong>
      </div>
      <div className="priority-map-legend">
        <span><i className="priority-legend-swatch priority-legend-swatch--overlap" /> slick overlap</span>
        <span><i className="priority-legend-swatch priority-legend-swatch--area" /> protected area</span>
        <span><i className="priority-legend-swatch priority-legend-swatch--slick" /> detected slick</span>
        {shownHotspotCount > 0 && <span><i className="priority-legend-swatch priority-legend-swatch--fishing" /> fishing effort density</span>}
      </div>
      <small className="priority-map-attribution">
        Esri World Imagery · OpenStreetMap boundary data{shownHotspotCount > 0 ? " · Global Fishing Watch effort" : ""} · incident focus in lime
      </small>
    </div>
  );
}
