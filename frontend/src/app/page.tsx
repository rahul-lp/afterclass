import Link from "next/link";
import { ArrowUpRight, ChevronRight, NotebookPen } from "lucide-react";
import { PageHeader, SectionHeading } from "../components/page-header";
import { ContinueLearning } from "../features/workshops/continue-learning";
import { sessionLink } from "../features/workshops/learning-client";
import { getHomeHistory, getWorkshopCards } from "../features/workshops/library-data";
import { WorkshopList, workshopName } from "../features/workshops/workshop-list";

export const dynamic = "force-dynamic";

export default async function Home() {
  const workshops = await getWorkshopCards();
  const { continuation, reflections } = await getHomeHistory(workshops ?? []);

  return <div className="screen-content home-page">
    <PageHeader title="Home" />
    <section className="welcome-strip" aria-label="Welcome">
      <h2>Make time for what you love.</h2>
      <p>Revisit what you’ve learned and keep creating.</p>
    </section>
    {continuation && <section className="home-section">
      <SectionHeading>Continue learning</SectionHeading>
      <ContinueLearning practice={continuation.practice} workshopName={workshopName(continuation.workshop)}
        focus={reflections.find(({ practice }) => practice.id === continuation.practice.id)?.journal.improvement_focus} />
    </section>}
    <section className="home-section">
      <SectionHeading action={<Link className="section-link" href="/library">See all <ArrowUpRight aria-hidden="true" /></Link>}>
        My workshops
      </SectionHeading>
      <WorkshopList workshops={workshops} />
    </section>
    {reflections.length > 0 && <section className="home-section">
      <SectionHeading>Recent reflections</SectionHeading>
      <ul className="plain-list page-stack">
        {reflections.map(({ practice, workshop, journal }) => (
          <li key={practice.id}>
            <Link className="journal-row surface" href={sessionLink(workshop.id, practice.id)}>
              <span className="content-icon"><NotebookPen aria-hidden="true" /></span>
              <span><strong>{practice.title}</strong><small>{journal.improvement_focus || journal.reflection || workshopName(workshop)}</small></span>
              <ChevronRight className="row-chevron" aria-hidden="true" />
            </Link>
          </li>
        ))}
      </ul>
    </section>}
  </div>;
}
