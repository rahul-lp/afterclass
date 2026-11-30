"use client";

import { GlassCard } from "@zakisheriff/liquid-glass";
import type { ReactNode } from "react";

export function GlassSurface({ children, className = "", optical = false }: {
  children: ReactNode; className?: string; optical?: boolean;
}) {
  return optical
    ? <GlassCard className={`glass-surface ${className}`} radius="999px" intensity={2} padding="0">{children}</GlassCard>
    : <div className={`glass-surface ${className}`}>{children}</div>;
}
