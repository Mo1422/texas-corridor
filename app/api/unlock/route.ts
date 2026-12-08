import { NextResponse } from "next/server";
import { GATE_COOKIE, gateToken, passwordMatches, safeNext } from "@/lib/gate";

export async function POST(request: Request) {
  const site = request.headers.get("sec-fetch-site");
  if (site && site !== "same-origin" && site !== "none") {
    return new Response("Forbidden", { status: 403 });
  }

  const expected = process.env.SITE_PASSWORD ?? "";
  if (!expected) {
    return new Response("No password is set on this server.", { status: 400 });
  }

  const form = await request.formData();
  const password = String(form.get("password") ?? "").slice(0, 200);
  const next = safeNext(String(form.get("next") ?? "/"));
  if (!passwordMatches(password, expected)) {
    return new NextResponse(null, {
      status: 303,
      headers: { Location: "/login?error=1" },
    });
  }

  const response = new NextResponse(null, {
    status: 303,
    headers: { Location: next },
  });
  response.cookies.set(GATE_COOKIE, gateToken(expected), {
    httpOnly: true,
    sameSite: "lax",
    secure: new URL(request.url).protocol === "https:",
    path: "/",
    maxAge: 60 * 60 * 24 * 30,
  });
  return response;
}
