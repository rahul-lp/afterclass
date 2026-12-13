"use client";

import Link from "next/link";
import useSWR from "swr";
import { ChevronRight, NotebookPen } from "lucide-react";
import { Button } from "../../components/button";
import { SectionHeading } from "../../components/page-header";
import { useWorkshopCatalogue } from "./catalogue";
import { ContinueLearning } from "./continue-learning";
import { sessionLink, type HomePractice, type Journal } from "./learning-client";
import { workshopName } from "./workshop-list";

type Reflection = HomePractice & Pick<Journal, "reflection" | "improvement_focus">;
type History = { continuation: HomePractice | null; reflections: Reflection[] };

async function fetchHistory(url: string): Promise<History | null> {
  const response = await fetch(url, { cache: "no-store" });
  if (response.status === 401) return null;
  if (!response.ok) throw new Error("Learning history is temporarily unavailable.");
  return response.json();
}

export function HomeHistory({ journal = false }: { journal?: boolean } = {}) {
  // Profile selection reloads the document, so cached history stays within one learner session.
  const { data, error, mutate } = useSWR("/api/learning/home", fetchHistory, {
    dedupingInterval: 0,
    revalidateOnMount: true,
  });
  const { data: catalogue } = useWorkshopCatalogue();
  if (error) return <div role="status">
    <p>Learning history is temporarily unavailable.</p>
    <Button type="button" onClick={() => void mutate()}>Try again</Button>
  </div>;
  if (journal && !data?.reflections.length) return <p className="surface" role="status">
    {data === undefined ? "Loading reflections…" : "Save a reflection after practice to see it here."}
  </p>;
  if (!data) return null;

  const { continuation, reflections } = data;
  const label = (id: string) => {
    const workshop = catalogue?.find((item) => item.id === id);
    return workshop ? workshopName(workshop) : id;
  };
  return <>
    {!journal && continuation && <section className="home-section">
      <SectionHeading>{["completed", "partial"].includes(continuation.status) ? "Try it again" : "Continue learning"}</SectionHeading>
      <ContinueLearning practice={continuation} workshopName={label(continuation.workshop_id)}
        focus={reflections.find((entry) => entry.id === continuation.id)?.improvement_focus} />
    </section>}
    {journal && reflections.length > 0 && <section className="home-section">
      <SectionHeading>Recent reflections</SectionHeading>
      <ul className="plain-list page-stack">
        {reflections.map((entry) => (
          <li key={entry.id}>
            <Link className="journal-row surface" href={sessionLink(entry.workshop_id, entry.id)}>
              <span className="content-icon"><NotebookPen aria-hidden="true" /></span>
              <span><strong>{entry.title}</strong><small>{entry.improvement_focus || entry.reflection || label(entry.workshop_id)}</small></span>
              <ChevronRight className="row-chevron" aria-hidden="true" />
            </Link>
          </li>
        ))}
      </ul>
    </section>}
  </>;
}
