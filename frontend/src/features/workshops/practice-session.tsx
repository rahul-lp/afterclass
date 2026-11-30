"use client";

import { Check, ChevronLeft, ChevronRight, CircleCheck, Pause, Play } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Button } from "../../components/button";
import { BackLink } from "../../components/page-header";
import { Field } from "../../components/field";
import type { Workshop } from "./api";
import { request, type JournalDraft, type Practice, type PracticeDetail, type Transition, type WrapAction, type WrapDetail } from "./learning-client";
import { PracticeWrap } from "./practice-wrap";
import { Voice, type VoiceStatus } from "./voice";

export function PracticeSession({ details, workshop, voice, starting, onChange, onStart }: {
  details: PracticeDetail;
  workshop: Workshop;
  voice: VoiceStatus;
  starting: boolean;
  onChange: (practice: Practice) => void;
  onStart: (activity: string) => void;
}) {
  const [practice, setPractice] = useState(details.practice);
  const [wrap, setWrap] = useState<WrapDetail | null>(null);
  const [disconnect, setDisconnect] = useState(0);
  const [endOpen, setEndOpen] = useState(false);
  const [status, setStatus] = useState("");
  const body = useRef<HTMLDivElement>(null);
  const finished = practice.status === "completed" || practice.status === "partial";
  useEffect(() => {
    if (!finished) return;
    let active = true;
    request<WrapDetail>(`practices/${practice.id}/reflection`)
      .then((value) => { if (active) setWrap((current) => current && current.wrap.version > value.wrap.version ? current : value); })
      .catch((error: Error) => { if (active) setStatus(error.message); });
    return () => { active = false; };
  }, [finished, practice.id]);
  const [revisions, setRevisions] = useState(details.plan_history);
  const [viewed, setViewed] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);

  async function run(operation: () => Promise<void>) {
    setBusy(true);
    setStatus("");
    try {
      await operation();
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  function updatePractice(updated: Practice) {
    if (updated.version < practice.version) return;
    setPractice(updated);
    onChange(updated);
    setViewed(null);
  }

  function checkEquipment(item: string, checked: boolean) {
    const selected = new Set(practice.equipment_checked ?? []);
    if (checked) selected.add(item);
    else selected.delete(item);
    void run(async () => {
      updatePractice(await request<Practice>(`practices/${practice.id}/equipment`, "PUT", {
        selected: [...selected], version: practice.version,
      }));
    });
  }

  function prepare(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(event.currentTarget));
    void run(async () => {
      updatePractice(await request<Practice>(`practices/${practice.id}/prepare`, "POST", { ...values, version: practice.version }));
    });
  }

  function wrapAction(action: WrapAction, data?: { answer?: string; draft?: JournalDraft }) {
    if (!wrap) return;
    void run(async () => {
      const updated = await request<WrapDetail>(`practices/${practice.id}/reflection`, "POST",
        { action, version: wrap.wrap.version, ...data });
      setWrap(updated);
      if (action === "close") setDisconnect((value) => value + 1);
    });
  }

  function transition(current: Practice, action: Transition, note = "") {
    void run(async () => {
      updatePractice(await request<Practice>(`practices/${current.id}/transition`, "POST", {
        version: current.version, action, note,
      }));
    });
  }

  function revise(event: FormEvent<HTMLFormElement>, current: Practice, index: number) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    const pendingSteps = current.steps.slice(current.completed_steps).map((item, offset) => ({
      id: item.id,
      title: offset + current.completed_steps === index ? values.get("title") : item.title,
      instruction: offset + current.completed_steps === index ? values.get("instruction") : item.instruction,
      checkpoint: offset + current.completed_steps === index ? values.get("checkpoint") || null : item.checkpoint,
    }));
    void run(async () => {
      const updated = await request<Practice>(`practices/${current.id}/revise-plan`, "POST", {
        version: current.version, pending_steps: pendingSteps, reason: values.get("reason"),
      });
      updatePractice(updated);
      setRevisions((history) => [{
        revision: current.plan_revision, steps: current.steps, completed_steps: current.completed_steps,
        superseded_reason: String(values.get("reason")),
      }, ...history]);
      setStatus("Plan revised.");
    });
  }

  const activity = workshop.activities.find((item) => item.id === practice.activity_id);
  const defaultIndex = Math.max(0, Math.min(practice.completed_steps, practice.steps.length - 1));
  const visibleIndex = viewed ?? defaultIndex;
  const step = practice.steps[visibleIndex];
  const inProgress = practice.status === "active" || practice.status === "paused";
  const preparing = practice.status === "preparing";
  const completed = wrap?.wrap.stage === "closed" || practice.status === "abandoned";
  const stageLabel = preparing ? "Preparation" : inProgress ? practice.status === "paused" ? "Paused" : "Guided practice"
    : completed ? "Session overview" : wrap?.wrap.stage === "journal" ? "Journal review"
    : wrap?.wrap.stage === "closure" ? "Closure" : "Reflection";
  const voiceLabel = preparing ? "Start guided voice"
    : inProgress ? "Start voice" : completed ? "Start voice review" : "Continue by voice";
  useEffect(() => { body.current?.scrollTo(0, 0); }, [endOpen, stageLabel, visibleIndex]);

  function done() {
    if (!step || viewed !== null && visibleIndex !== defaultIndex) return;
    void run(async () => {
      updatePractice(await request<Practice>(`practices/${practice.id}/complete-step`, "POST", {
        step_id: step.id, version: practice.version,
      }));
    });
  }

  return (
    <Voice<Practice> availability={voice} workshopId={workshop.summary.id} practiceId={practice.id}
      planRevision={practice.plan_revision} step={inProgress ? step : undefined} startLabel={voiceLabel}
      observations={wrap?.observations}
      activeStepId={inProgress ? practice.steps[defaultIndex]?.id : undefined}
      stateVersion={practice.version} wrapVersion={wrap?.wrap.version} disconnect={disconnect} onPractice={updatePractice}
      onWrap={(value) => setWrap((current) => current && current.wrap.version > value.wrap.version ? current : value)}
      renderWorkspace={({ controls, visual, coach, transcript, status: voiceState }) => (
        <div className="practice-workspace" data-stage={inProgress ? "execution" : preparing ? "preparation" : "review"}>
          <header className="practice-header">
            <div className="practice-header-top">
              <BackLink href={`/workshops/${workshop.summary.id}?tab=practice`}>Practice sessions</BackLink>
              {(preparing || inProgress) && <Button type="button" variant="quiet" aria-expanded={endOpen}
                onClick={() => setEndOpen((value) => !value)}>End session</Button>}
            </div>
            <div className="practice-title-row">
              <div><p className="stage-label">{voiceState === "closing" ? "Closure" : stageLabel}</p><h1>{practice.title}</h1></div>
              {inProgress && <p className="step-count">Step {defaultIndex + 1} of {practice.steps.length}</p>}
            </div>
            {inProgress && <div className="step-progress" role="progressbar" aria-label="Steps completed"
              aria-valuemin={0} aria-valuemax={practice.steps.length} aria-valuenow={practice.completed_steps}>
              {practice.steps.map((item, index) => <span key={item.id}
                data-state={index < practice.completed_steps ? "done" : index === defaultIndex ? "current" : "pending"} />)}
            </div>}
          </header>

          <div className="practice-body" ref={body}>
            {status && <p role="status">{status}</p>}
            {endOpen && (preparing || inProgress) && <section className="practice-panel">
              <h2>End this attempt?</h2><p>Finish early to keep your progress and reflect, or disconnect voice and continue later.</p>
              <div className="flow-actions">
                {inProgress && <Button variant="primary" disabled={busy} onClick={() => {
                  transition(practice, "finish-early"); setEndOpen(false);
                }}>Finish early</Button>}
                <Button disabled={busy} onClick={() => { setDisconnect((value) => value + 1); setEndOpen(false); }}>Disconnect voice</Button>
                <Button variant="quiet" disabled={busy} onClick={() => {
                  transition(practice, "abandon"); setDisconnect((value) => value + 1); setEndOpen(false);
                }}>Abandon attempt</Button>
              </div>
            </section>}
            {preparing && <section className="practice-panel">
              <h2>Get ready</h2>
              {activity && <ul className="materials-list">{Array.from(new Set([...activity.materials, ...activity.equipment])).map((item) =>
                <li key={item}><label><input type="checkbox" disabled={busy}
                  checked={practice.equipment_checked?.includes(item) ?? false}
                  onChange={(event) => checkEquipment(item, event.currentTarget.checked)} /> {item}</label></li>)}</ul>}
              {practice.focus && <aside className="sensory-check"><strong>Focus from last time</strong><p>{practice.focus}</p>
                <p className="source-label">Keep it, change it, or clear it in Preparation notes.</p></aside>}
              <details>
                <summary>Preparation notes</summary>
                <form id="practice-preparation" className="flow-form" onSubmit={prepare}>
                  <Field label="Materials or constraints"><input name="context" maxLength={500} defaultValue={practice.context} /></Field>
                  <Field label="Focus for this attempt"><input name="focus" maxLength={500} defaultValue={practice.focus} /></Field>
                </form>
              </details>
              <Button type="submit" form="practice-preparation" disabled={busy}>Ready to practise</Button>
            </section>}
            {inProgress && step && <article className="practice-panel step-widget" key={step.id}>
              <div className="step-content">
                {visibleIndex !== defaultIndex && <p className="stage-label">Viewing step {visibleIndex + 1}</p>}
                <h2>{step.title}</h2>
                <p className="step-instruction">{step.instruction}</p>
              </div>
              {visual && <div className="step-visual">{visual}</div>}
              <div className="step-checkpoints">
                {step.checkpoint && <aside className="sensory-check"><strong><CircleCheck aria-hidden="true" /> Look for</strong><p>{step.checkpoint}</p></aside>}
                {step.id === practice.coaching_step_id && <aside className="sensory-check">
                  <strong>Try this check</strong><p>{practice.focus}</p>
                  <p>Before moving on, check what changed. Keep the rest of your setup the same where possible.</p>
                </aside>}
                {step.adapted && <p className="source-label">Adapted during this session</p>}
                {visibleIndex !== defaultIndex && <Button type="button" onClick={() => setViewed(null)}>Return to current step</Button>}
              </div>
            </article>}
            {inProgress && step && visibleIndex >= practice.completed_steps && <details className="practice-secondary" key={`${practice.plan_revision}:${step.id}`}>
              <summary>Revise this step</summary>
              <form className="flow-form" onSubmit={(event) => revise(event, practice, visibleIndex)}>
                <Field label="Title"><input name="title" defaultValue={step.title} required maxLength={500} /></Field>
                <Field label="Instruction"><textarea name="instruction" defaultValue={step.instruction} required maxLength={2000} /></Field>
                <Field label="What to look for"><input name="checkpoint" defaultValue={step.checkpoint ?? ""} maxLength={500} /></Field>
                <Field label="Why change it?"><input name="reason" required maxLength={500} /></Field>
                <Button disabled={busy}>Save revision</Button>
              </form>
            </details>}
            {revisions.length > 0 && <details className="practice-secondary">
              <summary>Earlier plans</summary>
              <ul className="recall-list">{revisions.map((revision) => <li key={revision.revision}>
                <strong>Revision {revision.revision}</strong><p>{revision.superseded_reason}</p>
                <ol>{revision.steps.map((item) => <li key={item.id}>{item.title}</li>)}</ol>
              </li>)}</ul>
            </details>}
            {voiceState === "closing" && <section className="practice-panel"><h2>Closing the session</h2><p>Your microphone is disconnected.</p></section>}
            {voiceState !== "closing" && !preparing && !inProgress && <PracticeWrap practice={practice} detail={wrap} busy={busy}
              starting={starting} onAction={wrapAction} onStart={() => onStart(practice.activity_id)} />}
            {transcript}
          </div>

          <footer className="practice-footer">
            {coach}
            {inProgress && step && <nav className="step-navigation" aria-label="Step navigation">
              <Button type="button" disabled={visibleIndex === 0} onClick={() => setViewed(visibleIndex - 1)}><ChevronLeft aria-hidden="true" /> Previous</Button>
              <Button type="button" variant="primary" disabled={busy || practice.status !== "active" || visibleIndex !== defaultIndex}
                onClick={done}>Done with step <Check aria-hidden="true" /></Button>
              <Button type="button" disabled={visibleIndex >= practice.steps.length - 1} onClick={() => setViewed(visibleIndex + 1)}>Next <ChevronRight aria-hidden="true" /></Button>
            </nav>}
            <div className="practice-voice-row">
              {inProgress && <Button type="button" className="practice-pause" title={practice.status === "paused" ? "Resume practice" : "Pause practice"}
                aria-label={practice.status === "paused" ? "Resume practice" : "Pause practice"} disabled={busy}
                onClick={() => transition(practice, practice.status === "paused" ? "resume" : "pause")}>
                {practice.status === "paused" ? <Play aria-hidden="true" /> : <Pause aria-hidden="true" />}
                <span>{practice.status === "paused" ? "Resume" : "Pause"}</span>
              </Button>}
              {(practice.status !== "abandoned" || voiceState !== "idle") && controls}
            </div>
          </footer>
        </div>
      )} />
  );
}
