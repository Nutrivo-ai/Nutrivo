import { QUOTE_STATUS, type TargetHints } from "@/lib/admin/hints";
import { WithCodes } from "@/components/admin/CodeTip";

const caption = "block font-mono text-[9.5px] tracking-[0.12em] uppercase text-n600";

// T-224 (D-45): a collapsed section inside the candidate card, shown only once both K01 and K02 have run. Nutrion is a
// research input, never a source: nothing here can be accepted, and the person accepts only from the extractions
// above, checked against Nutrivo's stored text.
export function ReviewerHints({ hints }: { hints: TargetHints | null | undefined }) {
  if (!hints) return null;
  const at = hints.checked_against;
  return (
    <details data-hints="nutrion" className="mt-[14px] border-t border-rule pt-[10px]">
      <summary className="cursor-pointer text-[12.5px] text-ink underline">Reviewer hints (Nutrion, non-authoritative)</summary>
      <p className="mt-[6px] mb-0 text-[12.5px] text-n700">
        Research input only (<WithCodes text="D-45" />): not a source, not content and never a verdict input. Accept only from an extraction
        above, checked against the stored text. Quotes are checked against the English text only
        {at ? ` (${at.celex ?? "stored text"}, sha256 ${at.sha256?.slice(0, 12) ?? "unknown"}…)` : ", and none is stored yet"}, whatever the
        language of this candidate.
      </p>
      <ul className="mt-[8px] mb-0 pl-0 list-none flex flex-col gap-[10px]">
        {hints.hints.map((h) => (
          <li key={h.hint} className="border-l-2 border-n400 pl-[10px]">
            <p className={caption}>hint: {h.hint}</p>
            <p className="mt-[4px] mb-0 font-mono text-[10.5px] text-n700" data-quote-status={h.quote.status}>
              {QUOTE_STATUS[h.quote.status]}
              {h.quote.found_in?.length ? ` · ${h.quote.found_in.join(", ")}` : ""}
              {h.quote.reason && h.quote.status !== "verbatim" ? ` · ${h.quote.reason.replace(/_/g, " ")}` : ""}
            </p>
            {h.quote.text ? (
              <blockquote lang={h.quote.language} className="mt-[4px] mb-0 mx-0 text-[12.5px] leading-[1.5] text-n800">
                {h.quote.text}
              </blockquote>
            ) : null}
            {h.conflict_notes.map((n) => (
              <p key={n.field} className="mt-[4px] mb-0 text-[12.5px] text-n700">
                <span className="font-mono text-[10.5px]">Conflict on {n.field}.</span>
                {n.encoder_note ? ` Encoder: ${n.encoder_note}` : ""}
                {n.verifier_note ? ` Verifier: ${n.verifier_note}` : ""}
              </p>
            ))}
            {h.report_notes.map((n, i) => (
              <p key={`${n.file}-${i}`} className="mt-[4px] mb-0 text-[12.5px] text-n700">
                <span className="font-mono text-[10.5px]">{n.file}:</span> {n.text}
              </p>
            ))}
          </li>
        ))}
      </ul>
    </details>
  );
}
