import { NextResponse } from "next/server";

// Container / load-balancer health probe for the frontend.
export const dynamic = "force-dynamic";

export function GET() {
  return NextResponse.json({ status: "ok", service: "meridian-ops-frontend" });
}
