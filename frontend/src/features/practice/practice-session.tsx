"use client";

import { Bean, Blend, Coffee, Droplets, Filter, Layers, Origami, Ruler, Scale, Square, Thermometer, Timer, CookingPot, Check, ChevronLeft, ChevronRight, CircleCheck, SquareCheck, Play } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { VoiceInput } from "../../components/voice-input";
import { Button } from "../../components/button";
import { BackLink } from "../../components/page-header";
import { Field } from "../../components/field";
import type { Workshop } from "../workshops/api";
import { request, type JournalDraft, type Practice, type PracticeDetail, type Transition, type WrapAction, type WrapDetail } from "../workshops/learning-client";
import { PracticeInspector } from "./practice-inspector";
import { PracticeTimer, usePracticeTimer } from "./practice-timer";
import { PracticeWrap } from "./practice-wrap";
import { Voice, type VoiceStatus } from "../voice/voice";

function EquipmentIcon({ item }: { item: string }) {
  const Icon = /grinder/i.test(item) ? Blend : /coffee/i.test(item) ? Bean :
    /water/i.test(item) ? Droplets : /filter|dripper/i.test(item) ? Filter :
    /mug/i.test(item) ? Coffee : /kettle/i.test(item) ? CookingPot :
    /scale/i.test(item) ? Scale : /timer/i.test(item) ? Timer :
    /thermometer/i.test(item) ? Thermometer : /paper/i.test(item) ? Origami :
    /folder/i.test(item) ? Ruler : /surface/i.test(item) ? Square : Layers;
  return <Icon aria-hidden="true" />;
}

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

  const activity = workshop.activities.find((item) => item.id === practice.activity_id);
  const defaultIndex = Math.max(0, Math.min(practice.completed_steps, practice.steps.length - 1));
  const visibleIndex = viewed ?? defaultIndex;
  const step = practice.steps[visibleIndex];
  const inProgress = practice.status === "active" || practice.status === "paused";
  const timer = usePracticeTimer(practice.id, inProgress);
  const preparing = practice.status === "preparing";
  const items = preparing && activity ? Array.from(new Set([...activity.materials, ...activity.equipment])) : [];
  const reflecting = finished && wrap?.wrap.stage === "reflection";
  const completed = wrap?.wrap.stage === "closed" || practice.status === "abandoned";
  const stageLabel = preparing ? "Preparation" : inProgress ? practice.status === "paused" ? "Paused" : "Guided practice"
    : completed ? "Session overview" : wrap?.wrap.stage === "journal" ? "Journal review"
    : wrap?.wrap.stage === "closure" ? "Closure" : "Reflection";
  const voiceLabel = preparing || inProgress ? "Start Guided Practice" : completed ? "Start voice review" : "Continue by voice";
  useEffect(() => { body.current?.scrollTo(0, 0); }, [endOpen, stageLabel, visibleIndex]);

  useEffect(() => {
    if (reflecting && body.current) body.current.scrollTop = body.current.scrollHeight;
  }, [reflecting, wrap?.wrap.responses.length]);

  function done() {
    if (!step || viewed !== null && visibleIndex !== defaultIndex) return;
    void run(async () => {
      updatePractice(await request<Practice>(`practices/${practice.id}/complete-step`, "POST", {
        step_id: step.id, version: practice.version,
      }));
    });
  }

  async function reloadForVoice() {
    const detail = await request<PracticeDetail>(`practices/${practice.id}`);
    const reviewing = detail.practice.status === "completed" || detail.practice.status === "partial";
    const review = reviewing ? await request<WrapDetail>(`practices/${practice.id}/reflection`) : null;
    updatePractice(detail.practice);
    setWrap(review);
    await timer.reload();
  }

  return (<>
    <Voice<Practice> availability={voice} workshopId={workshop.summary.id} practiceId={practice.id}
      planRevision={practice.plan_revision} step={inProgress ? step : undefined} startLabel={voiceLabel}
      observations={wrap?.observations}
      activeStepId={inProgress ? practice.steps[defaultIndex]?.id : undefined}
      stateVersion={practice.version} wrapVersion={wrap?.wrap.version} disconnect={disconnect} onPractice={updatePractice} onReconnect={reloadForVoice}
      timerRevision={timer.sample?.timer.revision} onTimer={timer.receive}
      onWrap={(value) => setWrap((current) => current && current.wrap.version > value.wrap.version ? current : value)}
      renderWorkspace={({ replyButton, voiceNotice, controls, visual, coach, transcript, status: voiceState }) => (
        <div className="practice-workspace" data-stage={inProgress ? "execution" : preparing ? "preparation" : "review"}>
          <header className="practice-header">
            <div className="practice-header-top">
              <BackLink href={`/workshops/${workshop.summary.id}?tab=practice`}>Practice sessions</BackLink>
              {(preparing || inProgress) && <Button type="button" variant="quiet" aria-expanded={endOpen}
                onClick={() => setEndOpen((value) => !value)}>End session</Button>}
            </div>
            <div className="practice-title-row">
              <div><p className="stage-label">{voiceState === "closing" ? "Closure" : stageLabel}</p><h1>{practice.title}</h1></div>
              {preparing && <Button className="ready-action" type="submit" form="practice-preparation"
                disabled={busy || voiceState === "closing"} aria-label="Ready to practice" title="Ready to practice">
                <Check aria-hidden="true" /><span>Ready</span>
              </Button>}
              {inProgress && <p className="step-count">Step {defaultIndex + 1} of {practice.steps.length}</p>}
            </div>
            {inProgress && <div className="step-progress" role="progressbar" aria-label="Steps completed"
              aria-valuemin={0} aria-valuemax={practice.steps.length} aria-valuenow={practice.completed_steps}>
              {practice.steps.map((item, index) => <span key={item.id}
                data-state={index < practice.completed_steps ? "done" : index === defaultIndex ? "current" : "pending"} />)}
            </div>}
          </header>

          <div className="practice-body" ref={body}>
            {!reflecting && status && <p role="status">{status}</p>}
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
            {preparing && <section className="practice-panel preparation-panel">
              <div className="section-heading">
                <h2>Get ready</h2>
                {items.length > 0 && <span className="ready-count" aria-live="polite">
                  {items.filter(item => practice.equipment_checked?.includes(item)).length} of {items.length} ready
                </span>}
              </div>
              <ul className="materials-list">{items.map(item =>
                <li key={item}><label>
                  <EquipmentIcon item={item} />
                  <span>{item}</span>
                  <input type="checkbox" disabled={busy} checked={practice.equipment_checked?.includes(item) ?? false}
                    onChange={event => checkEquipment(item, event.currentTarget.checked)} />
                </label></li>)}</ul>
              <details>
                <summary>Preparation notes</summary>
                <form id="practice-preparation" className="flow-form" onSubmit={prepare}>
                  <Field label="Materials or constraints"><input name="context" maxLength={500} defaultValue={practice.context} /></Field>
                </form>
              </details>
            </section>}
            {inProgress && step && <article className="practice-panel step-widget" key={step.id}>
              <div className="step-content">
                {visibleIndex !== defaultIndex && <p className="stage-label">Viewing step {visibleIndex + 1}</p>}
                <h2>{step.title}</h2>
              </div>
              <div className="step-checkpoints">
                {step.checkpoint && <aside className="sensory-check"><strong><CircleCheck aria-hidden="true" /> Look for</strong><p>{step.checkpoint}</p></aside>}
                {step.id === practice.coaching_step_id && <aside className="sensory-check">
                  <strong>Try this check</strong><p>{practice.focus}</p>
                </aside>}
                {step.adapted && <p className="source-label">Adapted during this session</p>}
                {visibleIndex !== defaultIndex && <Button type="button" onClick={() => setViewed(null)}>Return to current step</Button>}
              </div>
              {visual && <div className="step-visual">{visual}</div>}
              <section className="step-directions">
                <h3 className="stage-label">Step instructions</h3>
                <p className="step-instruction">{step.instruction}</p>
              </section>
            </article>}
            {voiceState === "closing" && <section className="practice-panel"><h2>Closing the session</h2><p>Your microphone is disconnected.</p></section>}
            {voiceState !== "closing" && !preparing && !inProgress && <PracticeWrap practice={practice} detail={wrap} busy={busy}
              starting={starting} onAction={wrapAction} onStart={() => onStart(practice.activity_id)} />}
            {!inProgress && transcript}
          </div>

          <footer className="practice-footer">
            {coach}
            {inProgress && step && <nav className="step-navigation" aria-label="Step navigation">
              <Button type="button" disabled={visibleIndex === 0} onClick={() => setViewed(visibleIndex - 1)}><ChevronLeft aria-hidden="true" /> Previous</Button>
              {practice.status === "paused" ? (
                <Button type="button" disabled={busy} onClick={() => transition(practice, "resume")}>
                  <Play aria-hidden="true" />Resume practice
                </Button>
              ) : (
                <Button type="button" className="step-done" disabled={busy || practice.status !== "active" || visibleIndex !== defaultIndex}
                  onClick={done}><SquareCheck aria-hidden="true" />Done with step</Button>
              )}
              <Button type="button" disabled={visibleIndex >= practice.steps.length - 1} onClick={() => setViewed(visibleIndex + 1)}>Next <ChevronRight aria-hidden="true" /></Button>
            </nav>}
            {inProgress && <PracticeTimer model={timer} />}
            {reflecting && status && <p role="status">{status}</p>}
            {reflecting && voiceState === "idle" ? (
              <form className="flow-form recall-composer reflection-composer" key={wrap.wrap.version}
                onSubmit={event => {
                  event.preventDefault();
                  const answer = String(new FormData(event.currentTarget).get("answer") ?? "").trim();
                  if (!busy && answer) wrapAction("answer", { answer });
                }}>
                {(voice.unavailable || voiceNotice) && <p className="source-label" role="status">{voice.unavailable || voiceNotice}</p>}
                <VoiceInput name="answer" aria-label="Your reflection" placeholder="Type your reply…" maxLength={1200}
                  readOnly={busy} busy={busy} voiceButton={!busy && replyButton} sendLabel="Send reflection" />
              </form>
            ) : (
              <div className="practice-voice-row">
                {(practice.status !== "abandoned" || voiceState !== "idle") && controls}
              </div>
            )}
          </footer>
        </div>
      )} />
    <PracticeInspector practice={practice} initialRevision={details.practice.plan_revision} initialHistory={details.plan_history}
      viewedStep={inProgress ? step : undefined} activeStep={inProgress ? practice.steps[defaultIndex] : undefined}
      detail={wrap} busy={busy} onSave={(draft) => wrapAction("save", { draft })} />
  </>  );
}
