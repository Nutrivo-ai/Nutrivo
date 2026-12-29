"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, useSyncExternalStore, useTransition, type FormEvent } from "react";
import { Blueprint, Button, EmptyState, cx } from "@/components/kit";
import type { AcceptedRule, Extraction, FixtureReview, Jurisdiction, LinkableDetector, LinkableTerm, RuleCandidate, WrongExtraction } from "@/lib/admin/reads";
import { languageName } from "@/lib/admin/language";
import { NO_FILTER, contradictionText, pageOfCandidate, queuePage, staleUnsuperseded, type QueueAgreement, type QueueFilter, type QueueStatus } from "@/lib/admin/model";
import { DOMAINS, EFFECT_TYPES, SHAPES, label, type RejectReason } from "@/lib/admin/staff";
import { acceptCandidate, rejectCandidate } from "../actions";
import { ClaimJudgementFields } from "./ClaimJudgement";
import type { TargetHints } from "@/lib/admin/hints";
import { ProposedFixtures } from "./ProposedFixtures";
import { RejectForm } from "./RejectForm";
import { ReviewerHints } from "./ReviewerHints";
import { WrongExtractions } from "./WrongExtractions";
import { AcceptedRules, LinkFields } from "./TermLinks";
import { WithCodes } from "@/components/admin/CodeTip";

// docs/12 "Accepting a rule: the checklist", as the person works through it.
const CHECKLIST = [
  "The excerpt shown is from the stored official text (the sha256 matches ref.sources).",
  "Both extractions agree, or you resolved the difference against the text.",
  "Parameters and units are exactly what the text says; the article reference is exact to the paragraph.",
  "Applicability (species, product class, life stage, market) matches the text, no wider and no narrower.",
  "Dates: effective_from and any sell-through period are set where the act gives them.",
  "Term links (D-31): each linked term is the register entry for what the text requires, with an accepted entry in every language of the markets the rule holds on.",
  "Claim rules (T-217): you enter the labelled examples, each in its printed language, and min_confidence (0.80 unless you change it); never from a model, and never from the evaluation sets.",
  "Fixtures for passed, failed and withheld are confirmed below, and pass (checked again at release).",
];

const field = "block w-full mt-[4px] border border-n400 rounded-control bg-paper py-[6px] px-[8px] text-[13px] text-ink";
const caption = "block font-mono text-[9.5px] tracking-[0.12em] uppercase text-n600";

function ExtractionColumn({ name, x, lang }: { name: string; x: Extraction | null; lang: string | null }) {
  return (
    <div className="border-t border-rule pt-[10px]">
      <p className={caption}><WithCodes text={name} /></p>
      {!x ? (
        <p className="mt-[6px] mb-0 text-[13px] text-n700">Not run yet.</p>
      ) : (
        <>
          <p className="mt-[6px] mb-0 font-mono text-[10.5px] text-n700">
            {x.verified ? "VERBATIM" : "NOT VERBATIM"} · {x.found ? "FOUND" : "NOT FOUND"}
          </p>
          {x.contradictions.length ? (
            <div data-contradictions className="mt-[8px] border-l-2 border-blocked pl-[10px]">
              <p className="m-0 font-mono text-[10px] tracking-[0.08em] uppercase text-blocked">
                Withheld from acceptance: {x.contradictions.length === 1 ? "a contradiction" : `${x.contradictions.length} contradictions`}
              </p>
              <ul className="mt-[4px] mb-0 pl-[16px] text-[12.5px] leading-[1.5] text-n800">
                {x.contradictions.map((c, i) => (
                  <li key={i} data-contradiction={c.reason} lang={lang ?? undefined}>{contradictionText(c)}</li>
                ))}
              </ul>
            </div>
          ) : null}
          <p className="mt-[6px] mb-0 text-[13px]">{x.articleRef ?? "No article reference"}</p>
          <pre className="mt-[6px] mb-0 p-[8px] bg-panel border border-rule font-mono text-[11px] whitespace-pre-wrap break-words">
            {JSON.stringify(x.params ?? {}, null, 2)}
          </pre>
          {x.excerpt ? (
            <blockquote lang={lang ?? undefined} className="mt-[6px] mb-0 mx-0 pl-[10px] border-l-2 border-n400 text-[12.5px] leading-[1.5] text-n800">
              {x.excerpt}
            </blockquote>
          ) : null}
        </>
      )}
    </div>
  );
}

function blockedReason(c: RuleCandidate): string | null {
  if (!c.ruleKey) return "It names no rule key.";
  // T-221: app.accept_candidate refuses it (P0052); it is kept as it is, so nobody needs to reject it.
  if (c.supersededBy) return "A newer extraction of the same text and rule key supersedes it. Review the newer candidate; this one is kept as it is and is never accepted.";
  if (c.agree === null || !c.first || !c.second) return "The second extraction has not run for it yet.";
  if (!c.first.acceptable && !c.second.acceptable) return "Neither extraction is a verified finding with params, article and excerpt.";
  if (!c.source?.storedOfficial) return "Its source is not a stored official text.";
  return null;
}

type Outcome = { tone: "done" | "refused"; text: string; candidate: string } | null;

function onHashChange(changed: () => void) {
  window.addEventListener("hashchange", changed);
  return () => window.removeEventListener("hashchange", changed);
}

function Candidate({ c, nodes, terms, detectors, queued, outcome, setOutcome, hints }: { c: RuleCandidate; nodes: Jurisdiction[]; terms: LinkableTerm[]; detectors: LinkableDetector[]; queued: Set<string>; outcome: Outcome; setOutcome: (o: Outcome) => void; hints?: TargetHints }) {
  const router = useRouter();
  const [pending, start] = useTransition();
  const blocked = blockedReason(c);
  // T-231 handover: a stale row that no newer row supersedes would still be accepted by the database.
  const stale = staleUnsuperseded(c);
  // The links depend on the shape: the existing rule's, or the one chosen for a new rule key.
  const [shape, setShape] = useState<string | null>(c.existingRule?.shape ?? null);

  function accept(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    start(async () => {
      const result = await acceptCandidate(c.id, shape, form);
      if (result.ok) {
        const v = result.value as { rule_key?: string; version?: number } | null;
        setOutcome({ tone: "done", candidate: c.id, text: `Accepted as ${v?.rule_key ?? c.ruleKey} v${v?.version ?? "?"}, with your name and the time.` });
        router.refresh();
      } else setOutcome({ tone: "refused", candidate: c.id, text: result.message });
    });
  }

  function reject(reason: RejectReason, note: string | null) {
    start(async () => {
      const result = await rejectCandidate(c.id, reason, note);
      if (result.ok) {
        const again = (result.value as { extract_again?: boolean } | null)?.extract_again === true;
        const next =
          reason === "not_a_rule" ? "It is not extracted again from this text."
          : again ? "The next extraction run reads the text again with your note. Until then it is listed below."
          : c.supersededBy ? "Its newer extraction is already in the queue or decided."
          : "Its retries are used up, so it is not extracted again and is listed below for a person.";
        setOutcome({ tone: "done", candidate: c.id, text: `Rejected ${c.ruleKey ?? "the candidate"}. ${next}` });
        router.refresh();
      } else setOutcome({ tone: "refused", candidate: c.id, text: result.message });
    });
  }

  const lang = c.source?.language ?? null;
  return (
    <Blueprint as="article" className="py-[18px] px-[20px]">
      <div id={`c-${c.id}`} data-candidate={c.id}>
        <div className="flex flex-wrap items-baseline gap-[10px]">
          <p className="m-0 font-mono text-[10px] tracking-[0.13em] uppercase text-action">
            {c.supersededBy ? "Superseded · " : null}
            {stale ? "Stale · " : null}
            {c.decision === "needs_review" ? "Needs review" : "Pending"} ·{" "}
            {c.agree === true ? "keys agree" : c.agree === false ? "keys disagree, to a person" : "second key pending"}
          </p>
          <span className="flex-1" />
          <span className="font-mono text-[10px] text-n600">{c.createdAt.slice(0, 10)}</span>
        </div>
        <h2 className="mt-[8px] mb-0 font-head text-[20px] font-semibold tracking-[-0.02em] break-all">{c.ruleKey ?? "No rule key"}</h2>
        <p className="mt-[4px] mb-0 text-[13px] text-n700">
          {c.article} · {c.source ? `${c.source.title} (${c.source.celex ?? c.source.kind}, ${languageName(c.source.language)})` : "No source"}
          {c.existingRule ? ` · existing rule: ${c.existingRule.title}` : " · new rule key"}
        </p>
        <div className="mt-[12px] grid grid-cols-1 lg:grid-cols-2 gap-[18px]">
          <ExtractionColumn name="First key (K01)" x={c.first} lang={lang} />
          <ExtractionColumn name="Second key (K02)" x={c.second} lang={lang} />
        </div>
        {/* T-224: only once both keys have run (the page passes none otherwise, and this checks again), and only on a
            candidate that can still be accepted: never on a blocked or superseded one. */}
        {c.first && c.second && !blocked ? <ReviewerHints hints={hints} /> : null}

        {stale ? (
          <p data-stale="re-extraction-withheld" className="mt-[14px] mb-0 border-l-2 border-action pl-[10px] text-[13px] text-n800">
            <span className="font-mono text-[10px] tracking-[0.08em] uppercase text-action">Stale: re-extraction withheld, review before accepting · </span>
            Its first extraction was stored before the contradiction check (T-231), so the next run should have replaced it
            with a newer row. No newer row supersedes it: the re-extraction was withheld or has not run. Read the stored text
            again before accepting, or reject it as a wrong extraction, so the next run extracts it again.
          </p>
        ) : null}
        {blocked ? (
          <p data-blocked="true" data-superseded-by={c.supersededBy ?? undefined} className="mt-[14px] mb-0 text-[13px] text-n700">
            <span className="font-mono text-[10px] tracking-[0.08em] uppercase text-action">
              {c.supersededBy ? "Superseded, not accepted · " : "Cannot be accepted yet · "}
            </span>
            {blocked}
            {c.supersededBy && queued.has(c.supersededBy) ? (
              <>
                {" "}
                <a href={`/admin/rules#c-${c.supersededBy}`} className="underline">Go to the newer candidate</a>
              </>
            ) : null}
          </p>
        ) : (
          <form onSubmit={accept} className="mt-[14px] border-t border-ink pt-[12px] grid grid-cols-1 md:grid-cols-2 gap-[12px]">
            <fieldset className="m-0 p-0 border-0 md:col-span-2">
              <legend className={caption}>Accept from the extraction you checked against the text</legend>
              <div className="mt-[6px] flex gap-[18px] text-[13px]">
                {(["first", "second"] as const).map((u) => (
                  <label key={u} className="flex items-center gap-[6px]">
                    <input type="radio" name="use" value={u} required disabled={!(u === "first" ? c.first : c.second)?.acceptable} />
                    {u === "first" ? "First key" : "Second key"}
                  </label>
                ))}
              </div>
            </fieldset>
            {c.existingRule ? (
              <p className="m-0 md:col-span-2 text-[13px] text-n700">
                The rule keeps its shape ({label(c.existingRule.shape)}), domain ({label(c.existingRule.domain)}) and node ({c.existingRule.nodeId}).
              </p>
            ) : (
              <>
                <label className="text-[13px] md:col-span-2">
                  <span className={caption}>Title</span>
                  <input name="title" required className={field} />
                </label>
                <label className="text-[13px]">
                  <span className={caption}>Shape</span>
                  <select name="shape" required defaultValue="" onChange={(e) => setShape(e.target.value || null)} className={field}>
                    <option value="" disabled>Choose</option>
                    {SHAPES.map((s) => <option key={s} value={s}>{label(s)}</option>)}
                  </select>
                </label>
                <label className="text-[13px]">
                  <span className={caption}>Domain</span>
                  <select name="domain" required defaultValue="" className={field}>
                    <option value="" disabled>Choose</option>
                    {DOMAINS.map((d) => <option key={d} value={d}>{label(d)}</option>)}
                  </select>
                </label>
                <label className="text-[13px]">
                  <span className={caption}>Held on node</span>
                  <select name="node" required defaultValue="" className={field}>
                    <option value="" disabled>Choose</option>
                    {nodes.map((n) => <option key={n.id} value={n.id}>{n.id} · {n.name}</option>)}
                  </select>
                </label>
              </>
            )}
            <label className="text-[13px] md:col-span-2">
              <span className={caption}>Applicability (docs/05 predicate, no wider and no narrower than the text)</span>
              <textarea name="applicability" required rows={3} placeholder='{"all": [{"eq": ["species", "dog"]}]}' className={cx(field, "font-mono")} />
            </label>
            <div className="md:col-span-2">
              <LinkFields shape={shape} terms={terms} detectors={detectors} />
            </div>
            {shape === "claim_judgement" ? (
              <div className="md:col-span-2">
                <ClaimJudgementFields shape={shape} lang={lang} />
              </div>
            ) : null}
            <label className="text-[13px]">
              <span className={caption}><WithCodes text="Effect of the change (BE-09)" /></span>
              <select name="effect_type" required defaultValue="" className={field}>
                <option value="" disabled>Choose</option>
                {EFFECT_TYPES.map((e) => <option key={e} value={e}>{label(e)}</option>)}
              </select>
            </label>
            <span />
            <label className="text-[13px]">
              <span className={caption}>Effective from</span>
              <input type="date" name="effective_from" className={field} />
            </label>
            <label className="text-[13px]">
              <span className={caption}>Sell-through until</span>
              <input type="date" name="sell_through_until" className={field} />
            </label>
            <div className="md:col-span-2 flex flex-wrap items-center gap-[8px]">
              <Button type="submit" variant="primary" disabled={pending}>Accept this rule version</Button>
              <span className="text-[12px] text-n600">Recorded as accepted by you, now. An accepted version is never changed.</span>
            </div>
          </form>
        )}
        <div className="mt-[10px] flex flex-wrap items-center gap-[8px]">
          <RejectForm pending={pending} onReject={reject} />
          {outcome?.candidate === c.id && outcome.tone === "refused" ? <p className="m-0 text-[13px] text-blocked"><WithCodes text={outcome.text} /></p> : null}
        </div>
      </div>
    </Blueprint>
  );
}

export function RuleQueue({ candidates, nodes, terms, detectors, rules, fixtures, rejected = [], hints = {} }: { candidates: RuleCandidate[]; nodes: Jurisdiction[]; terms: LinkableTerm[]; detectors: LinkableDetector[]; rules: AcceptedRule[]; fixtures: FixtureReview[]; rejected?: WrongExtraction[]; hints?: Record<string, TargetHints> }) {
  // Page-level, so the outcome stays on screen after a decided candidate leaves the queue.
  const [outcome, setOutcome] = useState<Outcome>(null);
  const queued = new Set(candidates.map((c) => c.id));
  // T-233: 25 cards a page, filtered by rule key, status and agreement (staging QA 17 Dec 2026: all ~100 at once).
  const [filter, setFilter] = useState<QueueFilter>(NO_FILTER);
  const [page, setPage] = useState(1);
  const top = useRef<HTMLDivElement>(null);
  const shown = queuePage(candidates, filter, page);
  const filtered = filter.key.trim() !== "" || filter.status !== "all" || filter.agreement !== "all";

  function refine(change: Partial<QueueFilter>) {
    setFilter((f) => ({ ...f, ...change }));
    setPage(1);
  }
  function turn(to: number) {
    setPage(to);
    top.current?.scrollIntoView({ block: "start" });
  }

  // A #c-<id> link (the term queue's list, "Go to the newer candidate") opens the page that holds the card, clearing
  // the filters when they hide it. The hash is read as an external store and applied once per change, during render.
  const hash = useSyncExternalStore(onHashChange, () => window.location.hash, () => "");
  const [applied, setApplied] = useState("");
  if (hash !== applied) {
    setApplied(hash);
    const id = /^#c-(.+)$/.exec(hash)?.[1];
    if (id && candidates.some((c) => c.id === id)) {
      let at = pageOfCandidate(candidates, filter, id);
      if (at === null) {
        setFilter(NO_FILTER);
        at = pageOfCandidate(candidates, NO_FILTER, id);
      }
      setPage(at ?? 1);
    }
  }
  useEffect(() => {
    const id = /^#c-(.+)$/.exec(applied)?.[1];
    if (id) document.getElementById(`c-${id}`)?.scrollIntoView({ block: "start" });
  }, [applied]);

  return (
    <main id="main" className="flex-1 min-w-0 pt-[24px] px-[16px] md:px-[26px] pb-[48px]">
      <p role="status" data-said="rules" data-tone={outcome?.tone ?? ""} className={cx("mt-0 mb-[12px] text-[13px] min-h-[20px]", outcome?.tone === "refused" ? "text-blocked" : "text-n700")}>
        <WithCodes text={outcome?.text ?? ""} />
      </p>
      <div className="grid grid-cols-1 xl:grid-cols-[minmax(0,1fr)_300px] gap-[22px] items-start">
        <div ref={top} className="flex flex-col gap-[18px] min-w-0 scroll-mt-[16px]">
          {candidates.length > 0 ? (
            <div data-region="queue-filters" role="search" aria-label="Filter the rule queue" className="border border-rule bg-panel py-[12px] px-[14px] grid grid-cols-1 md:grid-cols-[minmax(0,1fr)_180px_200px] gap-[12px] items-end">
              <label className="text-[13px]">
                <span className={caption}>Rule key contains</span>
                <input type="search" value={filter.key} onChange={(e) => refine({ key: e.target.value })} placeholder="EU.767" className={field} />
              </label>
              <label className="text-[13px]">
                <span className={caption}>Status</span>
                <select value={filter.status} onChange={(e) => refine({ status: e.target.value as QueueStatus })} className={field}>
                  <option value="all">Any status</option>
                  <option value="pending">Pending</option>
                  <option value="needs_review">Needs review</option>
                  <option value="superseded">Superseded</option>
                </select>
              </label>
              <label className="text-[13px]">
                <span className={caption}>Agreement</span>
                <select value={filter.agreement} onChange={(e) => refine({ agreement: e.target.value as QueueAgreement })} className={field}>
                  <option value="all">Any agreement</option>
                  <option value="agree">Keys agree</option>
                  <option value="disagree">Keys disagree</option>
                  <option value="second_pending">Second key pending</option>
                </select>
              </label>
              <p data-said="queue-count" aria-live="polite" className="m-0 md:col-span-3 text-[12.5px] text-n700">
                {shown.total === 0
                  ? `No candidate matches these filters (${candidates.length} in the queue).`
                  : `Showing ${shown.from}–${shown.to} of ${shown.total}${filtered ? ` matching (${candidates.length} in the queue)` : " candidates"}.`}
              </p>
            </div>
          ) : null}
          {candidates.length === 0 ? (
            <EmptyState
              where="QUEUE · RULES"
              title="No rule candidate is waiting"
              body={<WithCodes text="Candidates appear here after the K01 and K02 extractions have read a stored official text. Nothing becomes a rule without a person's acceptance." />}
            />
          ) : (
            <>
              {shown.total === 0 ? (
                <div className="flex flex-wrap items-center gap-[10px] text-[13px] text-n700">
                  <p className="m-0">Nothing on this page: the filters hide every candidate.</p>
                  <Button variant="secondary" onClick={() => refine(NO_FILTER)}>Clear the filters</Button>
                </div>
              ) : (
                shown.items.map((c) => <Candidate key={c.id} c={c} nodes={nodes} terms={terms} detectors={detectors} queued={queued} outcome={outcome} setOutcome={setOutcome} hints={hints[c.id]} />)
              )}
              {shown.pages > 1 ? (
                <nav aria-label="Rule queue pages" data-region="queue-pages" className="flex flex-wrap items-center gap-[10px]">
                  <Button variant="secondary" disabled={shown.page <= 1} onClick={() => turn(shown.page - 1)}>Previous page</Button>
                  <span className="font-mono text-[11px] text-n700">Page {shown.page} of {shown.pages}</span>
                  <Button variant="secondary" disabled={shown.page >= shown.pages} onClick={() => turn(shown.page + 1)}>Next page</Button>
                </nav>
              ) : null}
            </>
          )}
          <WrongExtractions rejected={rejected} />
          <AcceptedRules rules={rules} terms={terms} detectors={detectors} />
          <ProposedFixtures reviews={fixtures} />
        </div>
        <aside className="border border-rule bg-panel py-[14px] px-[16px]">
          <p className="m-0 font-mono text-[10px] tracking-[0.12em] uppercase text-n600">Accepting a rule: the checklist</p>
          <ul className="mt-[6px] mb-0 pl-[16px] text-[12.5px] leading-[1.5] text-n700">
            {CHECKLIST.map((item) => <li key={item} className="mt-[6px]"><WithCodes text={item} /></li>)}
          </ul>
        </aside>
      </div>
    </main>
  );
}
