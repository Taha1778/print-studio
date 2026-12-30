import "server-only";
import { cookies } from "next/headers";
import { createHash } from "node:crypto";
export const secure = (process.env.SHOP_PUBLIC_ORIGIN || "").startsWith(
  "https://",
);
export const cookieName = secure ? "__Host-ps-session" : "ps-session";
export async function service(
  path: string,
  options: {
    method?: string;
    body?: unknown;
    revision?: string;
    token?: string;
    client?: string;
  } = {},
) {
  if (!process.env.SHOP_SERVICE_KEY || !process.env.SHOP_SERVICE_URL)
    throw new Error(
      "The shop is temporarily unavailable. Please try again shortly.",
    );
  const token = options.token ?? (await cookies()).get(cookieName)?.value ?? "";
  const response = await fetch(
    `${process.env.SHOP_SERVICE_URL}/internal/shop/v1/${path}`,
    {
      method: options.method || "GET",
      headers: {
        Authorization: `Bearer ${process.env.SHOP_SERVICE_KEY}`,
        "Content-Type": "application/json",
        "X-Shop-Session": token,
        "X-Shop-Client": createHash("sha256")
          .update(options.client || "web")
          .digest("hex"),
        ...(options.revision ? { "If-Match": options.revision } : {}),
      },
      body:
        options.body === undefined ? undefined : JSON.stringify(options.body),
      cache: "no-store",
      signal: AbortSignal.timeout(25000),
    },
  );
  return { status: response.status, payload: await response.json() };
}
export function originAllowed(request: Request) {
  const origin = request.headers.get("origin");
  return (
    !origin ||
    origin === (process.env.SHOP_PUBLIC_ORIGIN || new URL(request.url).origin)
  );
}
