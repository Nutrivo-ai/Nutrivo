"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, useTransition, type ReactNode } from "react";
import { Blueprint, EmptyState, cx } from "@/components/kit";
import type { RuleCandidate, TermCandidate } from "@/lib/admin/reads";
import { languageName } from "@/lib/admin/language";
import { label } from "@/lib/admin/staff";
import { designation, sameWording } from "@/lib/admin/model";
import { conditionState, exactMatch, highlight, linked } from "@/lib/admin/evidence";
import { decideTerm } from "../actions";
import { WithCodes } from "@/components/admin/CodeTip";

// The design's routing note, word for word (Nutrivo 2.0, `termRouting`).
const ROUTING = [
  {
    k: "PRESCRIBED · MANDATORY · CLAIM WORDING",
    v: "Double extraction against the cited article, then acceptance by a person. A legal term is a lookup, never a translation.",
    tone: "text-action",
  },
  { k: "NUMERIC THRESHOLDS", v: "Double independent extraction, accepted in-house. Disagreement routes to a person.", tone: "text-na" },
  { k: "STRUCTURAL AND EDITORIAL", v: "Accepted in-house, and never raises an alert.", tone: "text-clear" },
];

const pad = (n: number) => String(n).padStart(2, "0");
const day = (iso: string | null) => (iso ? iso.slice(0, 10) : "—");

/** BE-11: a term is accepted only from the stored official text in its own language (app.decide_term checks it too). */
export function fromOwnText(t: TermCandidate) {
  return Boolean(t.source?.storedOfficial && t.source.language === t.language);
}

/** T-317: a term is accepted only with evidence locating it in its own stored source (app.decide_term refuses, P0058). */
export function acceptable(t: TermCandidate) {
  return fromOwnText(t) && t.evidence !== null;
}

const entryHref = (id: string) => `/admin/terms?entry=${encodeURIComponent(id)}`;

// T-317: each entry is a plain link (?entry=<id>), which only reads; the entry on show is not a control.
function Item({ on, id, children, className }: { on: boolean; id: string; className: string; children: ReactNode }) {
  return on ? (
    <div aria-current="true" data-term-id={id} className={className}>
      {children}
    </div>
  ) : (
    <Link href={entryHref(id)} data-term-id={id} className={className}>
      {children}
    </Link>
  );
}

const YES_NO = (v: boolean) => (v ? "Yes" : "No");

/** T-317: the passage of its own stored source that located the term, in the term's language, the term marked. */
function Evidence({ t }: { t: TermCandidate }) {
  const e = t.evidence;
  if (!e) {
    return (
      <p data-evidence="missing" className="mt-[8px] mb-0 text-[13px] leading-[1.55] text-blocked max-w-[70ch]">
        No passage of the stored {languageName(t.language)} text locates this term, so it cannot be accepted (P0058). Reject it, and
        extract it again from the {languageName(t.language)} text.
      </p>
    );
  }
  const condition = conditionState(e);
  const facts = [
    { k: "Exact match in excerpt", v: YES_NO(exactMatch(e.passage, t.term)) },
    ...(condition
      ? [
          {
            k: "Condition printed",
            v:
              condition === "printed"
                ? `Yes: ${e.condition}`
                : condition === "not_printed"
                  ? "No"
                  : "Not recorded (located without a model); check it in the passage above",
          },
        ]
      : []),
    ...(e.replaces ? [{ k: "Replaces", v: `${e.replacedTerm ?? "Not recorded"} (${e.replaces})` }] : []),
    ...(e.languageRequired ? [{ k: "Language named", v: e.languageNamed ?? "Not recorded" }] : []),
  ];
  return (
    <div data-evidence={e.locatedBy} className="mt-[14px]">
      <p className="m-0 font-mono text-[9.5px] tracking-[0.12em] uppercase text-n600">
        Excerpt · {e.unitLabel} · {languageName(t.language)} text
      </p>
      <blockquote lang={t.language} data-excerpt className="mt-[6px] mx-0 mb-0 border-l border-ink bg-panel py-[10px] px-[12px] text-[13px] leading-[1.55] text-ink max-w-[70ch] whitespace-pre-line">
        {highlight(e.passage, t.term).map((p, i) =>
          p.mark ? (
            <mark key={i} className="bg-accent-100 text-ink font-semibold">
              {p.text}
            </mark>
          ) : (
            <span key={i}>{p.text}</span>
          ),
        )}
      </blockquote>
      <dl className="mt-[6px] mb-0 grid grid-cols-1 sm:grid-cols-2 gap-x-[22px]" data-linked={linked(e) ? "true" : undefined}>
        {facts.map((f) => (
          <div key={f.k} className="py-[6px]">
            <dt className="m-0 font-mono text-[9.5px] tracking-[0.12em] uppercase text-n600">{f.k}</dt>
            <dd data-fact={f.k} className="mt-[2px] mx-0 mb-0 text-[13px] leading-[1.45]">
              {f.v}
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

type Outcome = { tone: "done" | "refused"; text: string } | null;

export function TermQueue({ terms, rules, initial }: { terms: TermCandidate[]; rules: RuleCandidate[]; initial: string | null }) {
  const router = useRouter();
  // T-317: the entry on show is the URL's (?entry=<id>); moving through the queue is navigation, never a write.
  const [outcome, setOutcome] = useState<Outcome>(null);
  const [pending, start] = useTransition();
  const index = Math.max(0, terms.findIndex((t) => t.id === initial));
  const selected = terms[index] ?? null;
  // T-233: entries printing the same string in one language (two Finnish 'juottorehu' keys) are told apart by key.
  const twins = sameWording(terms);

  const next = () => terms[(index + 1) % terms.length]?.id ?? null;

  function decide(decision: "accept" | "reject") {
    if (!selected) return;
    const after = terms.length > 1 ? next() : null;
    start(async () => {
      const result = await decideTerm(selected.id, selected.jurisdiction, decision, null);
      if (result.ok) {
        setOutcome({
          tone: "done",
          text: `${decision === "accept" ? "Accepted" : "Rejected"}: ${selected.term} (${selected.language.toUpperCase()}) for ${selected.jurisdiction}. The decision is recorded with your name.`,
        });
        router.push(after && after !== selected.id ? entryHref(after) : "/admin/terms");
        router.refresh();
      } else {
        setOutcome({ tone: "refused", text: result.message });
      }
    });
  }

  function hold() {
    if (!selected) return;
    // #35 question 3: holding writes nothing. The entry stays a candidate and the queue moves on (the link navigates).
    setOutcome({ tone: "done", text: `Held for review: ${selected.term} stays in the queue as a candidate. Nothing was recorded.` });
  }

  return (
    <main id="main" className="flex-1 min-w-0 pt-[24px] px-[16px] md:px-[26px] pb-[48px]">
      {terms.length === 0 ? (
        <div className="max-w-[640px]">
          <EmptyState
            where="QUEUE · INTERNAL"
            title="No term is waiting for acceptance"
            body="Candidate terms appear here once the extraction has read them from a stored official text. Each language's term comes from that language's version of the act."
            aside="Rule candidates are in the rule review queue."
          />
          <p className="mt-[12px] font-mono text-[10.5px]">
            <Link href="/admin/rules">Open the rule review queue →</Link>
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-[minmax(220px,280px)_minmax(0,646px)] gap-[22px] items-start">
          <div>
            <p className="m-0 mb-[10px] font-mono text-[10px] tracking-[0.13em] uppercase text-n600">Queue · internal</p>
            <ul aria-label="Candidate terms" className="m-0 p-0 list-none border border-ink">
              {terms.map((t) => {
                const on = t.id === selected?.id;
                return (
                  <li key={t.id} className="border-b border-rule">
                    {/* The entry on show is not a control: choosing it again would do nothing. */}
                    <Item
                      on={on}
                      id={t.id}
                      className={cx("block w-full text-left border-0 py-[10px] px-[12px] text-ink no-underline", on ? "bg-accent-100" : "bg-transparent cursor-pointer hover:bg-panel")}
                    >
                      <span className="flex items-baseline gap-[8px]">
                        <span className={cx("flex-1 text-[13px] leading-[1.55]", on ? "font-semibold" : "font-normal")}>{t.term}</span>
                        <span data-node={t.jurisdiction} className={cx("font-mono text-[9.5px]", on ? "text-n700" : "text-n600")}>
                          {t.language.toUpperCase()} · {t.jurisdiction}
                        </span>
                      </span>
                      <span data-designates={t.termKey} className={cx("block mt-[2px] text-[12px] leading-[1.4]", on ? "text-n800" : "text-n700")}>{designation(t.termKey)}</span>
                      <span className={cx("block mt-[3px] font-mono text-[9.5px] tracking-[0.06em] uppercase", on ? "text-n700" : "text-n600")}>{label(t.kind)}</span>
                    </Item>
                  </li>
                );
              })}
            </ul>
            <div data-region="routing" className="mt-[16px] border border-rule py-[14px] px-[16px] bg-panel">
              <p className="m-0 font-mono text-[10px] tracking-[0.12em] uppercase text-n600">Routing by class</p>
              {ROUTING.map((r) => (
                <p key={r.k} className="mt-[9px] mb-0 text-[12.5px] leading-[1.5] text-n700">
                  <span className={cx("font-mono text-[10px] tracking-[0.06em]", r.tone)}>{r.k}</span>
                  <br />
                  {r.v}
                </p>
              ))}
            </div>
          </div>

          <div>
            {selected ? (
              <Blueprint className="relative py-[20px] px-[22px]">
                <div data-term-detail={selected.id}>
                  <div className="flex items-baseline gap-[10px]">
                    <p className="m-0 font-mono text-[10px] tracking-[0.13em] uppercase text-action">
                      {label(selected.kind)} · extracted, awaiting acceptance
                    </p>
                    <span className="flex-1" />
                    <span className="font-mono text-[10px] text-n600">
                      CANDIDATE {pad(index + 1)} OF {pad(terms.length)}
                    </span>
                  </div>
                  <h2 lang={selected.language} className="mt-[10px] mb-0 font-head text-[30px] font-semibold leading-[1.1] tracking-[-0.03em]">
                    {selected.term}
                  </h2>
                  <p data-designates={selected.termKey} className="mt-[6px] mb-0 text-[14px] leading-[1.45] text-n800">
                    Designates: <span className="font-semibold">{designation(selected.termKey)}</span>{" "}
                    <span className="font-mono text-[11px] text-n600">({selected.termKey})</span>
                  </p>
                  {twins.get(selected.id) ? (
                    <p data-same-wording className="mt-[6px] mb-0 text-[12.5px] leading-[1.5] text-n700 max-w-[70ch]">
                      The {languageName(selected.language)} text prints the same wording for{" "}
                      {twins.get(selected.id)!.map((k, i) => (
                        <span key={k}>
                          {i ? ", " : ""}
                          <span className="font-mono text-[11.5px]">{k}</span> ({designation(k).toLowerCase()})
                        </span>
                      ))}
                      . The term key is what tells them apart: check this entry against what its key designates.
                    </p>
                  ) : null}
                  {fromOwnText(selected) ? (
                    <p className="mt-[8px] mb-0 text-[13px] leading-[1.55] text-n700 max-w-[70ch]">
                      Extracted from the {languageName(selected.language)} text of the source instrument, not translated from English.
                      The English designation is recorded alongside it for reference only and is never used to produce this string.
                    </p>
                  ) : (
                    <p data-be11="refused" className="mt-[8px] mb-0 text-[13px] leading-[1.55] text-blocked max-w-[70ch]">
                      This entry is not from the stored official {languageName(selected.language)} text
                      {selected.source?.language ? ` (its source is the ${languageName(selected.source.language)} text)` : ""}. A term is
                      never derived from another language or translated (<WithCodes text="BE-11" />), so it cannot be accepted. Reject it, and extract it again
                      from the {languageName(selected.language)} text.
                    </p>
                  )}
                  <Evidence t={selected} />
                  <dl className="mt-[18px] mb-0 grid grid-cols-1 sm:grid-cols-2 gap-x-[22px]">
                    {[
                      { k: "Entry class", v: label(selected.kind).replace(/^./, (c) => c.toUpperCase()) },
                      // T-1154: the node this entry is decided for; panels of other trees never read it.
                      { k: "Accepted for", v: `${selected.jurisdiction}, and only panels of its own tree` },
                      { k: "Source", v: `${selected.source?.title ?? "No source recorded"}, ${selected.articleRef}` },
                      {
                        k: "Instrument language",
                        v: selected.source?.language
                          ? `${languageName(selected.source.language)} — ${selected.source.language === selected.language ? "extracted, not translated" : "not this term's language"}`
                          : "Unknown",
                      },
                      { k: "Ruleset version", v: selected.rulesetVersion ?? "Not yet in a release" },
                      {
                        k: "Source text",
                        v: selected.source ? `${selected.source.celex ?? selected.source.kind}, retrieved ${day(selected.source.retrievedAt)}` : "—",
                      },
                      { k: "English reference only", v: selected.englishReference ?? "None recorded" },
                    ].map((f) => (
                      <div key={f.k} className="border-t border-rule py-[10px]">
                        <dt className="m-0 font-mono text-[9.5px] tracking-[0.12em] uppercase text-n600">{f.k}</dt>
                        <dd data-fact={f.k} className="mt-[4px] mx-0 mb-0 text-[13px] leading-[1.45]">{f.v}</dd>
                      </div>
                    ))}
                  </dl>
                  <div data-region="decision" className="mt-[20px] border-t border-ink pt-[16px] flex flex-wrap gap-[8px] items-center">
                    {/* T-317: Hold is a link to the next entry: it reads, and records nothing (#35). */}
                    <Link
                      href={entryHref(next() ?? selected.id)}
                      onClick={hold}
                      aria-disabled={pending || undefined}
                      data-hold
                      className={cx(
                        "inline-block bg-accent text-paper border-0 font-mono text-[10.5px] tracking-[0.04em] py-[8px] px-[12px] no-underline hover:bg-accent-600",
                        pending && "pointer-events-none opacity-45",
                      )}
                    >
                      HOLD FOR REVIEW
                    </Link>
                    <button
                      type="button"
                      disabled={pending || !acceptable(selected)}
                      onClick={() => decide("accept")}
                      className="bg-transparent text-ink border border-n400 font-mono text-[10.5px] tracking-[0.04em] py-[8px] px-[12px] cursor-pointer hover:border-accent disabled:opacity-45 disabled:cursor-not-allowed"
                    >
                      ACCEPT
                    </button>
                    <button
                      type="button"
                      disabled={pending}
                      onClick={() => decide("reject")}
                      className="bg-transparent text-ink border border-n400 font-mono text-[10.5px] tracking-[0.04em] py-[8px] px-[12px] cursor-pointer hover:border-accent disabled:opacity-45"
                    >
                      REJECT
                    </button>
                    <span className="text-[12px] text-n600">
                      Every decision is stamped with who made it and when, into the same append-only store as a check.
                    </span>
                  </div>
                </div>
              </Blueprint>
            ) : null}
            <p role="status" data-outcome={outcome?.tone ?? ""} className={cx("mt-[12px] mb-0 text-[13px] min-h-[20px]", outcome?.tone === "refused" ? "text-blocked" : "text-n700")}>
              <WithCodes text={outcome?.text ?? ""} />
            </p>

            <div className="mt-[20px] flex items-baseline gap-[12px] border-b border-ink pb-[6px]">
              <h2 className="m-0 font-head text-[17px] font-semibold tracking-[-0.03em]">Double extraction, rule candidates</h2>
              <span className="font-mono text-[10.5px] text-n600">Disagreement routes to a person</span>
            </div>
            {rules.length === 0 ? (
              <p className="mt-[10px] text-[13px] text-n700">No rule candidate is waiting.</p>
            ) : (
              <ul aria-label="Rule candidates" className="mt-[4px] mb-0 p-0 list-none">
                {rules.slice(0, 8).map((r) => (
                  <li key={r.id} className="grid grid-cols-[minmax(0,1fr)_118px] gap-[10px] items-baseline border-b border-rule py-[11px]">
                    <Link href={`/admin/rules#c-${r.id}`} className="text-[13px] text-ink">
                      {r.ruleKey ?? "No rule key"} <span className="font-mono text-[11.5px] text-n600">· {r.article}</span>
                    </Link>
                    <span className={cx("font-mono text-[10px] tracking-[0.06em] text-right", r.agree === true ? "text-clear" : r.agree === false ? "text-action" : "text-na")}>
                      {r.agree === true ? "AGREED" : r.agree === false ? "TO A PERSON" : "SECOND KEY PENDING"}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </main>
  );
}
