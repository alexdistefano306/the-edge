import { NextResponse } from "next/server";
import { createBet, listBets } from "@/lib/airtableServer";
import { buildSlipFromInput } from "@/lib/betValidate";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function GET() {
  try {
    return NextResponse.json({ slips: await listBets() });
  } catch (e) {
    return NextResponse.json({ error: String(e) }, { status: 500 });
  }
}

export async function POST(req: Request) {
  let input: Record<string, unknown>;
  try {
    input = await req.json();
  } catch {
    return NextResponse.json({ error: "invalid JSON" }, { status: 400 });
  }
  let slip;
  try {
    slip = buildSlipFromInput(input);
  } catch (e) {
    return NextResponse.json({ error: String(e) }, { status: 422 });
  }
  try {
    return NextResponse.json({ slip: await createBet(slip) }, { status: 201 });
  } catch (e) {
    return NextResponse.json({ error: String(e) }, { status: 502 });
  }
}
