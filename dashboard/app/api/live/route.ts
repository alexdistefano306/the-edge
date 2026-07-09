import { NextResponse } from "next/server";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { isFresh, type LiveBoardData } from "@/lib/liveBoard";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

// The engine writes live_board.json at the REPO root; next dev/start runs in
// dashboard/. On Vercel the file never exists -> permanent offline state.
const BOARD_PATH = path.resolve(process.cwd(), "..", "live_board.json");

export async function GET() {
  try {
    const raw = await readFile(BOARD_PATH, "utf-8");
    const board = JSON.parse(raw) as LiveBoardData;
    if (!isFresh(board.generated_at, new Date().toISOString())) {
      return NextResponse.json({ board: null, reason: "stale" });
    }
    return NextResponse.json({ board });
  } catch {
    return NextResponse.json({ board: null });
  }
}
