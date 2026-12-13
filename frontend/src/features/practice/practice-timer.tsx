"use client";

import { Timer } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Button } from "../../components/button";
import { request } from "../workshops/learning-client";

export type TimerSnapshot = {
  run_id: string | null;
  revision: number;
  label: string | null;
  status: "idle" | "running" | "paused" | "expired" | "stopped";
  remaining_ms: number;
  sampled_at_ms: number;
};
type TimerAction = "pause" | "resume" | "stop";
type Sample = { timer: TimerSnapshot; received: number };

export function usePracticeTimer(practiceId: string, enabled: boolean) {
  const [sample, setSample] = useState<Sample>();
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const path = `practices/${practiceId}/timer`;
  const receive = useCallback((timer: TimerSnapshot) => {
    const received = performance.now();
    setSample((latest) => {
      if (latest && (latest.timer.revision > timer.revision ||
          (latest.timer.revision === timer.revision && latest.timer.sampled_at_ms > timer.sampled_at_ms))) return latest;
      return { timer, received };
    });
  }, []);
  const reload = useCallback(() => request<TimerSnapshot>(path).then(receive), [path, receive]);

  useEffect(() => {
    if (!enabled) return;
    let active = true;
    request<TimerSnapshot>(path).then((timer) => { if (active) receive(timer); })
      .catch(() => { if (active) setNotice("Could not load the timer."); });
    return () => { active = false; };
  }, [enabled, path, receive]);

  async function control(action: TimerAction) {
    if (!sample || busy) return;
    setBusy(true);
    setNotice("");
    try {
      const { timer } = await request<{ timer: TimerSnapshot }>(path, "POST", {
        action, revision: sample.timer.revision,
        preset_id: null, duration_seconds: null, label: null,
      });
      receive(timer);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Could not update the timer.");
      await reload().catch(() => {});
    } finally {
      setBusy(false);
    }
  }

  return { sample, receive, reload, control, busy, notice };
}

export function PracticeTimer({ model }: {
  model: ReturnType<typeof usePracticeTimer>;
}) {
  const { sample, control, busy, notice } = model;
  const [clock, setClock] = useState(0);
  const running = sample?.timer.status === "running";
  useEffect(() => {
    if (!running || !sample) return;
    const tick = window.setInterval(() => {
      const now = performance.now();
      setClock(now);
      if (now >= sample.received + sample.timer.remaining_ms) window.clearInterval(tick);
    }, 200);
    return () => window.clearInterval(tick);
  }, [running, sample]);
  const remaining = sample
    ? Math.max(0, sample.timer.remaining_ms - (running ? Math.max(0, clock - sample.received) : 0))
    : 0;
  const seconds = Math.ceil(remaining / 1000);
  const paused = sample?.timer.status === "paused";
  const active = (running && remaining > 0) || paused;
  const expired = sample?.timer.status === "expired" || running && remaining === 0;
  const display = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;

  if (!active && !expired && !notice) return null;

  return <section className="practice-timer" aria-label="Practice timer">
    {active ? <>
      <div className="practice-timer-reading">
        <Timer aria-hidden="true" />
        <span>{sample?.timer.label}{paused && " · Paused"}</span>
        <output role="timer" aria-live="off">{display}</output>
      </div>
      <div className="practice-timer-actions">
        <Button type="button" disabled={busy} onClick={() => void control(paused ? "resume" : "pause")}>
          {paused ? "Resume timer" : "Pause timer"}
        </Button>
        <Button type="button" variant="quiet" disabled={busy} onClick={() => void control("stop")}>Stop timer</Button>
      </div>
    </> : expired && <span role="status">Time’s up</span>}
    {notice && <p role="status" className="practice-timer-notice">{notice}</p>}
  </section>;
}
