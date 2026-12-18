import { connection } from "next/server";
import { isIndexable, NOINDEX, ROBOTS_DISALLOW_ALL } from "@/lib/indexing";

// /robots.txt for staging, preview, CI and dev (T-315, lib/indexing.ts): next.config.ts rewrites it here when the build's
// NUTRIVO_ENV is set and not prod. In prod, or with NUTRIVO_ENV unset, there is no rewrite and this route answers 404,
// so production serves no robots.txt, as before.
export async function GET() {
  await connection();
  if (isIndexable(process.env.NUTRIVO_ENV)) return new Response("Not found", { status: 404 });
  return new Response(ROBOTS_DISALLOW_ALL, {
    headers: { "content-type": "text/plain; charset=utf-8", "x-robots-tag": NOINDEX },
  });
}
