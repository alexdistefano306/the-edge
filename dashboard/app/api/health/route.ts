import { NextResponse } from "next/server";
import { deriveHealth } from "@/lib/health";
import { healthTimestamps } from "@/lib/airtableServer";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

let cache: { at: number; body: unknown } | null = null;

async function generatedAt(url: string | undefined): Promise<string | null> {
  if (!url) return null;
  try {
    const res = await fetch(url, { cache: "no-store" });
    if (!res.ok) return null;
    const j = await res.json() as { generated_at?: string };
    return j.generated_at ?? null;
  } catch {
    return null;
  }
}

export async function GET() {
  if (cache && Date.now() - cache.at < 60_000) return NextResponse.json(cache.body);
  const [boardAt, evAt, stamps] = await Promise.all([
    generatedAt(process.env.BOARD_BLOB_URL),
    generatedAt(process.env.EV_BLOB_URL),
    healthTimestamps(),
  ]);
  const body = { health: deriveHealth({ now: new Date().toISOString(), boardAt, evAt, ...stamps }) };
  cache = { at: Date.now(), body };
  return NextResponse.json(body);
}
