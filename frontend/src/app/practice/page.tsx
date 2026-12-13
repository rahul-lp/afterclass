import Link from "next/link";
import { Brand } from "../../components/app-shell";
import { PracticeHistory } from "../../features/practice/practice-history";

export const dynamic = "force-dynamic";

export default function MyPractice() {
  return <div className="screen-content home-page">
    <Link href="/" className="brand-link"><Brand /></Link>
    <div className="welcome-strip">
      <h1>My <em>practice.</em></h1>
      <p>Pick up where you left off.</p>
    </div>
    <PracticeHistory />
  </div>;
}
