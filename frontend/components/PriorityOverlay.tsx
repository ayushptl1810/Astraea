"use client";

import { useEffect, useRef, useState } from "react";

import type { Entity, Viewer } from "cesium";
import "cesium/Build/Cesium/Widgets/widgets.css";

import type { GeoPoint, PriorityArea } from "@/utils/incidentTypes";

type PriorityOverlayProps = {
  areas: PriorityArea[];
  focus: GeoPoint;
  slickPolygons: GeoPoint[][];
};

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

export function PriorityOverlay({ areas, focus, slickPolygons }: PriorityOverlayProps) {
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
        });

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

    void initialize();

    return () => {
      cancelled = true;
      viewerRef.current?.destroy();
      viewerRef.current = null;
    };
  }, [areas, focus, slickPolygons]);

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
        <strong>{areas.length ? `${areas.length} BOUNDARIES` : "NO BOUNDARIES"}</strong>
      </div>
      <div className="priority-map-legend">
        <span><i className="priority-legend-swatch priority-legend-swatch--overlap" /> slick overlap</span>
        <span><i className="priority-legend-swatch priority-legend-swatch--area" /> protected area</span>
        <span><i className="priority-legend-swatch priority-legend-swatch--slick" /> detected slick</span>
      </div>
      <small className="priority-map-attribution">Esri World Imagery · OpenStreetMap boundary data · incident focus in lime</small>
    </div>
  );
}
