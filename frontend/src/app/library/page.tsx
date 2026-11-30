import { PageHeader, SectionHeading } from "../../components/page-header";
import { getWorkshopCards } from "../../features/workshops/library-data";
import { WorkshopList } from "../../features/workshops/workshop-list";

export const dynamic = "force-dynamic";

export default async function Library() {
  const workshops = await getWorkshopCards();
  return <div className="screen-content library-page">
    <PageHeader title="Library" description="Revisit your workshops, techniques and practice activities." />
    <section className="home-section">
      <SectionHeading>My workshops</SectionHeading>
      <WorkshopList workshops={workshops} />
    </section>
  </div>;
}
