"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, useTransition, type ReactNode } from "react";
import { Blueprint, EmptyState, cx } from "@/components/kit";
import type { DetectorCandidate, DetectorRead, LinkableDetector } from "@/lib/admin/reads";
import { languageName } from "@/lib/admin/language";
import { DETECTOR_KINDS, detectorBlocked, label } from "@/lib/admin/staff";
import { decideDetector } from "../actions";
import { WithCodes } from "@/components/admin/CodeTip";

// D-46: a detector is accepted reference data, never a code path or model output. The params shown are what both keys
// extracted from the stored text (they must agree, or nothing is stored); only a person's click here accepts one.

const pad = (n: number) => String(n).padStart(2, "0");
const day = (iso: string | null) => (iso ? iso.slice(0, 10) : "—");
const caption = "m-0 font-mono text-[9.5px] tracking-[0.12em] uppercase text-n600";
const json = (v: unknown) => JSON.stringify(v, null, 1).replace(/\n\s*/g, " ");
const languageOf = (l: string | null) => (l ? `${languageName(l)} (${l.toUpperCase()})` : "Language-neutral");

function Item({ on, onClick, children, ...rest }: { on: boolean; onClick: () => void; className: string; "data-detector-id": string; children: ReactNode }) {
  return on ? (
    <div aria-current="true" {...rest}>
      {children}
    </div>
  ) : (
    <button type="button" onClick={onClick} {...rest}>
      {children}
    </button>
  );
}

function KeyRead({ name, read, lang }: { name: string; read: DetectorRead | null; lang: string | null }) {
  return (
    <div data-key-read={name} className="border-t border-rule py-[10px] min-w-0">
      <p className={caption}><WithCodes text={name} /></p>
      {read ? (
        <>
          <p className="mt-[4px] mb-0 text-[12.5px] text-n700">
            {read.verified ? "Verified against the stored text" : "Not verified against the stored text"}
            {read.articleRef ? ` · ${read.articleRef}` : ""}
            {read.promptVersion ? ` · ${read.promptVersion}` : ""}
          </p>
          <p className="mt-[4px] mb-0 font-mono text-[11.5px] break-all">{read.kind ?? "—"} · {json(read.params)}</p>
          {read.excerpt ? (
            <blockquote lang={lang ?? undefined} className="mt-[6px] mb-0 mx-0 border-l-2 border-rule pl-[10px] text-[12.5px] leading-[1.5] text-n700">
              {read.excerpt}
            </blockquote>
          ) : null}
        </>
      ) : (
        <p className="mt-[4px] mb-0 text-[12.5px] text-n700">Not recorded.</p>
      )}
    </div>
  );
}

type Outcome = { tone: "done" | "refused"; text: string } | null;

export function DetectorQueue({ candidates, accepted, initial }: { candidates: DetectorCandidate[]; accepted: LinkableDetector[]; initial: string | null }) {
  const router = useRouter();
  const [selectedId, setSelectedId] = useState<string | null>(initial ?? candidates[0]?.id ?? null);
  const [outcome, setOutcome] = useState<Outcome>(null);
  const [pending, start] = useTransition();
  const index = Math.max(0, candidates.findIndex((d) => d.id === selectedId));
  const selected = candidates[index] ?? null;
  const blocked = selected ? detectorBlocked(selected) : null;

  const next = () => candidates[(index + 1) % candidates.length]?.id ?? null;
  const name = (d: DetectorCandidate) => `${d.detectorKey} (${d.language ? d.language.toUpperCase() : "any language"}) for ${d.jurisdiction}`;

  function decide(decision: "accept" | "reject") {
    if (!selected) return;
    const after = candidates.length > 1 ? next() : null;
    start(async () => {
      const result = await decideDetector(selected.id, selected.jurisdiction, decision, null);
      if (result.ok) {
        setOutcome({
          tone: "done",
          text: `${decision === "accept" ? "Accepted" : "Rejected"}: ${name(selected)}. The decision is recorded with your name.${
            decision === "accept" ? " Link it to its rule in the rule review queue." : ""
          }`,
        });
        setSelectedId(after);
        router.refresh();
      } else {
        setOutcome({ tone: "refused", text: result.message });
      }
    });
  }

  function hold() {
    if (!selected) return;
    // As the term queue (#35 question 3): holding writes nothing. The detector stays a candidate and the queue moves on.
    setOutcome({ tone: "done", text: `Held for review: ${name(selected)} stays in the queue as a candidate. Nothing was recorded.` });
    setSelectedId(next());
  }

  return (
    <main id="main" className="flex-1 min-w-0 pt-[24px] px-[16px] md:px-[26px] pb-[48px]">
      <p role="status" data-outcome={outcome?.tone ?? ""} className={cx("mt-0 mb-[12px] text-[13px] min-h-[20px]", outcome?.tone === "refused" ? "text-blocked" : "text-n700")}>
        <WithCodes text={outcome?.text ?? ""} />
      </p>
      {candidates.length === 0 ? (
        <div className="max-w-[640px]">
          <EmptyState
            where="QUEUE · DETECTORS"
            title="No detector is waiting for acceptance"
            body={<WithCodes text="Detector candidates appear here once both extractions (K01 and K02) have read the same kind and params from a stored official text. Nothing is accepted without a person." />}
            aside="Accepted detectors are linked to their rule in the rule review queue."
          />
          <p className="mt-[12px] font-mono text-[10.5px]">
            <Link href="/admin/rules">Open the rule review queue →</Link>
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-[minmax(220px,280px)_minmax(0,646px)] gap-[22px] items-start">
          <div>
            <p className="m-0 mb-[10px] font-mono text-[10px] tracking-[0.13em] uppercase text-n600">Queue · internal</p>
            <ul aria-label="Candidate detectors" className="m-0 p-0 list-none border border-ink">
              {candidates.map((d) => {
                const on = d.id === selected?.id;
                return (
                  <li key={d.id} className="border-b border-rule">
                    {/* The detector on show is not a control: choosing it again would do nothing. */}
                    <Item
                      on={on}
                      data-detector-id={d.id}
                      onClick={() => setSelectedId(d.id)}
                      className={cx("block w-full text-left border-0 py-[10px] px-[12px] text-ink", on ? "bg-accent-100" : "bg-transparent cursor-pointer hover:bg-panel")}
                    >
                      <span className="flex items-baseline gap-[8px]">
                        <span className={cx("flex-1 font-mono text-[12.5px] leading-[1.55] break-all", on ? "font-semibold" : "font-normal")}>{d.detectorKey}</span>
                        <span data-node={d.jurisdiction} className={cx("font-mono text-[9.5px]", on ? "text-n700" : "text-n600")}>
                          {d.language ? d.language.toUpperCase() : "ANY"} · {d.jurisdiction}
                        </span>
                      </span>
                      <span className={cx("block mt-[3px] font-mono text-[9.5px] tracking-[0.06em] uppercase", on ? "text-n700" : "text-n600")}>{label(d.kind)}</span>
                    </Item>
                  </li>
                );
              })}
            </ul>
          </div>

          <div>
            {selected ? (
              <Blueprint className="relative py-[20px] px-[22px]">
                <div data-detector-detail={selected.id}>
                  <div className="flex items-baseline gap-[10px]">
                    <p className="m-0 font-mono text-[10px] tracking-[0.13em] uppercase text-action">
                      {label(selected.kind)} · extracted, awaiting acceptance
                    </p>
                    <span className="flex-1" />
                    <span className="font-mono text-[10px] text-n600">
                      CANDIDATE {pad(index + 1)} OF {pad(candidates.length)}
                    </span>
                  </div>
                  <h2 className="mt-[10px] mb-0 font-head text-[26px] font-semibold leading-[1.15] tracking-[-0.03em] break-all">{selected.detectorKey}</h2>
                  <p className="mt-[8px] mb-0 text-[13px] leading-[1.55] text-n700 max-w-[70ch]">
                    {DETECTOR_KINDS[selected.kind] ?? label(selected.kind)}. The params are what both extractions read from the stored text;
                    the engine&rsquo;s fixed evaluator for this kind uses them once a person accepts the detector.
                  </p>
                  {blocked ? (
                    <p data-detector-blocked className="mt-[8px] mb-0 text-[13px] leading-[1.55] text-blocked max-w-[70ch]">{blocked}</p>
                  ) : null}
                  <dl className="mt-[18px] mb-0 grid grid-cols-1 sm:grid-cols-2 gap-x-[22px]">
                    {[
                      { k: "Params", v: json(selected.params), mono: true },
                      { k: "Language", v: languageOf(selected.language) },
                      // T-1154: the node this detector is decided for; panels of other trees never read it.
                      { k: "Accepted for", v: `${selected.jurisdiction}, and only panels of its own tree` },
                      { k: "Source", v: `${selected.source?.title ?? "No source recorded"}, ${selected.articleRef}` },
                      {
                        k: "Source text",
                        v: selected.source
                          ? `${selected.source.celex ?? selected.source.kind}, ${languageOf(selected.source.language)}, retrieved ${day(selected.source.retrievedAt)}${
                              selected.source.storedOfficial ? "" : " · not a stored official text"
                            }`
                          : "—",
                      },
                    ].map((f) => (
                      <div key={f.k} className="border-t border-rule py-[10px] min-w-0">
                        <dt className={caption}>{f.k}</dt>
                        <dd data-fact={f.k} className={cx("mt-[4px] mx-0 mb-0 text-[13px] leading-[1.45]", f.mono && "font-mono text-[12px] break-all")}>{f.v}</dd>
                      </div>
                    ))}
                  </dl>
                  <div className="border-t border-rule py-[10px]">
                    <p className={caption}>Verbatim excerpt · {selected.articleRef}</p>
                    <blockquote
                      data-fact="Excerpt"
                      lang={selected.source?.language ?? undefined}
                      className="mt-[6px] mb-0 mx-0 border-l-2 border-ink pl-[12px] text-[13.5px] leading-[1.55] max-w-[70ch]"
                    >
                      {selected.excerpt}
                    </blockquote>
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-[22px]">
                    <KeyRead name="First key (K01)" read={selected.first} lang={selected.source?.language ?? null} />
                    <KeyRead name="Second key (K02)" read={selected.second} lang={selected.source?.language ?? null} />
                  </div>
                  <div data-region="decision" className="mt-[20px] border-t border-ink pt-[16px] flex flex-wrap gap-[8px] items-center">
                    <button
                      type="button"
                      disabled={pending}
                      onClick={hold}
                      className="bg-accent text-paper border-0 font-mono text-[10.5px] tracking-[0.04em] py-[8px] px-[12px] cursor-pointer hover:bg-accent-600 disabled:opacity-45"
                    >
                      HOLD FOR REVIEW
                    </button>
                    <button
                      type="button"
                      disabled={pending || blocked !== null}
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
                    <span className="text-[12px] text-n600">Every decision is stamped with who made it and when, and is never changed.</span>
                  </div>
                </div>
              </Blueprint>
            ) : null}
          </div>
        </div>
      )}

      <section aria-labelledby="accepted-detectors" className="mt-[28px] max-w-[948px]">
        <div className="flex items-baseline gap-[12px] border-b border-ink pb-[6px]">
          <h2 id="accepted-detectors" className="m-0 font-head text-[17px] font-semibold tracking-[-0.03em]">Accepted detectors</h2>
          <span className="font-mono text-[10.5px] text-n600">Linked to a mandatory particular in the rule review queue</span>
        </div>
        {accepted.length === 0 ? (
          <p className="mt-[10px] text-[13px] text-n700"><WithCodes text="No detector is accepted yet. A rule that links none stays withheld (data_missing)." /></p>
        ) : (
          <ul aria-label="Accepted detectors" className="mt-[4px] mb-0 p-0 list-none">
            {accepted.map((d) => (
              <li key={d.detectorKey} data-accepted-detector={d.detectorKey} className="grid grid-cols-[minmax(0,1fr)_auto] gap-[10px] items-baseline border-b border-rule py-[10px]">
                <span className="font-mono text-[12.5px] break-all">
                  {d.detectorKey} <span className="text-n600">· {label(d.kind)}</span>
                </span>
                <span className="font-mono text-[10px] tracking-[0.06em] text-n700">
                  {d.languages.map((l) => (l ? l.toUpperCase() : "ANY")).join(", ")}
                </span>
              </li>
            ))}
          </ul>
        )}
        <p className="mt-[12px] font-mono text-[10.5px]">
          <Link href="/admin/rules">Link detectors in the rule review queue →</Link>
        </p>
      </section>
    </main>
  );
}
