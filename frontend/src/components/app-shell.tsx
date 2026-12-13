"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Compass, Grid2X2, NotebookPen, SquarePlay } from "lucide-react";
import { useEffect, useRef, type ReactNode } from "react";
import { GlassSurface } from "./glass-surface";

const navigation = [
  { title: "Explore", href: "/", Icon: Compass },
  { title: "My Practice", href: "/practice", Icon: SquarePlay },
  { title: "Journal", href: "/journal", Icon: NotebookPen },
];

export function Brand() {
  return <span className="app-brand"><span className="brand-mark"><Grid2X2 size={16} aria-hidden="true" /></span>AfterClass</span>;
}

export function AppShell({ children }: { children: ReactNode }) {
  const screen = useRef<HTMLElement>(null);
  const path = usePathname();
  const active = navigation.find(item => item.href === path)?.href ?? "/";
  useEffect(() => { screen.current?.scrollTo(0, 0); }, [path]);

  return <div className="app-viewport">
    <div className="app-shell" id="app-shell">
      <main ref={screen} id="app-screen" className="app-screen">{children}</main>
      <nav className="mobile-nav" aria-label="Main navigation">
        <GlassSurface className="mobile-nav-surface">
          {navigation.map(({ title, href, Icon }) => (
            <Link href={href} key={href} prefetch={false} aria-current={active === href ? "page" : undefined}>
              <Icon aria-hidden="true" /><span>{title}</span>
            </Link>
          ))}
        </GlassSurface>
      </nav>
    </div>
  </div>;
}
