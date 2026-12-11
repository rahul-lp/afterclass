import { PageHeader, SectionHeading } from "../../components/page-header";
import { WorkshopCatalogue } from "../../features/workshops/catalogue";

// Read the preview shell settings at runtime, as Home and workshop pages do.
export const dynamic = "force-dynamic";

export default function Library() {
  return <div className="screen-content library-page">
    <PageHeader title="Library" description="Revisit your workshops, techniques and practice activities." />
    <section className="home-section">
      <SectionHeading>My workshops</SectionHeading>
      <WorkshopCatalogue />
    </section>
  </div>;
}
