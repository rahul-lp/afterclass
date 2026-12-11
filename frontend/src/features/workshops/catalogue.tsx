"use client";

import useSWR from "swr";
import { Button } from "../../components/button";
import { WorkshopList, type WorkshopCard } from "./workshop-list";

async function fetchCatalogue(url: string): Promise<WorkshopCard[]> {
  const response = await fetch(url, { cache: "no-store" });
  if (!response.ok) throw new Error("Workshops are temporarily unavailable.");
  return response.json();
}

export function useWorkshopCatalogue() {
  return useSWR("/api/workshops", fetchCatalogue, { dedupingInterval: 30_000 });
}

export function WorkshopCatalogue() {
  const { data, error, mutate } = useWorkshopCatalogue();
  if (data) return <WorkshopList workshops={data} />;
  if (!error) return <p role="status">Loading workshops…</p>;
  return <div role="status">
    <p>Workshops are temporarily unavailable.</p>
    <Button type="button" onClick={() => void mutate()}>Try again</Button>
  </div>;
}
