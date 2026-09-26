import type { IncidentScene } from "@/utils/incidentTypes";

const DEFAULT_BACKEND_URL = "http://localhost:8000";

export const DEFAULT_DEMO_SCENE_ID = "ULYSSE-CSL-VIRGINIA-2018-10-07";

export function backendUrl() {
  return (process.env.NEXT_PUBLIC_BACKEND_URL ?? DEFAULT_BACKEND_URL).replace(/\/$/, "");
}

type DemoSceneResponse = {
  scenes: IncidentScene[];
};

export function apiHeaders(): HeadersInit | undefined {
  return process.env.NEXT_PUBLIC_BACKEND_API_KEY
    ? { "X-API-Key": process.env.NEXT_PUBLIC_BACKEND_API_KEY }
    : undefined;
}

async function get(path: string, signal?: AbortSignal): Promise<Response> {
  const response = await fetch(`${backendUrl()}${path}`, { cache: "no-store", headers: apiHeaders(), signal });
  if (!response.ok) throw new Error(`${path} returned ${response.status}`);
  return response;
}

/** One of an incident's stored pipeline artifacts (evidence, priority, tactics, ...). */
export async function fetchIncidentJson<T>(incidentId: string, artifact: string, signal?: AbortSignal): Promise<T> {
  return (await get(`/api/v1/incidents/${incidentId}/${artifact}`, signal)).json() as Promise<T>;
}

export async function fetchIncidentText(incidentId: string, artifact: string, signal?: AbortSignal): Promise<string> {
  return (await get(`/api/v1/incidents/${incidentId}/${artifact}`, signal)).text();
}

export async function fetchIncidentPdf(incidentId: string, signal?: AbortSignal): Promise<Blob> {
  return (await get(`/api/v1/incidents/${incidentId}/evidence/pdf`, signal)).blob();
}

export async function fetchRepeatOffenders<T>(signal?: AbortSignal): Promise<T[]> {
  const payload = (await (await get("/api/v1/tracking/repeat-offenders", signal)).json()) as { repeat_offenders: T[] };
  return payload.repeat_offenders;
}

export async function fetchDemoScenes(signal?: AbortSignal): Promise<IncidentScene[]> {
  const response = await fetch(`${backendUrl()}/api/v1/demo-scenes`, {
    cache: "no-store",
    headers: apiHeaders(),
    signal,
  });

  if (!response.ok) {
    throw new Error(`Backend scene catalog returned ${response.status}`);
  }

  const payload = (await response.json()) as DemoSceneResponse;
  if (!Array.isArray(payload.scenes) || payload.scenes.length === 0) {
    throw new Error("Backend scene catalog is empty");
  }

  return payload.scenes.map((scene) => ({
    ...scene,
    image: `${backendUrl()}${scene.image}`,
  }));
}
