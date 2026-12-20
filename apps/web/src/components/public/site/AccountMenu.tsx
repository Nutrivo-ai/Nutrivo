"use client";

import * as Sentry from "@sentry/nextjs";
import Link from "next/link";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { signOut } from "@/lib/auth/actions";
import { createClient } from "@/lib/supabase/client";

/** Where the account menu leads: the person's workspace (past two-step when required), their account, and sign out. */
export const ACCOUNT_LINKS = [
  { label: "Open Nutrivo", href: "/auth/continue" },
  { label: "Your account", href: "/account" },
] as const;

type SessionReader = {
  auth: { getSession(): Promise<{ data: { session: { user: { email?: string } } | null }; error: unknown }> };
};

/**
 * The signed-in person's email, or null. T-316 (T-314 review note 3, docs/17): a failed read (rejected, or answered
 * with an error) leaves the header signed out, as the server drew it, and is reported to Sentry with no personal data:
 * only the error's name and code, never the email or the session.
 */
export async function readSignedInEmail(db: SessionReader): Promise<string | null> {
  try {
    const { data, error } = await db.auth.getSession();
    if (error) throw error;
    return data.session?.user.email ?? null;
  } catch (cause) {
    const name = cause instanceof Error ? cause.name : "unknown";
    const code = (cause as { code?: unknown } | null)?.code;
    Sentry.captureException(new Error(`public header: session read failed (${name}${typeof code === "string" ? ` ${code}` : ""})`), {
      tags: { area: "auth", step: "public_account_menu" },
    });
    return null;
  }
}

/**
 * T-314 (staging QA 17 Dec 2026 item 9): the public header shows a signed-in person their account menu instead of
 * "Sign in". The public files draw only the signed-out header, so the page is rendered signed out (it stays static)
 * and the session is read in the browser after it loads; the menu then takes the place of `signedOut`. The email shown
 * comes from the person's own session cookie and never leaves the browser. It closes on Escape (focus back on the
 * button), on a click outside, and on a link.
 */
export function AccountMenu({ signedOut, className = "" }: { signedOut: ReactNode; className?: string }) {
  const [email, setEmail] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!process.env.NEXT_PUBLIC_SUPABASE_URL || !process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY) return;
    const db = createClient();
    let live = true;
    void readSignedInEmail(db).then((value) => live && setEmail(value));
    const { data } = db.auth.onAuthStateChange((_event, session) => live && setEmail(session?.user.email ?? null));
    return () => {
      live = false;
      data.subscription.unsubscribe();
    };
  }, []);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setOpen(false);
      button.current?.focus();
    };
    const onPointer = (event: PointerEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onPointer);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("pointerdown", onPointer);
    };
  }, [open]);

  if (!email) return <>{signedOut}</>;
  return (
    <div ref={root} data-testid="account-menu" className={`relative ${className}`}>
      <button
        ref={button}
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((o) => !o)}
        className="kit-transition flex items-center gap-[8px] cursor-pointer bg-paper border border-rule rounded-control py-[8px] px-[12px] text-[13.5px] text-ink hover:border-accent focus-visible:outline-2 focus-visible:outline-accent focus-visible:outline-offset-2"
      >
        Account
        <span aria-hidden="true" className="font-mono text-[10px] text-n600">
          {open ? "▴" : "▾"}
        </span>
      </button>
      <div id={panelId} hidden={!open} className="absolute right-0 top-full mt-[6px] z-20 min-w-[240px] bg-paper border border-ink">
        <p className="m-0 py-[10px] px-[14px] border-b border-rule font-mono text-[10px] tracking-[0.06em] text-n700 break-all">
          SIGNED IN AS {email.toUpperCase()}
        </p>
        <ul className="list-none m-0 p-0">
          {ACCOUNT_LINKS.map((l) => (
            <li key={l.href}>
              <Link
                href={l.href}
                prefetch={false}
                onClick={() => setOpen(false)}
                className="kit-transition block py-[10px] px-[14px] text-[13.5px] text-ink no-underline hover:bg-panel focus-visible:outline-2 focus-visible:outline-accent"
              >
                {l.label}
              </Link>
            </li>
          ))}
        </ul>
        <form action={signOut} className="border-t border-rule">
          <button
            type="submit"
            className="kit-transition block w-full text-left bg-transparent border-0 cursor-pointer py-[10px] px-[14px] text-[13.5px] text-ink hover:bg-panel focus-visible:outline-2 focus-visible:outline-accent"
          >
            Sign out
          </button>
        </form>
      </div>
    </div>
  );
}
