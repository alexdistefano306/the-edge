import { NextResponse } from "next/server";
import { listAllPicks } from "@/lib/airtableServer";
import { summarizeEval } from "@/lib/eval";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function GET() {
  try {
    const picks = await listAllPicks();
    return NextResponse.json({ summary: summarizeEval(picks) });
  } catch (e) {
    // Degrade like /api/picks: the tab renders a message instead of breaking.
    return NextResponse.json({ summary: null, error: String(e) }, { status: 200 });
  }
}
