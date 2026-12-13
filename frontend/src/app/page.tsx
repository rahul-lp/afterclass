import { Brand } from "../components/app-shell";
import { SectionHeading } from "../components/page-header";
import { ProfileSwitcher } from "../features/identity/profile-switcher";
import { WorkshopCatalogue } from "../features/workshops/catalogue";
import { HomeHistory } from "../features/workshops/home-history";

export const dynamic = "force-dynamic";

export default function Home() {
  return <div className="screen-content home-page">
    <header className="page-header">
      <Brand />
      {process.env.AFTERCLASS_DEMO_PROFILES === "1" && <ProfileSwitcher />}
    </header>
    <div className="welcome-strip">
      <h1 className="explore-title">Make time to <em>try.</em></h1>
      <p>Your workshops. Your own pace.</p>
    </div>
    <HomeHistory />
    <section className="home-section">
      <SectionHeading>My workshops</SectionHeading>
      <WorkshopCatalogue />
    </section>
  </div>;
}
