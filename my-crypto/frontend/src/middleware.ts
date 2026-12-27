import { NextRequest, NextResponse } from "next/server";

export function middleware(req: NextRequest) {
  const backend = process.env.BACKEND_INTERNAL_URL || "http://localhost:8100";
  const url = req.nextUrl.clone();
  url.href = `${backend}${url.pathname}${url.search}`;
  return NextResponse.rewrite(url);
}

export const config = {
  matcher: "/api/:path*",
};
