"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, Play } from "lucide-react";
import { useState } from "react";
import { Button } from "../../components/button";
import { request, sessionLink, type Practice } from "./learning-client";
import { WorkshopThumbnail } from "./workshop-list";

export function ContinueLearning({ practice, workshopName, focus }: { practice: Practice; workshopName: string; focus?: string }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const retry = practice.status === "completed" || practice.status === "partial";
  const summary = retry ? focus : practice.focus || practice.steps[practice.completed_steps]?.title;
  async function repeat() {
    setBusy(true);
    setError("");
    try {
      const attempt = await request<Practice>(`workshops/${practice.workshop_id}/practices`, "POST", { activity_id: practice.activity_id });
      router.push(sessionLink(practice.workshop_id, attempt.id));
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Couldn’t start practice. Try again.");
      setBusy(false);
    }
  }

  return <article className="continue-card surface">
    <WorkshopThumbnail id={practice.workshop_id} className="continue-thumbnail" />
    <div className="continue-copy">
      <p className="source-label">{workshopName}</p>
      <h3>{practice.title}</h3>
      {summary && <p>{summary}</p>}
    </div>
    {retry ? <Button type="button" variant="primary" onClick={() => void repeat()} disabled={busy}>
      <Play aria-hidden="true" />{busy ? "Starting…" : "Practise again"}
    </Button> : <Link className="button button--primary" href={sessionLink(practice.workshop_id, practice.id)}>
      Resume practice<ArrowRight aria-hidden="true" />
    </Link>}
    {error && <p className="continue-error" role="status">{error}</p>}
  </article>;
}
