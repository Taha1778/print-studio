import { NextRequest, NextResponse } from "next/server";
import { jwtVerify } from "jose";
import { service, cookieName, secure } from "@/lib/service";
export async function GET(request: NextRequest) {
  const origin = process.env.SHOP_PUBLIC_ORIGIN || "http://localhost:3100";
  try {
    const { payload } = await jwtVerify(
      request.cookies.get("ps-oauth")?.value || "",
      new TextEncoder().encode(process.env.SHOP_COOKIE_SECRET),
      { algorithms: ["HS256"] },
    );
    if (
      !payload.state ||
      payload.state !== request.nextUrl.searchParams.get("state") ||
      !request.nextUrl.searchParams.get("code")
    )
      throw Error();
    const exchange = await fetch("https://oauth2.googleapis.com/token", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({
        code: request.nextUrl.searchParams.get("code")!,
        client_id: process.env.SHOP_GOOGLE_CLIENT_ID!,
        client_secret: process.env.SHOP_GOOGLE_CLIENT_SECRET!,
        redirect_uri: origin + "/api/google/callback",
        grant_type: "authorization_code",
        code_verifier: String(payload.verifier),
      }),
      signal: AbortSignal.timeout(15000),
    });
    if (!exchange.ok) throw Error();
    const token = await exchange.json();
    const result = await service("auth/google", {
      method: "POST",
      body: { credential: token.id_token, nonce: payload.nonce },
    });
    if (!result.payload.data?.token) {
      const url = new URL("/login", origin);
      url.searchParams.set(
        "error",
        result.payload.error?.code === "ORIGINAL_METHOD"
          ? "original"
          : "google",
      );
      return NextResponse.redirect(url);
    }
    const response = NextResponse.redirect(new URL("/", origin));
    response.cookies.delete("ps-oauth");
    response.cookies.set(cookieName, result.payload.data.token, {
      httpOnly: true,
      secure,
      sameSite: "lax",
      path: "/",
      maxAge: 30 * 86400,
    });
    return response;
  } catch {
    const response = NextResponse.redirect(
      new URL("/login?error=google", origin),
    );
    response.cookies.delete("ps-oauth");
    return response;
  }
}
