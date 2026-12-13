"use client";

import { useRef, useState, type FormEvent } from "react";
import { ArrowUp, ChevronDown, ChevronLeft, Mic } from "lucide-react";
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
  const [expandedId, setExpandedId] = useState<string>();
  const canSend = draft.trim().length > 0;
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
      setExpandedId(saved.id);
      if (selected) setSelected(saved);
    }
  }

  if (voiceOpen) return (
    <section className="voice-recall-focus" data-immersive aria-label="Voice recall">
      <Button type="button" variant="quiet" onClick={() => setVoiceOpen(false)}><ChevronLeft aria-hidden="true" /> Ask &amp; Recall</Button>
      <div className="screen-heading"><h1>Ask by voice</h1>
        <p>{selected ? `Following up on “${selected.question}”` : workshop.summary.title}</p></div>
      <Voice availability={voice} workshopId={workshop.summary.id} recallParent={selected?.id}
        onRecall={(exchange) => { onRecall(exchange); setSelected(exchange); setExpandedId(exchange.id); }} />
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
        {voice.unavailable && <p className="source-label">{voice.unavailable}</p>}
        <div className="question-row">
          <input ref={input} id="workshop-question" name="question" required maxLength={500} value={draft}
            onChange={(event) => setDraft(event.target.value)}
            placeholder={selected ? "Ask a follow-up…" : "Type your question…"} />
          {!voice.unavailable && (
            <Button type="button" className="voice-start" aria-label="Ask by voice" disabled={busy}
              onClick={() => setVoiceOpen(true)}>
              <Mic aria-hidden="true" />{!canSend && "Ask by voice"}
            </Button>
          )}
          {canSend && (
            <Button type="submit" variant="primary" aria-label={selected ? "Send follow-up" : "Ask question"} disabled={busy}>
              <ArrowUp aria-hidden="true" />
            </Button>
          )}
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
          <ul className="plain-list question-history">{history.map((exchange) => (
            <li key={exchange.id}>
              <Button type="button" className="question-pill" aria-expanded={expandedId === exchange.id}
                aria-controls={`answer-${exchange.id}`}
                onClick={() => setExpandedId(current => current === exchange.id ? undefined : exchange.id)}>
                <span>{exchange.question}</span><ChevronDown aria-hidden="true" />
              </Button>
              <div id={`answer-${exchange.id}`} hidden={expandedId !== exchange.id} className="question-answer">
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
              </div>
            </li>
          ))}</ul>
        </div>
      )}
    </section>
  );
}
