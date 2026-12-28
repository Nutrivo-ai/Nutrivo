// Which Supabase project a build points the web at (next.config.ts). Infisical syncs the canonical names
// (SUPABASE_URL, SUPABASE_ANON_KEY; docs/16), and a staging or prod build uses that pair whenever it is there. The
// NEXT_PUBLIC_* names used to come first, so a value left on the Vercel project from before the sync would outrank
// Infisical without a word, and the doctor and the synthetic check, which use Infisical's, would still pass. Locally and
// in CI, where NEXT_PUBLIC_* are the names people set, they still win.
type Env = Record<string, string | undefined>;

export function publicSupabase(env: Env = process.env): { url: string; anonKey: string } {
  const canonical = { url: env.SUPABASE_URL || "", anonKey: env.SUPABASE_ANON_KEY || "" };
  const named = { url: env.NEXT_PUBLIC_SUPABASE_URL || "", anonKey: env.NEXT_PUBLIC_SUPABASE_ANON_KEY || "" };
  const deployed = env.NUTRIVO_ENV === "staging" || env.NUTRIVO_ENV === "prod";
  // As a pair: a URL from one project with a key from another answers nothing.
  if (!deployed || !canonical.url || !canonical.anonKey) {
    return { url: named.url || canonical.url, anonKey: named.anonKey || canonical.anonKey };
  }
  const ignored = [
    named.url && named.url !== canonical.url && "NEXT_PUBLIC_SUPABASE_URL",
    named.anonKey && named.anonKey !== canonical.anonKey && "NEXT_PUBLIC_SUPABASE_ANON_KEY",
  ].filter(Boolean);
  // Names only, never a value. stderr: scripts/deploy/vercel.sh discards the build's stdout.
  if (ignored.length) console.warn(`${ignored.join(" and ")} differ from Infisical's SUPABASE_* and are ignored: remove them from the Vercel project`);
  return canonical;
}
