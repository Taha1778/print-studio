import { NextResponse } from "next/server";
import { SignJWT } from "jose";
import { randomBytes, createHash } from "node:crypto";
export async function GET() {
  const id = process.env.SHOP_GOOGLE_CLIENT_ID,
    secret = process.env.SHOP_COOKIE_SECRET,
    origin = process.env.SHOP_PUBLIC_ORIGIN;
  if (!id || !process.env.SHOP_GOOGLE_CLIENT_SECRET || !secret || !origin)
    return NextResponse.redirect(
      new URL("/login?error=google", origin || "http://localhost:3100"),
    );
  const state = randomBytes(32).toString("base64url"),
    nonce = randomBytes(32).toString("base64url"),
    verifier = randomBytes(32).toString("base64url");
  const signed = await new SignJWT({ state, nonce, verifier })
    .setProtectedHeader({ alg: "HS256" })
    .setExpirationTime("10m")
    .sign(new TextEncoder().encode(secret));
  const url = new URL("https://accounts.google.com/o/oauth2/v2/auth");
  url.search = new URLSearchParams({
    client_id: id,
    redirect_uri: origin + "/api/google/callback",
    response_type: "code",
    scope: "openid email profile",
    state,
    nonce,
    code_challenge: createHash("sha256").update(verifier).digest("base64url"),
    code_challenge_method: "S256",
  }).toString();
  const response = NextResponse.redirect(url);
  response.cookies.set("ps-oauth", signed, {
    httpOnly: true,
    secure: origin.startsWith("https"),
    sameSite: "lax",
    path: "/",
    maxAge: 600,
  });
  return response;
}
