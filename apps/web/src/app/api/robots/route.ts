import { connection } from "next/server";
import { isIndexable, NOINDEX, ROBOTS_DISALLOW_ALL } from "@/lib/indexing";

// /robots.txt outside production (T-315, lib/indexing.ts): next.config.ts rewrites it here everywhere but prod. In
// prod there is no rewrite and this route answers 404, so production serves no robots.txt, as before.
export async function GET() {
  await connection();
  if (isIndexable(process.env.NUTRIVO_ENV)) return new Response("Not found", { status: 404 });
  return new Response(ROBOTS_DISALLOW_ALL, {
    headers: { "content-type": "text/plain; charset=utf-8", "x-robots-tag": NOINDEX },
  });
}
