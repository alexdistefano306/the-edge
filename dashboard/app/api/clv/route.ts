import { NextResponse } from "next/server";
import { listPicksForDates } from "@/lib/airtableServer";
import { summarizeClv } from "@/lib/clv";
import { etDateString } from "@/lib/dates";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function GET(req: Request) {
  const raw = Number(new URL(req.url).searchParams.get("days") ?? 14);
  const days = Math.min(60, Math.max(1, Number.isFinite(raw) ? Math.round(raw) : 14));
  const dates = Array.from({ length: days }, (_, i) => etDateString(new Date(Date.now() - i * 86_400_000)));
  try {
    const picks = await listPicksForDates(dates);
    picks.sort((a, b) => (a.game_date < b.game_date ? 1 : -1));
    return NextResponse.json({ picks, summary: summarizeClv(picks) });
  } catch (e) {
    // Degrade like /api/picks: the tab renders a message instead of breaking.
    return NextResponse.json({ picks: [], summary: null, error: String(e) }, { status: 200 });
  }
}
