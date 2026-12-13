"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import Image from "next/image";
import { CalendarDays, ChevronLeft, CircleUserRound, Ellipsis, Compass, MessageCircle } from "lucide-react";
import { useEffect, useState } from "react";
import { Button } from "../../components/button";
import { Dialog, DialogContent, DialogTitle, DialogTrigger } from "../../components/ui/dialog";
import { BackLink } from "../../components/page-header";
import type { Workshop } from "./api";
import { request, sessionLink, type Exchange, type Overview, type Practice, type PracticeDetail } from "./learning-client";
import { PracticeList } from "../practice/practice-list";
import { PracticeSession } from "../practice/practice-session";
import { Questions } from "../recall/questions";
import type { VoiceStatus } from "../voice/voice";
import { workshopCover } from "./covers";

export function Learning({ workshop, voice }: { workshop: Workshop; voice: VoiceStatus }) {
  const router = useRouter();
  const search = useSearchParams();
  const tab = search.get("tab") === "questions" ? "questions" : "practice";
  const sessionId = tab === "practice" ? search.get("session") : null;
  const { id, title, description, illustrative, instructor_name, held_on, instructor_avatar } = workshop.summary;
  const [notesHost, setNotesHost] = useState<HTMLElement | null>(null);
  const cover = workshopCover(id);
  const workshopPath = `/workshops/${id}`;
  const endpoint = `workshops/${id}`;
  const [overview, setOverview] = useState<Overview | null>(null);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const identityReady = overview !== null;

  useEffect(() => {
    let active = true;
    request<void>("identity", "POST")
      .then(() => request<Overview>(endpoint))
      .then((value) => { if (active) setOverview(value); })
      .catch((error: Error) => { if (active) setStatus(error.message); });
    return () => { active = false; };
  }, [endpoint, attempt]);

  useEffect(() => { document.getElementById("app-screen")?.scrollTo(0, 0); }, [tab, sessionId]);

  function updateHistory(practice: Practice) {
    setOverview((history) => history && {
      ...history, practices: [practice, ...history.practices.filter((item) => item.id !== practice.id)],
    });
  }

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

  function start(activityId: string) {
    void run(async () => {
      const practice = await request<Practice>(`${endpoint}/practices`, "POST", { activity_id: activityId });
      updateHistory(practice);
      router.push(sessionLink(id, practice.id), { scroll: false });
    });
  }

  function addExchange(exchange: Exchange) {
    setOverview((history) => history && {
      ...history, recall: [exchange, ...history.recall.filter((item) => item.id !== exchange.id)].slice(0, 20),
    });
  }

  async function ask(question: string, parentId?: string) {
    let exchange: Exchange | undefined;
    await run(async () => {
      exchange = await request<Exchange>(`${endpoint}/recall`, "POST", { question, parent_id: parentId });
      addExchange(exchange);
    });
    return exchange;
  }

  if (sessionId) {
    return (
      <div className="session-shell" data-immersive><SessionScreen key={sessionId} sessionId={sessionId} workshop={workshop} voice={voice}
        identityReady={identityReady} identityError={overview ? "" : status} startError={overview ? status : ""}
        starting={busy} onChange={updateHistory} onStart={start}
        onRetryIdentity={() => { setStatus(""); setAttempt((value) => value + 1); }} /></div>
    );
  }

  return (
    <div className="screen-content workshop-page">
      <div className="workshop-toolbar">
        <Link href="/" aria-label="Back to Explore"><ChevronLeft aria-hidden="true" /></Link>
        <span>Workshop Details</span>
        <button type="button" aria-label="Workshop menu" disabled><Ellipsis aria-hidden="true" /></button>
      </div>
      <header className="workshop-heading">
        <div className="workshop-hero">
          {cover && <Image src={cover} alt="" fill sizes="(max-width: 896px) 100vw, 896px" priority />}
        </div>
        <h1>{title}</h1>
        <div className="workshop-meta">
          <span><CalendarDays aria-hidden="true" />
            {held_on ? <time dateTime={held_on}>{new Date(held_on).toLocaleDateString("en-US", {
              month: "short", day: "numeric", year: "numeric", timeZone: "UTC",
            })}</time> : "Date unavailable"}
          </span>
          <span>{instructor_avatar
            ? <Image src={`/mentors/${instructor_avatar}.svg`} width={28} height={28} alt="" />
            : <CircleUserRound aria-hidden="true" />}{instructor_name}</span>
        </div>
      </header>
      <section className="workshop-notes">
        <div className="section-heading">
          <h2>Workshop notes</h2>
          <Dialog open={!!notesHost} onOpenChange={open => setNotesHost(open ? document.getElementById("app-shell") : null)}>
            <DialogTrigger className="section-link">View more</DialogTrigger>
            {notesHost && <DialogContent container={notesHost}>
              <div className="page-stack workshop-resources">
                <DialogTitle>Workshop notes</DialogTitle>
                {illustrative && <p className="source-label">Illustrative workshop</p>}
                {description.split(/\n\n+/).map((paragraph, index) => <p key={index}>{paragraph}</p>)}
                {workshop.objectives.length > 0 && <>
                  <h3>What you’ll learn</h3>
                  <ul>{workshop.objectives.map(objective => <li key={objective}>{objective}</li>)}</ul>
                </>}
                {workshop.sources.length > 0 && <>
                  <h3>Workshop sources</h3>
                  <ul className="plain-list recall-list">{workshop.sources.map(source => (
                    <li key={source.id}>
                      <strong>{source.resource_url ? <a href={source.resource_url}>{source.title}</a> : source.title}</strong>
                      <p className="source-label">{source.attribution}</p>
                    </li>
                  ))}</ul>
                </>}
              </div>
            </DialogContent>}
          </Dialog>
        </div>
        <p>{description}</p>
      </section>
      <nav className="workshop-tabs" aria-label="Workshop learning">
        <Link id="practice-tab" href={`${workshopPath}?tab=practice`} aria-current={tab === "practice" ? "page" : undefined}
          scroll={false}><Compass aria-hidden="true" /><span>Practice</span></Link>
        <Link id="questions-tab" href={`${workshopPath}?tab=questions`} aria-current={tab === "questions" ? "page" : undefined}
          scroll={false}><MessageCircle aria-hidden="true" /><span>Ask a Question</span></Link>
      </nav>
      {status && <p className="screen-notice" role="status">{status}</p>}
      {!overview ? (
        status ? <Button type="button" onClick={() => { setStatus(""); setAttempt((value) => value + 1); }}>Retry</Button>
          : <p role="status">Loading workshop…</p>
      ) : tab === "questions" ? (
        <Questions workshop={workshop} history={overview.recall} voice={voice} busy={busy}
          onAsk={ask} onRecall={addExchange} />
      ) : (
        <PracticeList workshop={workshop} practices={overview.practices} busy={busy} onStart={start} />
      )}

    </div>
  );
}

function SessionScreen({
  sessionId, workshop, voice, identityReady, identityError, startError, starting, onRetryIdentity, onChange, onStart,
}: {
  sessionId: string;
  workshop: Workshop;
  voice: VoiceStatus;
  identityReady: boolean;
  identityError: string;
  startError: string;
  starting: boolean;
  onRetryIdentity: () => void;
  onChange: (practice: Practice) => void;
  onStart: (activityId: string) => void;
}) {
  const [details, setDetails] = useState<PracticeDetail | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const workshopId = workshop.summary.id;

  useEffect(() => {
    if (!identityReady) return;
    let active = true;
    request<PracticeDetail>(`practices/${encodeURIComponent(sessionId)}`)
      .then((value) => {
        if (!active) return;
        if (value.practice.workshop_id !== workshopId) setError("This session belongs to a different workshop.");
        else setDetails(value);
      })
      .catch((failure: Error) => { if (active) setError(failure.message); });
    return () => { active = false; };
  }, [attempt, identityReady, sessionId, workshopId]);

  if (details) {
    return <>
      {startError && <p role="status" className="screen-notice">{startError}</p>}
      <PracticeSession details={details} workshop={workshop} voice={voice} starting={starting}
        onChange={onChange} onStart={onStart} />
    </>;
  }

  const message = identityError || error;
  return (
    <div className="screen-content">
      <BackLink href={`/workshops/${workshopId}?tab=practice`}>Practice sessions</BackLink>
      <p role="status">{message || "Loading practice session…"}</p>
      {message && <Button type="button" onClick={() => {
        if (identityError) onRetryIdentity();
        else { setError(""); setAttempt((value) => value + 1); }
      }}>Retry</Button>}
    </div>
  );
}
