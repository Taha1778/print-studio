import { NextRequest, NextResponse } from "next/server";
import { service, originAllowed } from "@/lib/service";
import { createHash } from "node:crypto";
import { mkdir, open, link, unlink, statfs } from "node:fs/promises";
import { createReadStream } from "node:fs";
import { Readable } from "node:stream";
import path from "node:path";
export const runtime = "nodejs";
export const dynamic = "force-dynamic";
async function target(params: Promise<{ draft: string; item: string }>) {
  const p = await params;
  if (!/^[\w-]+$/.test(p.item) || !/^[\w-]+$/.test(p.draft)) throw Error();
  const info = await service(`drafts/${p.draft}/items/${p.item}/file`);
  if (info.status !== 200) return { info, p };
  const dir =
    process.env.SHOP_FILES_PATH ||
    path.resolve(process.cwd(), "../.private-models");
  return {
    info,
    p,
    dir,
    file: path.join(dir, `${p.item}.${info.payload.data.format}`),
  };
}
export async function PUT(
  request: NextRequest,
  { params }: { params: Promise<{ draft: string; item: string }> },
) {
  if (!originAllowed(request))
    return NextResponse.json(
      { error: { message: "Please refresh and try again." } },
      { status: 403 },
    );
  let temporary: string | undefined;
  try {
    const t = await target(params);
    if (!t.file)
      return NextResponse.json(t.info.payload, { status: t.info.status });
    if (t.info.payload.data.state !== "uploading")
      return NextResponse.json(
        { error: { message: "This file was already uploaded." } },
        { status: 409 },
      );
    await mkdir(t.dir!, { recursive: true, mode: 0o700 });
    const capacity = await statfs(t.dir!);
    if (
      capacity.bavail * capacity.bsize - t.info.payload.data.bytes <
      2_000_000_000
    )
      return NextResponse.json(
        {
          error: {
            message:
              "Uploads are temporarily unavailable. Please try again later.",
          },
        },
        { status: 503 },
      );
    temporary = `${t.file}.${crypto.randomUUID()}.part`;
    const handle = await open(
      /* turbopackIgnore: true */ temporary,
      "wx",
      0o600,
    );
    let bytes = 0;
    const hash = createHash("sha256");
    try {
      if (!request.body) throw Error("empty");
      for await (const chunk of Readable.fromWeb(request.body as never)) {
        const b = Buffer.from(chunk);
        bytes += b.length;
        if (bytes > 100_000_000 || bytes > t.info.payload.data.bytes)
          throw Error("size");
        hash.update(b);
        await handle.write(b);
      }
      await handle.sync();
    } finally {
      await handle.close();
    }
    if (bytes !== t.info.payload.data.bytes) throw Error("incomplete");
    await link(/* turbopackIgnore: true */ temporary, t.file);
    await unlink(/* turbopackIgnore: true */ temporary);
    temporary = undefined;
    const result = await service(
      `drafts/${t.p.draft}/items/${t.p.item}/uploaded`,
      { method: "POST", body: { sha256: hash.digest("hex"), bytes } },
    );
    return NextResponse.json(result.payload, { status: result.status });
  } catch {
    return NextResponse.json(
      {
        error: {
          message:
            "The upload could not be completed. Check the file size and try again.",
        },
      },
      { status: 422 },
    );
  } finally {
    if (temporary)
      await unlink(/* turbopackIgnore: true */ temporary).catch(() => {});
  }
}
export async function GET(
  request: NextRequest,
  { params }: { params: Promise<{ draft: string; item: string }> },
) {
  try {
    const t = await target(params);
    if (!t.file)
      return NextResponse.json(t.info.payload, { status: t.info.status });
    const previewRequested =
      request.nextUrl.searchParams.has("preview") &&
      !request.nextUrl.searchParams.has("download");
    const servedFile =
      previewRequested &&
      t.info.payload.data.format === "3mf" &&
      t.info.payload.data.state === "ready"
        ? path.join(t.dir!, `${t.p.item}.preview.3mf`)
        : t.file;
    const file = await open(/* turbopackIgnore: true */ servedFile, "r");
    const stat = await file.stat();
    await file.close();
    const filename = String(t.info.payload.data.name).replace(
      /[\r\n"\\]/g,
      "_",
    );
    return new Response(
      Readable.toWeb(
        createReadStream(/* turbopackIgnore: true */ servedFile),
      ) as ReadableStream,
      {
        headers: {
          "Content-Type": "application/octet-stream",
          "Content-Length": String(stat.size),
          "Content-Disposition": `${request.nextUrl.searchParams.has("download") ? "attachment" : "inline"}; filename*=UTF-8''${encodeURIComponent(filename)}`,
          "Cache-Control": "private, no-store",
          "X-Content-Type-Options": "nosniff",
        },
      },
    );
  } catch {
    return NextResponse.json(
      { error: { message: "This original file is no longer available." } },
      { status: 410 },
    );
  }
}
