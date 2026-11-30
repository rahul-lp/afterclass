import type { Workshop } from "./api";
import type { Citation } from "./source-evidence";

export type PracticeStatus = "preparing" | "active" | "paused" | "completed" | "partial" | "abandoned";
export type Transition = "pause" | "resume" | "finish-early" | "abandon";

export const statusLabel: Record<PracticeStatus, string> = {
  preparing: "Preparing", active: "In progress", paused: "Paused", completed: "Completed",
  partial: "Finished early", abandoned: "Abandoned",
};

export type Practice = {
  id: string;
  workshop_id: string;
  activity_id: string;
  title: string;
  steps: Workshop["activities"][number]["steps"];
  context: string;
  equipment_checked: string[] | null;
  focus: string;
  prior_journal_id: string | null;
  coaching_step_id: string | null;
  status: PracticeStatus;
  completed_steps: number;
  version: number;
  plan_revision: number;
  outcome_note: string;
};
export type PlanRevision = { revision: number; steps: Practice["steps"]; completed_steps: number; superseded_reason: string };

export type Journal = { reflection: string; improvement_focus: string; summary?: JournalDraft | null };
export type Exchange = {
  id: string;
  parent_id: string | null;
  question: string;
  citation: Citation | null;
  answer?: { text: string; supplementary: string; citations: Citation[] } | null;
};
export type Overview = { recall: Exchange[]; practices: Practice[] };

export async function request<T>(path: string, method = "GET", body?: object): Promise<T> {
  const response = await fetch(`/api/learning/${path}`, {
    method,
    headers: body ? { "content-type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
    cache: "no-store",
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(typeof error.detail === "string" ? error.detail : "The request failed. Try again.");
  }
  return response.status === 204 ? undefined as T : response.json();
}

export type PracticeDetail = { practice: Practice; journal: Journal | null; plan_history: PlanRevision[] };

export type JournalDraft = {
  went_well: string;
  difficulty: string;
  discovery: string;
  improvement_focus: string;
  experiment: string;
};
export type WrapState = {
  stage: "reflection" | "journal" | "closure" | "closed";
  question: string;
  responses: { question: string; answer: string }[];
  draft: JournalDraft | null;
  version: number;
  resume_stage: "reflection" | "journal" | null;
};
export type WrapDetail = { wrap: WrapState; journal: Journal | null; observations: { step_id: string | null; text: string }[] };
export type WrapAction = "answer" | "draft" | "edit" | "skip" | "postpone" | "resume" | "save" | "discard" | "close";

export function sessionLink(workshopId: string, practiceId: string) {
  return `/workshops/${workshopId}?tab=practice&session=${encodeURIComponent(practiceId)}`;
}
