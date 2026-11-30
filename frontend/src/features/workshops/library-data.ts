import "server-only";

import { cookies } from "next/headers";
import { getWorkshop, listWorkshops } from "./api";
import type { Journal, Overview, Practice, PracticeDetail } from "./learning-client";
import type { WorkshopCard } from "./workshop-list";

export async function getWorkshopCards(): Promise<WorkshopCard[] | null> {
  const workshops = await listWorkshops().catch(() => null);
  if (!workshops) return null;
  return Promise.all(workshops.map(async (workshop) => {
    const detail = await getWorkshop(workshop.id).catch(() => null);
    return { ...workshop, activityCount: detail?.activities.length };
  }));
}

type HistoryEntry = { workshop: WorkshopCard; practice: Practice };
export type SavedReflection = HistoryEntry & { journal: Journal };

export async function getHomeHistory(workshops: WorkshopCard[]) {
  const token = (await cookies()).get("afterclass_learner")?.value;
  const reflections: SavedReflection[] = [];
  if (!token || !/^[a-zA-Z0-9_-]{43}$/.test(token) || !workshops.length) {
    return { continuation: undefined, reflections };
  }

  async function read<T>(path: string): Promise<T | null> {
    try {
      const origin = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";
      const response = await fetch(new URL(`/api/v1/learning/${path}`, origin), {
        headers: { cookie: `afterclass_learner=${token}` },
        cache: "no-store",
        signal: AbortSignal.timeout(2500),
      });
      return response.ok ? response.json() : null;
    } catch {
      return null;
    }
  }

  const history = await Promise.all(workshops.map(async (workshop) => ({
    workshop, practices: (await read<Overview>(`workshops/${encodeURIComponent(workshop.id)}`))?.practices ?? [],
  })));
  const candidates = history.flatMap(({ workshop, practices }) => practices.map((practice) => ({ workshop, practice })));
  const continuation = (["active", "paused", "preparing"] as const)
    .map((status) => candidates.find(({ practice }) => practice.status === status)).find(Boolean);

  const recent = await Promise.all(history.map(async ({ workshop, practices }) => {
    const finished = practices.filter(({ status }) => status === "completed" || status === "partial");
    for (let offset = 0; offset < finished.length; offset += 4) {
      const group = finished.slice(offset, offset + 4);
      const details = await Promise.all(group.map((practice) => read<PracticeDetail>(`practices/${encodeURIComponent(practice.id)}`)));
      for (const [index, detail] of details.entries()) {
        if (detail?.journal) return { workshop, practice: group[index], journal: detail.journal };
      }
    }
    return null;
  }));
  for (const entry of recent) if (entry) reflections.push(entry);

  const lastAttempt = candidates.find(({ practice }) => practice.status === "completed" || practice.status === "partial");
  return { continuation: continuation ?? reflections[0] ?? lastAttempt, reflections };
}
