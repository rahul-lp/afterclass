import { useEffect, useRef, useState } from "react";

export type Visual = { step_id: string; plan_revision: number; svg: string; alt: string };
type Status = "idle" | "pending" | "ready" | "disabled" | "unavailable" | "stale";
type DiagramState = { status: Status; visual?: Visual };

export function useStepDiagram(practiceId?: string, stepId?: string, revision?: number, activeStepId?: string) {
  const key = stepId && `${revision}:${stepId}`;
  const [states, setStates] = useState<Record<string, DiagramState>>({});
  const [retryCount, setRetryCount] = useState(0);
  const retryKey = useRef<string>(undefined);

  useEffect(() => {
    if (!practiceId || !stepId || revision == null || !key) return;
    const requestKey = key;
    const controller = new AbortController();
    const query = new URLSearchParams({ step: stepId, revision: String(revision), state: "true" });
    if (retryKey.current === requestKey) {
      retryKey.current = undefined;
      query.set("retry", "true");
    }
    const url = `/api/learning/practices/${practiceId}/visual?${query}`;
    const deadline = Date.now() + 90000;
    let timer: ReturnType<typeof setTimeout>;
    let delay = 450;
    let rescheduled = false;

    async function check(method: "POST" | "GET") {
      try {
        const response = await fetch(url, {
          method, cache: "no-store", signal: controller.signal,
          ...(method === "POST" ? { headers: { "content-type": "application/json" }, body: "{}" } : {}),
        });
        if (!response.ok) throw new Error("Diagram request failed");
        const state: DiagramState = await response.json();
        if (controller.signal.aborted) return;
        if (state.status === "idle" && !rescheduled) {
          rescheduled = true;
          void check("POST");
          return;
        }
        const waiting = (state.status === "pending" || state.status === "idle") && Date.now() < deadline;
        setStates((items) => {
          if (items[requestKey]?.status === "ready" && state.status !== "ready") return items;
          return { ...items, [requestKey]: !waiting && ["pending", "idle"].includes(state.status)
            ? { status: "unavailable" } : state };
        });
        if (waiting) {
          timer = setTimeout(() => void check("GET"), delay);
          delay = Math.min(1800, delay * 1.5);
        }
      } catch {
        if (!controller.signal.aborted) {
          setStates((items) => items[requestKey]?.status === "ready"
            ? items : { ...items, [requestKey]: { status: "unavailable" } });
        }
      }
    }

    void check("POST");
    return () => { controller.abort(); clearTimeout(timer); };
  }, [practiceId, stepId, revision, activeStepId, key, retryCount]);

  function receive(visual: Visual) {
    setStates((items) => ({ ...items, [`${visual.plan_revision}:${visual.step_id}`]: { status: "ready", visual } }));
  }

  return {
    state: key ? states[key] : undefined,
    receive,
    retry: () => {
      if (!key) return;
      setStates((items) => ({ ...items, [key]: { status: "pending" } }));
      retryKey.current = key;
      setRetryCount((count) => count + 1);
    },
  };
}
