import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";
import { checkBasicAuth } from "@/lib/auth";

/** Site-wide Basic Auth. The ledger/picks APIs write to and read from Airtable, so the
 * public Vercel URL must not be open. Fails OPEN when DASH_USER/DASH_PASS are unset so
 * local dev needs no setup — the deploy checklist verifies prod returns 401. */
export function middleware(req: NextRequest) {
  const user = process.env.DASH_USER, pass = process.env.DASH_PASS;
  if (!user || !pass) return NextResponse.next();
  if (checkBasicAuth(req.headers.get("authorization"), user, pass)) return NextResponse.next();
  return new NextResponse("auth required", {
    status: 401,
    headers: { "WWW-Authenticate": 'Basic realm="The Edge"' },
  });
}

export const config = { matcher: ["/((?!_next/static|_next/image|icon.svg).*)"] };
