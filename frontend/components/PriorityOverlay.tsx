"use client";

import { useEffect, useRef, useState } from "react";

import * as maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";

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

// Rasterized directly on a canvas rather than as an SVG data URI: MapLibre's
// loadImage() fetches+decodes via the browser's image pipeline, which some
// browsers refuse for inline SVG data URIs ("source image could not be
// decoded"). A canvas produces pixel data addImage() can use with no decode
// step at all.
function heatTexture(color: string): ImageData {
  const canvas = document.createElement("canvas");
  canvas.width = 100;
  canvas.height = 100;
  const ctx = canvas.getContext("2d")!;
  const gradient = ctx.createRadialGradient(50, 50, 0, 50, 50, 50);
  gradient.addColorStop(0, `${color}d9`); // ~0.85 alpha
  gradient.addColorStop(0.6, `${color}59`); // ~0.35 alpha
  gradient.addColorStop(1, `${color}00`);
  ctx.fillStyle = gradient;
  ctx.beginPath();
  ctx.arc(50, 50, 50, 0, Math.PI * 2);
  ctx.fill();
  return ctx.getImageData(0, 0, 100, 100);
}

function areaRings(area: PriorityArea): GeoPoint[][] {
  if (area.geometry.type === "Polygon") {
    return area.geometry.coordinates.map((ring) =>
      ring.map(([longitude, latitude]) => [longitude, latitude] as GeoPoint),
    );
  }
  return area.geometry.coordinates.flatMap((polygon) =>
    polygon.map((ring) => ring.map(([longitude, latitude]) => [longitude, latitude] as GeoPoint)),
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

function makeLabelMarker(text: string, variant: "amber" | "rose") {
  const element = document.createElement("div");
  element.className = `po-label po-label--${variant}`;
  element.textContent = text;
  return new maplibregl.Marker({ element, anchor: "bottom" });
}

function makeFocusMarker() {
  const element = document.createElement("div");
  element.className = "po-focus";
  return new maplibregl.Marker({ element, anchor: "center" });
}

export function PriorityOverlay({ areas, focus, slickPolygons, fishingHotspots = [] }: PriorityOverlayProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const markersRef = useRef<maplibregl.Marker[]>([]);
  const [status, setStatus] = useState<"loading" | "ready" | "error">("loading");

  useEffect(() => {
    let cancelled = false;

    function initialize() {
      if (!containerRef.current) return;

      try {
        // Next's webpack build can't resolve the module worker maplibre-gl
        // creates via import.meta.url, so it's served as a static file
        // instead (copied by the predev/prebuild npm scripts).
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
          center: focus,
          zoom: 9,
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

          const bounds = new maplibregl.LngLatBounds(focus, focus);

          map.addSource("protected", {
            type: "geojson",
            data: {
              type: "FeatureCollection",
              features: areas.flatMap((area) =>
                areaRings(area)
                  .filter((ring) => ring.length >= 4)
                  .map((ring) =>
                    polygonFeature(ring, {
                      fillColor: area.overlaps ? "#f08d88" : "#ffc36b",
                      fillOpacity: area.overlaps ? 0.22 : 0.12,
                      outlineColor: area.overlaps ? "#f08d88" : "#ffc36b",
                    }),
                  ),
              ),
            },
          });
          map.addLayer({
            id: "protected-fill",
            type: "fill",
            source: "protected",
            paint: { "fill-color": ["get", "fillColor"], "fill-opacity": ["get", "fillOpacity"] },
          });
          map.addLayer({
            id: "protected-outline",
            type: "line",
            source: "protected",
            paint: { "line-color": ["get", "outlineColor"], "line-opacity": 0.9, "line-width": 1.5 },
          });

          areas.forEach((area) => {
            const rings = areaRings(area).filter((ring) => ring.length >= 4);
            rings.forEach((ring) => ring.forEach((point) => bounds.extend(point)));
            const labelPoint = rings[0] && centerOf(rings[0]);
            if (labelPoint) {
              const marker = makeLabelMarker(
                area.overlaps ? "SLICK OVERLAP" : "PROTECTED AREA",
                area.overlaps ? "rose" : "amber",
              );
              marker.setLngLat(labelPoint).addTo(map);
              markersRef.current.push(marker);
            }
          });

          map.addSource("slick", {
            type: "geojson",
            data: {
              type: "FeatureCollection",
              features: slickPolygons.filter((ring) => ring.length >= 4).map((ring) => polygonFeature(ring, {})),
            },
          });
          map.addLayer({
            id: "slick-fill",
            type: "fill",
            source: "slick",
            paint: { "fill-color": "#080909", "fill-opacity": 0.88 },
          });
          map.addLayer({
            id: "slick-outline",
            type: "line",
            source: "slick",
            paint: { "line-color": "#f08d88", "line-opacity": 1, "line-width": 1.5 },
          });
          slickPolygons.forEach((ring) => {
            if (ring.length < 4) return;
            ring.forEach((point) => bounds.extend(point));
          });

          const shownHotspots = significantHotspots(fishingHotspots);
          if (shownHotspots.length > 0) {
            const maxHours = Math.max(...fishingHotspots.map((cell) => cell.hours));
            const heatImage = heatTexture(FISHING_HEAT_COLOR);
            map.addSource("fishing", {
              type: "geojson",
              data: {
                type: "FeatureCollection",
                features: shownHotspots.map((cell) => ({
                  type: "Feature",
                  properties: {
                    scale: 0.6 + (maxHours > 0 ? cell.hours / maxHours : 0) * 0.9,
                  },
                  geometry: { type: "Point", coordinates: [cell.lon, cell.lat] },
                })),
              },
            });
            if (!map.hasImage("heat")) map.addImage("heat", heatImage);
            map.addLayer({
              id: "fishing-heat",
              type: "symbol",
              source: "fishing",
              layout: {
                "icon-image": "heat",
                "icon-size": ["get", "scale"],
                "icon-allow-overlap": true,
              },
            });
            shownHotspots.forEach((cell) => {
              bounds.extend([cell.lon - FISHING_HEAT_RADIUS_DEG, cell.lat - FISHING_HEAT_RADIUS_DEG]);
              bounds.extend([cell.lon + FISHING_HEAT_RADIUS_DEG, cell.lat + FISHING_HEAT_RADIUS_DEG]);
            });
          }

          const focusMarker = makeFocusMarker();
          focusMarker.setLngLat(focus).addTo(map);
          markersRef.current.push(focusMarker);

          map.fitBounds(bounds, { padding: 72, maxZoom: 15, duration: 900 });

          if (!cancelled) setStatus("ready");
        });
      } catch (error) {
        console.error("Failed to initialize priority overlay", error);
        if (!cancelled) setStatus("error");
      }
    }

    // Below the fold: don't pay for a second WebGL context until it's near view.
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (!entry.isIntersecting) return;
        observer.disconnect();
        initialize();
      },
      { rootMargin: "400px" },
    );
    if (containerRef.current) observer.observe(containerRef.current);

    return () => {
      cancelled = true;
      observer.disconnect();
      markersRef.current.forEach((marker) => marker.remove());
      markersRef.current = [];
      mapRef.current?.remove();
      mapRef.current = null;
    };
  }, [areas, focus, slickPolygons, fishingHotspots]);

  const shownHotspotCount = significantHotspots(fishingHotspots).length;

  return (
    <div className="priority-map" aria-label="Ecological priority overlay map" role="img">
      <div className="priority-map-host" ref={containerRef} data-status={status} />
      {status !== "ready" && (
        <div className="priority-map-status">
          <span />{status === "loading" ? "LOADING PRIORITY OVERLAY" : "OVERLAY UNAVAILABLE"}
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
