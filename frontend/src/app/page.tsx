import Link from "next/link";
import { ArrowUpRight } from "lucide-react";
import { PageHeader, SectionHeading } from "../components/page-header";
import { ProfileSwitcher } from "../features/identity/profile-switcher";
import { WorkshopCatalogue } from "../features/workshops/catalogue";
import { HomeHistory } from "../features/workshops/home-history";

export const dynamic = "force-dynamic";

export default function Home() {
  return <div className="screen-content home-page">
    <PageHeader title="Home" action={process.env.AFTERCLASS_DEMO_PROFILES === "1" ? <ProfileSwitcher /> : undefined} />
    <section className="welcome-strip" aria-label="Welcome">
      <h2>Make time for what you love.</h2>
      <p>Revisit what you’ve learned and keep creating.</p>
    </section>
    <section className="home-section">
      <SectionHeading action={<Link className="section-link" href="/library">See all <ArrowUpRight aria-hidden="true" /></Link>}>
        My workshops
      </SectionHeading>
      <WorkshopCatalogue />
    </section>
    <HomeHistory />
  </div>;
}
