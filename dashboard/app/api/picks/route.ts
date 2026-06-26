import { NextResponse } from "next/server";
import { listTodaysPicks } from "@/lib/airtableServer";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function GET() {
  const today = new Date().toISOString().slice(0, 10);
  try {
    return NextResponse.json({ picks: await listTodaysPicks(today) });
  } catch (e) {
    // Degrade to "no picks" so a logging gap or missing env never breaks the Builder.
    return NextResponse.json({ picks: [], error: String(e) }, { status: 200 });
  }
}
