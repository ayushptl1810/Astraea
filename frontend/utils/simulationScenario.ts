import pipelinePayload from "@/data/synthetic-twin.json";

export type GeoPoint = [number, number];

export type SimulationVessel = {
  id: string;
  mmsi: string;
  imo: string;
  type: string;
  selected?: boolean;
  posterior: number;
  label: string;
  releasePoint: GeoPoint;
  releaseWindow: string[] | null;
  path: GeoPoint[];
};

type PipelineVessel = {
  id: string;
  mmsi: string;
  imo: string;
  type: string;
  selected?: boolean;
  posterior: number;
  label: string;
  releasePoint: number[];
  releaseWindow: string[] | null;
  path: number[][];
};

function point(value: number[]): GeoPoint {
  return [Number(value[0]), Number(value[1])];
}

export const SIMULATION_SCENARIO = {
  id: pipelinePayload.scenario.id,
  region: pipelinePayload.scenario.region,
  source: pipelinePayload.scenario.source,
  detectionTime: pipelinePayload.scenario.detectionTime,
  displayTime: pipelinePayload.scenario.displayTime,
  shortTime: pipelinePayload.scenario.shortTime,
  latitude: pipelinePayload.scenario.latitude,
  longitude: pipelinePayload.scenario.longitude,
  detectionCentroid: point(pipelinePayload.scenario.detectionCentroid),
  footprintKm2: pipelinePayload.scenario.footprintKm2,
} as const;

export const DETECTION: GeoPoint = SIMULATION_SCENARIO.detectionCentroid;

export const forecastHorizons = pipelinePayload.forecast.horizons.map((horizon) => ({
  hours: horizon.hours,
  centroid: point(horizon.centroid),
  spreadKm2: horizon.spreadKm2,
  beachedFraction: horizon.beachedFraction,
}));

export const forecastPath: GeoPoint[] = pipelinePayload.forecast.path.map(point);
export const finalForecastPosition = forecastPath[forecastPath.length - 1] ?? DETECTION;
export const responseZone: GeoPoint[][] = pipelinePayload.forecast.responseZones.map((ring) => ring.map(point));

export const simulationVessels: SimulationVessel[] = (pipelinePayload.vessels as PipelineVessel[]).map((vessel) => ({
  id: vessel.id,
  mmsi: vessel.mmsi,
  imo: vessel.imo,
  type: vessel.type,
  selected: vessel.selected,
  posterior: vessel.posterior,
  label: vessel.label,
  releasePoint: point(vessel.releasePoint),
  releaseWindow: vessel.releaseWindow,
  path: vessel.path.map(point),
}));

export const selectedVessel = simulationVessels.find((vessel) => vessel.selected) ?? simulationVessels[0];
export const simulationTimelinePath: GeoPoint[] = [
  selectedVessel?.releasePoint ?? DETECTION,
  DETECTION,
  forecastHorizons[0]?.centroid ?? DETECTION,
];

export const PIPELINE_OUTPUT = pipelinePayload.pipeline;
export const ATTRIBUTION_OUTPUT = pipelinePayload.attribution;

export function forecastSpreadAt(hours: number) {
  if (hours <= 0) return SIMULATION_SCENARIO.footprintKm2;
  const previous = forecastHorizons[0];
  const next = forecastHorizons[1] ?? previous;
  if (!previous) return SIMULATION_SCENARIO.footprintKm2;
  if (hours <= previous.hours) {
    const progress = hours / previous.hours;
    return SIMULATION_SCENARIO.footprintKm2 + (previous.spreadKm2 - SIMULATION_SCENARIO.footprintKm2) * progress;
  }
  const progress = Math.min(1, (hours - previous.hours) / Math.max(1, next.hours - previous.hours));
  return previous.spreadKm2 + (next.spreadKm2 - previous.spreadKm2) * progress;
}

export function simulationSpreadAt(hours: number) {
  if (hours >= 0) return forecastSpreadAt(hours);
  const progress = Math.min(1, Math.max(0, (hours + 24) / 24));
  return SIMULATION_SCENARIO.footprintKm2 * (0.86 + progress * 0.14);
}
