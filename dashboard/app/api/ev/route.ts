import { NextResponse } from "next/server";
import { loadEvBoard } from "@/lib/evBoard";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function GET() {
  return NextResponse.json({ board: await loadEvBoard() });
}
