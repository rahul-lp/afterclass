"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { BookOpen, Compass, House, LockKeyhole, NotebookPen, Settings, UserRound } from "lucide-react";
import { useEffect, useRef, type ReactNode } from "react";
import { GlassSurface } from "./glass-surface";

const navigation = [
  { title: "Home", href: "/", Icon: House },
  { title: "Library", href: "/library", Icon: BookOpen },
  { title: "Practice", href: null, Icon: Compass },
  { title: "Journal", href: null, Icon: NotebookPen },
  { title: "Profile", href: null, Icon: UserRound },
  { title: "Settings", href: null, Icon: Settings },
];

export function Brand() {
  return <span className="app-brand"><span className="brand-mark" aria-hidden="true">A</span>AfterClass</span>;
}

function Destinations({ from, to, active }: { from: number; to: number; active: string }) {
  return navigation.slice(from, to).map(({ title, href, Icon }) => href ? (
    <Link href={href} key={title} prefetch={false} aria-current={active === href ? "page" : undefined}>
      <Icon aria-hidden="true" /><span>{title}</span>
    </Link>
  ) : (
    <button key={title} type="button" disabled>
      <Icon aria-hidden="true" /><span>{title}</span><LockKeyhole className="nav-lock" aria-hidden="true" />
    </button>
  ));
}

export function AppShell({ children }: { children: ReactNode }) {
  const screen = useRef<HTMLElement>(null);
  const path = usePathname();
  const active = path === "/" ? "/" : "/library";
  useEffect(() => { screen.current?.scrollTo(0, 0); }, [path]);

  return <div className="app-viewport">
    <div className="app-shell">
      <aside className="app-sidebar">
        <Link href="/" aria-label="AfterClass home" className="sidebar-brand"><Brand /></Link>
        <nav className="sidebar-nav" aria-label="Main navigation">
          <Destinations from={0} to={4} active={active} />
          <div className="sidebar-footer"><Destinations from={4} to={6} active={active} /></div>
        </nav>
      </aside>
      <main ref={screen} id="app-screen" className="app-screen">{children}</main>
      <nav className="mobile-nav" aria-label="Main navigation" data-current={active === "/" ? "home" : "library"}>
        <GlassSurface className="mobile-nav-surface" optical>
          <span className="tab-indicator" aria-hidden="true" />
          <Destinations from={0} to={4} active={active} />
        </GlassSurface>
      </nav>
    </div>
  </div>;
}
