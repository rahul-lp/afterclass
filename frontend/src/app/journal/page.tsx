import Link from "next/link";
import { Brand } from "../../components/app-shell";
import { HomeHistory } from "../../features/workshops/home-history";

export const dynamic = "force-dynamic";

export default function Journal() {
  return <div className="screen-content home-page">
    <Link href="/" className="brand-link"><Brand /></Link>
    <div className="welcome-strip">
      <h1>Practice <em>journal.</em></h1>
      <p>Revisit what worked and what you want to try next.</p>
    </div>
    <HomeHistory journal />
    <Link className="section-link" href="/practice">Find older entries in My Practice →</Link>
  </div>;
}
