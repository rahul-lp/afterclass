import { listWorkshops } from "../../../features/workshops/api";

export async function GET() {
  try {
    const catalogue = await listWorkshops();
    return Response.json(catalogue.map((workshop) => ({
      ...workshop, activityCount: workshop.activity_count ?? undefined,
    })));
  } catch {
    return Response.json({ detail: "Workshops are temporarily unavailable." }, { status: 503 });
  }
}
