"use client";

import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { Button } from "../../components/button";
import { Field } from "../../components/field";
import { request, type JournalDraft, type PlanRevision, type Practice, type PracticeDetail, type WrapDetail } from "../workshops/learning-client";
import { journalSections } from "./practice-wrap";

type Props = {
  practice: Practice;
  initialRevision: number;
  initialHistory: PlanRevision[];
  viewedStep?: Practice["steps"][number];
  activeStep?: Practice["steps"][number];
  detail: WrapDetail | null;
  busy: boolean;
  onSave: (draft: JournalDraft) => void;
};

export function PracticeInspector(props: Props) {
  const target = typeof document !== "undefined" ? document.getElementById("developer-inspector") : null;
  return target ? createPortal(<PracticeInspectorContent {...props} />, target) : null;
}

function PracticeInspectorContent({ practice, initialRevision, initialHistory, viewedStep, activeStep, detail, busy, onSave }: Props) {
  const [history, setHistory] = useState(initialHistory);
  const [historyError, setHistoryError] = useState(false);

  useEffect(() => {
    if (practice.plan_revision === initialRevision) return;
    let active = true;
    request<PracticeDetail>(`practices/${practice.id}`)
      .then((result) => {
        if (active) {
          setHistory(result.plan_history);
          setHistoryError(false);
        }
      })
      .catch(() => { if (active) setHistoryError(true); });
    return () => { active = false; };
  }, [practice.id, practice.plan_revision, initialRevision]);

  const wrap = detail?.wrap;
  const journal = detail?.journal;
  const draft = wrap?.stage === "journal" ? wrap.draft
    : wrap?.stage === "closed" && journal ? journal.summary ?? {
      went_well: journal.reflection, difficulty: "", discovery: "",
      improvement_focus: journal.improvement_focus, experiment: "",
    } : null;

  return <details className="practice-inspector">
    <summary>Practice session details</summary>
    <dl>
      <dt>Status</dt><dd>{practice.status}</dd>
      <dt>Practice version</dt><dd>{practice.version}</dd>
      <dt>Plan revision</dt><dd>{practice.plan_revision}</dd>
      {wrap && <><dt>Reflection stage</dt><dd>{wrap.stage}</dd></>}
    </dl>
    <details>
      <summary>Step details</summary>
      <dl>
        <dt>Completed</dt><dd>{practice.completed_steps} of {practice.steps.length}</dd>
        <dt>Committed step</dt><dd>{activeStep?.title ?? "None"}</dd>
        <dt>Viewed step</dt><dd>{viewedStep?.title ?? "None"}</dd>
        {viewedStep && <>
          <dt>Instruction</dt><dd>{viewedStep.instruction}</dd>
          {viewedStep.checkpoint && <><dt>Checkpoint</dt><dd>{viewedStep.checkpoint}</dd></>}
        </>}
      </dl>
    </details>
    {historyError && <p role="status">The latest plan history is unavailable.</p>}
    {history.length > 0 && <details>
      <summary>Earlier plans</summary>
      <ul>{history.map((revision) => <li key={revision.revision}>
        <strong>Revision {revision.revision}</strong>
        <p>{revision.superseded_reason}</p>
        <ol>{revision.steps.map((step) => <li key={step.id}>{step.title}</li>)}</ol>
      </li>)}</ul>
    </details>}
    {wrap?.stage === "closed" && <details>
      <summary>Review previous instructions</summary>
      <ol>{practice.steps.map((step, index) => <li key={step.id}>
        <strong>{step.title}</strong> · {index < practice.completed_steps ? "Done" : "Unfinished"}
        <p>{step.instruction}</p>
      </li>)}</ol>
    </details>}
    {draft && <details>
      <summary>Edit journal</summary>
      <form key={wrap?.version} className="flow-form" onSubmit={(event) => {
        event.preventDefault();
        onSave(Object.fromEntries(new FormData(event.currentTarget)) as JournalDraft);
      }}>
        {journalSections.map(([key, label]) => <Field key={key} label={label}>
          <textarea name={key} rows={2} maxLength={420} defaultValue={draft[key]} />
        </Field>)}
        <Button variant="primary" disabled={busy}>Save edits</Button>
      </form>
    </details>}
  </details>;
}
