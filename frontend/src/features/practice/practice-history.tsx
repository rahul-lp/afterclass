"use client";

import Link from "next/link";
import useSWR from "swr";
import { Button } from "../../components/button";
import { useWorkshopCatalogue } from "../workshops/catalogue";
import { request, type Overview, type Practice } from "../workshops/learning-client";
import { workshopName } from "../workshops/workshop-list";
import { SessionList } from "./practice-list";

function isOngoing(practice: Practice) {
  return ["active", "paused", "preparing"].includes(practice.status);
}

async function loadSessions([, ids]: [string, string[]]) {
  await request<void>("identity", "POST");
  return Promise.all(ids.map(async id => {
    const overview = await request<Overview>(`workshops/${id}`);
    return overview.practices;
  }));
}

export function PracticeHistory() {
  const catalogue = useWorkshopCatalogue();
  const workshops = catalogue.data;
  const { data, error, mutate } = useSWR(workshops ? ["sessions", workshops.map(w => w.id)] : null,
    loadSessions, { dedupingInterval: 0, revalidateOnMount: true });

  if (catalogue.error || error) return <div role="status" className="page-stack">
    <p>We couldn’t load your sessions.</p>
    <Button onClick={() => void (catalogue.error ? catalogue.mutate() : mutate())}>Try again</Button>
  </div>;
  if (!workshops || !data) return <p role="status">Loading sessions…</p>;

  const sessions = data.flat();
  const ongoing = sessions.filter(isOngoing);
  return <>
    <section className="home-section">
      <h2>Continue</h2>
      {ongoing.length ? <SessionList practices={ongoing} /> :
        <p className="surface">No sessions in progress. <Link href="/">Explore workshops</Link></p>}
    </section>
    {workshops.map((workshop, index) => {
      const past = data[index].filter(p => !isOngoing(p));
      return <section className="home-section" key={workshop.id}>
        <div className="section-heading">
          <h2>{workshopName(workshop)}</h2>
          <Link className="section-link" href={`/workshops/${workshop.id}?tab=practice`}>Start new →</Link>
        </div>
        {past.length ? <SessionList practices={past} /> : <p>No past sessions yet.</p>}
      </section>;
    })}
  </>;
}
