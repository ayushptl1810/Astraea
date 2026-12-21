export type GeoPoint = [number, number];

export type GeoJSONGeometry =
  | { type: "Polygon"; coordinates: number[][][] }
  | { type: "MultiPolygon"; coordinates: number[][][][] };

export type PriorityArea = {
  name: string;
  osm_id?: string | null;
  protect_class?: string | null;
  overlaps: boolean;
  geometry: GeoJSONGeometry;
};

export type PipelinePriorityArea = {
  name: string;
  protectClass?: string | null;
  overlaps: boolean;
  polygons: GeoPoint[][];
};

export type FishingHotspot = {
  lat: number;
  lon: number;
  hours: number;
};

export type RealVessel = {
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

export type BackendSceneStatus = {
  sarProduct: string;
  aisArtifact: string | null;
  stage1Artifact: string | null;
  forecastArtifact: string | null;
  mode: string;
  boundary: string;
  sarProductAvailable: boolean;
  quicklookAvailable: boolean;
  aisAvailable: boolean;
  pipelineReady: boolean;
};

export type Ring = GeoPoint[];

/** Real pipeline outputs for a scene (null until a run is registered for it). */
export type PipelineSummary = {
  incidentId: string;
  detector: string | null;
  detectionStatus: string | null;
  candidatesConsidered: number;
  detection: { polygons: Ring[]; areaKm2: number; features: number };
  forecastMode: string | null;
  forecast: Array<{ hours: number; spreadKm2: number; contour50: Ring[]; contour90: Ring[] }>;
  priority: string | null;
  priorityDrivers: string[];
  priorityAreas: PipelinePriorityArea[];
  viableTactics: string[];
  topCandidates: Array<{ mmsi: number; name: string; posterior: number; label: string }>;
  nullPosterior: number | null;
  /** Oil from the source into the SAR slick: backtracked particles, 2 h frames up to 0 h. */
  hindcast: {
    method: string;
    reconnection: { median_gap_km: number; within_2km: number; within_5km: number; within_10km: number } | null;
    frames: Array<{ hours: number; points: GeoPoint[] }>;
  } | null;
};

/** `/incidents/{id}/tactics` artifact: sea state, viable response tactics, coordinating authority. */
export type Tactics = {
  conditions: { wind_speed_ms: number; wave_height_m: number; current_speed_ms: number } | null;
  tactics: Array<{ tactic: string; confidence: string; source: string }> | null;
  coordinating_authority: { region: string; headquarters: string } | null;
  cross_border: { country: string; authority: string; sacep_notification: boolean } | null;
};

export type IncidentScene = {
  id: string;
  name: string;
  region: string;
  source: string;
  sourceLabel: string;
  sourceUrl: string;
  sourceStatus: string;
  image: string;
  imageAlt: string;
  displayTime: string;
  eventTime: string;
  latitude: string;
  longitude: string;
  focus: GeoPoint;
  sourceArrivalHour: number;
  slickPath: GeoPoint[];
  slickAreaKm2: number;
  extentMetric: string;
  footprintLabel: string;
  productId: string;
  stage1Status: string;
  stage1Candidates: number;
  stage1Accepted: number;
  vesselCount: number;
  aisRecords: number;
  aisEvidenceLabel: string;
  selectedVessel: string;
  mmsi: string;
  imo: string;
  vesselType: string;
  lastPing: string;
  context: string;
  limitation: string;
  motionDisclosure: string;
  realAis?: boolean;
  finding?: {
    headline: string;
    cardLabel: string;
    cardName: string;
    cardMeta: string;
    cardFoot: string;
    releaseLabel: string;
    story: string;
  };
  vessels: RealVessel[];
  selectedVesselData: RealVessel;
  backend: BackendSceneStatus;
  pipeline: PipelineSummary | null;
};
