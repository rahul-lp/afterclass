"use client";

import { useRef, useState, type FormEvent } from "react";
import { ArrowUp, ChevronLeft, Mic } from "lucide-react";
import { Button } from "../../components/button";
import { SectionHeading } from "../../components/page-header";
import type { Workshop } from "../workshops/api";
import type { Exchange } from "../workshops/learning-client";
import { SourceEvidence } from "./source-evidence";
import { Voice, type VoiceStatus } from "../voice/voice";

export function Questions({ workshop, history, voice, busy, onAsk, onRecall }: {
  workshop: Workshop;
  history: Exchange[];
  voice: VoiceStatus;
  busy: boolean;
  onAsk: (question: string, parentId?: string) => Promise<Exchange | undefined>;
  onRecall: (exchange: Exchange) => void;
}) {
  const [voiceOpen, setVoiceOpen] = useState(false);
  const [draft, setDraft] = useState("");
  const [selected, setSelected] = useState<Exchange>();
  const suggestions = workshop.summary.id === "pour-over"
    ? ["Why do we bloom the coffee?", "How should I pour the water?"]
    : workshop.summary.id === "paper-folding"
      ? ["How do I make a kite base?", "How can I get a sharper crease?"]
      : [];
  const input = useRef<HTMLInputElement>(null);

  function choose(exchange?: Exchange) {
    setSelected(exchange);
    setVoiceOpen(false);
    input.current?.focus();
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const question = input.current?.value.trim();
    if (!question || busy) return;
    setVoiceOpen(false);
    const saved = await onAsk(question, selected?.id);
    if (saved) {
      setDraft((current) => current.trim() === question ? "" : current);
      if (selected) setSelected(saved);
    }
  }

  if (voiceOpen) return (
    <section className="voice-recall-focus" data-immersive aria-label="Voice recall">
      <Button type="button" variant="quiet" onClick={() => setVoiceOpen(false)}><ChevronLeft aria-hidden="true" /> Ask &amp; Recall</Button>
      <div className="screen-heading"><h1>Ask by voice</h1>
        <p>{selected ? `Following up on “${selected.question}”` : workshop.summary.title}</p></div>
      <Voice availability={voice} workshopId={workshop.summary.id} recallParent={selected?.id}
        onRecall={(exchange) => { onRecall(exchange); setSelected(exchange); }} />
    </section>
  );

  return (
    <section className="tab-content" aria-labelledby="questions-tab">
      <form className="surface flow-form recall-composer" onSubmit={submit}>
        <label htmlFor="workshop-question">{selected ? "Ask a follow-up" : "Ask about this workshop"}</label>
        {selected && <aside className="sensory-check">
          <p><strong>Following up on</strong> {selected.question}</p>
          <Button type="button" variant="quiet" disabled={busy} onClick={() => choose()}>Start a new question</Button>
        </aside>}
        {voice.unavailable ? <p className="source-label">{voice.unavailable}</p> :
          <Button type="button" className="voice-start" disabled={busy} onClick={() => setVoiceOpen(true)}>
            <Mic aria-hidden="true" /> Ask by voice
          </Button>}
        <div className="flow-actions">
          <input ref={input} id="workshop-question" name="question" required maxLength={500} value={draft}
            onChange={(event) => setDraft(event.target.value)}
            placeholder={selected ? "Ask a follow-up…" : "Type your question…"} />
          <Button variant="primary" aria-label={selected ? "Send follow-up" : "Ask question"} disabled={busy}>
            <ArrowUp aria-hidden="true" />
          </Button>
        </div>
        {!selected && suggestions.length > 0 && <details className="question-suggestions">
          <summary>Try a question</summary>
          <div className="page-stack">{suggestions.map(question =>
            <Button type="button" key={question} disabled={busy}
              onClick={() => { setDraft(question); input.current?.focus(); }}>{question}</Button>
          )}</div>
        </details>}
      </form>
      {history.length > 0 && (
        <div className="page-stack">
          <SectionHeading>Previous questions</SectionHeading>
          <ul className="plain-list page-stack">{history.map((exchange) => (
            <li className="surface page-stack" key={exchange.id}>
              <h3>{exchange.question}</h3>
              {exchange.parent_id && <p className="source-label">
                Follow-up{history.some((item) => item.id === exchange.parent_id)
                  ? ` to “${history.find((item) => item.id === exchange.parent_id)?.question}”` : ""}
              </p>}
              {exchange.answer ? (
                <>
                  <p>{exchange.answer.text}</p>
                  {exchange.answer.supplementary && <p><strong>General advice</strong> {exchange.answer.supplementary}</p>}
                  <SourceEvidence citations={exchange.answer.citations} />
                </>
              ) : exchange.citation ? (
                <>
                  <p>{exchange.citation.passage}</p>
                  <SourceEvidence citations={[exchange.citation]} />
                </>
              ) : <p>I couldn’t find this in the available workshop sources.</p>}
              <Button type="button" variant="quiet" disabled={busy} onClick={() => choose(exchange)}
                aria-label={`Follow up on ${exchange.question}`}>Follow up</Button>
            </li>
          ))}</ul>
        </div>
      )}
    </section>
  );
}
