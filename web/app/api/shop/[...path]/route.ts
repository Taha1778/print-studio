import { NextRequest, NextResponse } from "next/server";
import { service, cookieName, secure, originAllowed } from "@/lib/service";
export const dynamic = "force-dynamic";
async function handler(
  request: NextRequest,
  { params }: { params: Promise<{ path: string[] }> },
) {
  const { path } = await params;
  if (
    !path.every((p) => /^[a-zA-Z0-9_-]+$/.test(p)) ||
    path[0] === "worker" ||
    path[0] === "health"
  )
    return NextResponse.json(
      { error: { message: "Not found." } },
      { status: 404 },
    );
  if (request.method !== "GET" && !originAllowed(request))
    return NextResponse.json(
      { error: { message: "Please refresh this page and try again." } },
      { status: 403 },
    );
  try {
    const raw =
      request.method === "GET" || request.method === "DELETE"
        ? ""
        : await request.text();
    if (Buffer.byteLength(raw) > 32768)
      return NextResponse.json(
        { error: { message: "This request is too large." } },
        { status: 413 },
      );
    const result = await service(path.join("/"), {
      method: request.method,
      body: raw ? JSON.parse(raw) : undefined,
      revision: request.headers.get("if-match") || undefined,
      client: request.headers.get("x-forwarded-for")?.split(",")[0] || "local",
    });
    const token = result.payload.data?.token;
    if (token) delete result.payload.data.token;
    const response = NextResponse.json(result.payload, {
      status: result.status,
      headers: { "Cache-Control": "no-store" },
    });
    if (token)
      response.cookies.set(cookieName, token, {
        httpOnly: true,
        secure,
        sameSite: "lax",
        path: "/",
        maxAge: 30 * 86400,
      });
    if (path.join("/") === "session" && request.method === "DELETE")
      response.cookies.delete(cookieName);
    return response;
  } catch {
    return NextResponse.json(
      {
        error: {
          code: "SERVICE_UNAVAILABLE",
          message:
            "The shop is temporarily unavailable. Your saved work is safe. Please try again shortly.",
        },
      },
      { status: 503 },
    );
  }
}
export { handler as GET, handler as POST, handler as PATCH, handler as DELETE };
