import Image from "next/image";
import Link from "next/link";
import { BookOpen, ChevronRight } from "lucide-react";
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
    {cover ? <Image src={cover} fill sizes="(min-width: 850px) 160px, 96px" alt="" /> : <BookOpen aria-hidden="true" />}
  </span>;
}

export function WorkshopList({ workshops }: { workshops: WorkshopCard[] | null }) {
  if (!workshops) return <p role="status" className="surface">Workshops are temporarily unavailable. Refresh to try again.</p>;
  if (!workshops.length) return <p className="surface empty-state">No workshops have been added yet.</p>;

  return <ul className="workshop-grid">
    {workshops.map((entry) => (
      <li key={entry.id}>
        <Link href={`/workshops/${entry.id}`} className="workshop-link">
          <WorkshopThumbnail id={entry.id} />
          <span className="workshop-card-body">
            <strong>{workshopName(entry)}</strong>
            <span>{entry.craft}</span>
            {entry.activityCount != null && <small>{entry.activityCount} practice {entry.activityCount === 1 ? "activity" : "activities"}</small>}
          </span>
          <ChevronRight className="row-chevron" aria-hidden="true" />
        </Link>
      </li>
    ))}
  </ul>;
}
