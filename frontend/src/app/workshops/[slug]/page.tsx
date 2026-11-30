import Link from "next/link";
import { notFound } from "next/navigation";
import { Learning } from "../../../features/workshops/learning";
import { getVoiceStatus, getWorkshop } from "../../../features/workshops/api";

export const dynamic = "force-dynamic";

export default async function WorkshopDetail({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const voiceStatus = getVoiceStatus();
  let workshop;
  try {
    workshop = await getWorkshop(slug);
  } catch {
    return (
      <section className="screen-content screen-heading">
        <h1>Workshop unavailable</h1>
        <p>Refresh to try again, or return to the <Link href="/library">Library</Link>.</p>
      </section>
    );
  }
  if (!workshop) notFound();

  return <Learning key={workshop.summary.id} workshop={workshop} voice={await voiceStatus} />;
}
