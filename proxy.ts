import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";
import { GATE_COOKIE, safeNext, tokenMatches } from "@/lib/gate";

export function proxy(request: NextRequest) {
  const password = process.env.SITE_PASSWORD;
  if (!password) return NextResponse.next();

  const { pathname } = request.nextUrl;
  if (pathname === "/login" || pathname === "/api/unlock") return NextResponse.next();

  if (tokenMatches(request.cookies.get(GATE_COOKIE)?.value, password)) {
    return NextResponse.next();
  }

  const login = request.nextUrl.clone();
  login.pathname = "/login";
  login.search = "";
  const dest = pathname + request.nextUrl.search;
  if (dest !== "/") login.searchParams.set("next", safeNext(dest));
  return NextResponse.redirect(login);
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"],
};
