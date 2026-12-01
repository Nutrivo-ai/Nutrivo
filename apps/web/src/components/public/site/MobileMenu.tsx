"use client";

import Link from "next/link";
import { useEffect, useId, useRef, useState } from "react";

// The phone header's menu button (S-WEB-002): the design names it "Open menu: Pricing, Verify a report". It opens a
// list of those links under the header and closes on Escape, on a link, or on a second press.
export function MobileMenu({ items }: { items: { label: string; href: string }[] }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const button = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        button.current?.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);
  return (
    <>
      <button
        ref={button}
        type="button"
        aria-label={`${open ? "Close" : "Open"} menu: ${items.map((i) => i.label).join(", ")}`}
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen((v) => !v)}
        className="w-[44px] h-[44px] border-0 bg-transparent flex items-center justify-center cursor-pointer focus-visible:outline-2 focus-visible:outline-accent focus-visible:outline-offset-2"
      >
        <svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true" className="text-ink">
          {open ? <path d="M5 5l10 10M15 5L5 15" /> : <path d="M3 6h14M3 10h14M3 14h14" />}
        </svg>
      </button>
      <nav id={id} aria-label="Menu" hidden={!open} className="absolute left-0 right-0 top-full z-10 bg-paper border-b border-rule px-[16px]">
        <ul className="list-none m-0 py-[4px] px-0 flex flex-col">
          {items.map((i) => (
            <li key={i.href}>
              <Link href={i.href} onClick={() => setOpen(false)} className="block py-[12px] text-[16px] text-ink no-underline focus-visible:outline-2 focus-visible:outline-accent">
                {i.label}
              </Link>
            </li>
          ))}
        </ul>
      </nav>
    </>
  );
}
