"use client";

import Link from "next/link";
import { Button } from "../../components/button";
import { Field } from "../../components/field";
import type { JournalDraft, Practice, WrapAction, WrapDetail } from "./learning-client";

const sections: [keyof JournalDraft, string][] = [
  ["went_well", "What went well"], ["difficulty", "Difficulties"], ["discovery", "Discoveries"],
  ["improvement_focus", "Next improvement focus"], ["experiment", "Experiment to try"],
];

export function PracticeWrap({ practice, detail, busy, starting, onAction, onStart }: {
  practice: Practice;
  detail: WrapDetail | null;
  busy: boolean;
  starting: boolean;
  onAction: (action: WrapAction, data?: { answer?: string; draft?: JournalDraft }) => void;
  onStart: () => void;
}) {
  if (practice.status === "abandoned") {
    return <section className="practice-panel"><h2>Attempt abandoned</h2>
      <p>{practice.completed_steps} of {practice.steps.length} steps completed.</p>
      <Button variant="primary" disabled={starting} onClick={onStart}>Practise again</Button>
    </section>;
  }
  if (!detail) return <p role="status">Loading reflection…</p>;
  const { wrap, journal } = detail;
  const draft = wrap.stage === "journal" ? wrap.draft : journal?.summary;
  const complete = wrap.stage === "closed";
  return (
    <section className="practice-panel wrap-panel" key={wrap.stage} data-wrap-stage={wrap.stage}>
      {wrap.stage === "reflection" && <>
        <h2>{wrap.question || "Reflect on your practice"}</h2>
        <form key={wrap.version} className="flow-form" onSubmit={(event) => {
          event.preventDefault();
          onAction("answer", { answer: String(new FormData(event.currentTarget).get("answer") ?? "") });
        }}>
          <Field label="Write a response"><textarea name="answer" required maxLength={1200} rows={2} /></Field>
          <Button variant="secondary" disabled={busy}>Add reflection</Button>
        </form>
        <div className="flow-actions">
          {!!wrap.responses.length && <Button variant="primary" disabled={busy} onClick={() => onAction("draft")}>Review journal</Button>}
          <Button variant="quiet" disabled={busy} onClick={() => onAction("postpone")}>Reflect later</Button>
          <Button variant="quiet" disabled={busy} onClick={() => onAction("skip")}>Skip reflection</Button>
        </div>
        {!!wrap.responses.length && <details><summary>Your reflections</summary>
          {wrap.responses.map((entry, index) => <p key={index}><strong>{entry.question}</strong> {entry.answer}</p>)}
        </details>}
      </>}
      {wrap.stage === "journal" && <>
        <div><h2>Review your journal</h2><p>{practice.completed_steps} of {practice.steps.length} steps completed</p></div>
        {draft && <JournalSummary draft={draft} />}
        <div className="flow-actions">
          <Button variant="primary" disabled={busy} onClick={() => onAction("save")}>Save journal</Button>
          <Button variant="quiet" disabled={busy} onClick={() => onAction("postpone")}>Save later</Button>
          <Button variant="quiet" disabled={busy} onClick={() => onAction("discard")}>Discard draft</Button>
        </div>
        {draft && <JournalEditor key={wrap.version} draft={draft} busy={busy} onSave={(value) => onAction("save", { draft: value })} />}
      </>}
      {wrap.stage === "closure" && <>
        <div><h2>Ready to wrap up?</h2>
          <p>{journal ? "Your journal is saved." : wrap.resume_stage ? "You can return to your unfinished reflection or draft." : "Your practice progress is saved."} Ask another question or close the session.</p>
        </div>
        <div className="flow-actions">
          <Button variant="primary" disabled={busy} onClick={() => onAction("close")}>Close session</Button>
          {wrap.resume_stage && <Button disabled={busy} onClick={() => onAction("resume")}>Return to {wrap.resume_stage}</Button>}
        </div>
      </>}
      {complete && <>
        <div><h2>{practice.status === "partial" ? "Practice ended early" : "Practice complete"}</h2>
          <p>{practice.completed_steps} of {practice.steps.length} steps completed. {practice.outcome_note}</p>
        </div>
        {journal && (draft ? <JournalSummary draft={draft} /> : <div>
          <h3>Saved journal</h3><p>{journal.reflection}</p>
          {journal.improvement_focus && <p><strong>Next improvement focus</strong> {journal.improvement_focus}</p>}
        </div>)}
        {journal && <JournalEditor key={wrap.version} draft={draft ?? {
          went_well: journal.reflection, difficulty: "", discovery: "",
          improvement_focus: journal.improvement_focus, experiment: "",
        }} busy={busy} onSave={(value) => onAction("save", { draft: value })} />}
        {wrap.resume_stage && <Button disabled={busy} onClick={() => onAction("resume")}>Return to {wrap.resume_stage}</Button>}
        <details><summary>Review previous instructions</summary>
          <ol className="completed-steps">{practice.steps.map((step, index) => <li key={step.id}>
            <strong>{step.title}</strong> <span className="source-label">· {index < practice.completed_steps ? "Done" : "Unfinished"}</span>
            <p>{step.instruction}</p>
          </li>)}</ol>
        </details>
        <div className="flow-actions">
          <Button variant="primary" disabled={starting} onClick={onStart}>Practise again</Button>
          <Link href="/library" className="back-link">Return to Library</Link>
        </div>
      </>}
    </section>
  );
}

function JournalSummary({ draft }: { draft: JournalDraft }) {
  return <dl className="journal-summary">{sections.map(([key, label], index) => draft[key] && <div key={key}>
    <dt>{label}{index >= 3 && <small>Suggested</small>}</dt><dd>{draft[key]}</dd>
  </div>)}</dl>;
}

function JournalEditor({ draft, busy, onSave }: { draft: JournalDraft; busy: boolean; onSave: (draft: JournalDraft) => void }) {
  return <details>
    <summary>Edit journal</summary>
    <form className="flow-form" onSubmit={(event) => {
      event.preventDefault();
      onSave(Object.fromEntries(new FormData(event.currentTarget)) as JournalDraft);
    }}>
      {sections.map(([key, label]) => <Field key={key} label={label}>
        <textarea name={key} rows={2} maxLength={420} defaultValue={draft[key]} />
      </Field>)}
      <Button variant="primary" disabled={busy}>Save edits</Button>
    </form>
  </details>;
}
