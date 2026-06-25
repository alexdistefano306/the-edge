import { NextResponse } from "next/server";
import { listBets, updateBet } from "@/lib/airtableServer";
import { validatePatch } from "@/lib/betValidate";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function PATCH(req: Request, { params }: { params: { id: string } }) {
  let input: Record<string, unknown>;
  try {
    input = await req.json();
  } catch {
    return NextResponse.json({ error: "invalid JSON" }, { status: 400 });
  }
  const slip = (await listBets()).find((s) => s.id === params.id);
  if (!slip) return NextResponse.json({ error: "slip not found" }, { status: 404 });
  let patch;
  try {
    patch = validatePatch(input, { stake: slip.stake, multiplier: slip.multiplier });
  } catch (e) {
    return NextResponse.json({ error: String(e) }, { status: 422 });
  }
  try {
    return NextResponse.json({ slip: await updateBet(params.id, patch) });
  } catch (e) {
    return NextResponse.json({ error: String(e) }, { status: 502 });
  }
}
