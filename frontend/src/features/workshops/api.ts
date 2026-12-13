import "server-only";

export type TimerPreset = { id: string; label: string; duration_seconds: number };

export type WorkshopSummary = {
  id: string;
  title: string;
  description: string;
  craft: string;
  instructor_name: string;
  held_on?: string | null;
  instructor_avatar?: string | null;
  illustrative: boolean;
  activity_count?: number | null;
};

export type Workshop = {
  summary: WorkshopSummary;
  objectives: string[];
  activities: {
    id: string;
    title: string;
    description: string;
    materials: string[];
    equipment: string[];
    steps: { id: string; title: string; instruction: string; checkpoint: string | null; adapted?: boolean;
      timer_presets?: TimerPreset[] }[];
  }[];
  sources: { id: string; title: string; attribution: string; resource_url: string | null }[];
  knowledge: { id: string; source_id: string; text: string; locator: string | null }[];
};

async function catalogueRequest(path = "") {
  const origin = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";
  return fetch(new URL(`/api/v1/workshops${path}`, origin), {
    cache: "no-store",
    signal: AbortSignal.timeout(3500),
  });
}

export async function listWorkshops(): Promise<WorkshopSummary[]> {
  const response = await catalogueRequest();
  if (!response.ok) throw new Error("Workshop catalogue unavailable");
  return response.json();
}

export async function getWorkshop(id: string): Promise<Workshop | null> {
  const response = await catalogueRequest(`/${encodeURIComponent(id)}`);
  if (response.status === 404) return null;
  if (!response.ok) throw new Error("Workshop unavailable");
  return response.json();
}

export async function getVoiceStatus() {
  const origin = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";
  const fallback = { pipeline: "off", unavailable: "Voice is temporarily unavailable.", inspect: false };
  try {
    const response = await fetch(new URL("/api/v1/voice/status", origin), {
      cache: "no-store", signal: AbortSignal.timeout(2000),
    });
    return response.ok ? await response.json() : fallback;
  } catch {
    return fallback;
  }
}
