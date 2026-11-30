import Link from "next/link";
import { ChevronLeft, UserRound } from "lucide-react";
import type { ReactNode } from "react";

export function BackLink({ href, children }: { href: string; children: ReactNode }) {
  return <Link href={href} className="back-link"><ChevronLeft aria-hidden="true" />{children}</Link>;
}

export function PageHeader({ title, description }: { title: string; description?: string }) {
  return <header className="page-header">
    <div><h1>{title}</h1>{description && <p>{description}</p>}</div>
    <button className="profile-avatar" type="button" aria-label="Profile" disabled><UserRound aria-hidden="true" /></button>
  </header>;
}

export function SectionHeading({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return <div className="section-heading"><h2>{children}</h2>{action}</div>;
}
