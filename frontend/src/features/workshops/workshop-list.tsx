import Image from "next/image";
import Link from "next/link";
import { BookOpen } from "lucide-react";
import type { WorkshopSummary } from "./api";
import { workshopCover } from "./covers";

export type WorkshopCard = WorkshopSummary & { activityCount?: number };

const shortTitles: Record<string, string> = {
  "paper-folding": "Origami foundations",
  "pour-over": "Pour-over coffee",
};

export function workshopName(workshop: WorkshopSummary) {
  return shortTitles[workshop.id] ?? workshop.title;
}

export function WorkshopThumbnail({ id, className = "" }: { id: string; className?: string }) {
  const cover = workshopCover(id);
  return <span className={`workshop-thumbnail ${className}`}>
    {cover ? <Image src={cover} fill sizes="(min-width: 850px) 220px, 128px" alt="" /> : <BookOpen aria-hidden="true" />}
  </span>;
}

export function WorkshopList({ workshops }: { workshops: WorkshopCard[] }) {
  if (!workshops.length) return <p className="surface empty-state">No workshops have been added yet.</p>;

  return <ul className="workshop-grid">
    {workshops.map((entry) => (
      <li key={entry.id}>
        <Link href={`/workshops/${entry.id}`} className="workshop-link" data-workshop={entry.id}>
          <span className="photo-stack"><WorkshopThumbnail id={entry.id} /></span>
          <span className="workshop-card-body">
            <span>{entry.craft}</span>
            <strong>{workshopName(entry)}</strong>
            {entry.activityCount != null && <small>{entry.activityCount} practice {entry.activityCount === 1 ? "activity" : "activities"}</small>}
          </span>
        </Link>
      </li>
    ))}
  </ul>;
}
