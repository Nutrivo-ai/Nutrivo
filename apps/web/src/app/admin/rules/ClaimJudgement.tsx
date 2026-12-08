"use client";

import { useState } from "react";
import { Button, cx } from "@/components/kit";
import { LANGUAGES, languageName } from "@/lib/admin/language";
import { CLAIM_LABELS, DEFAULT_MIN_CONFIDENCE, label } from "@/lib/admin/staff";

// T-217 (issue 427, founder decision of 7 Dec 2026): the act prints a claim rule's question and criteria, not its labelled
// examples or confidence threshold. The accepting person enters both here, never a model; the fields are named as
// judgementFromForm reads them, and private.check_claim_judgement checks them again.

const field = "block w-full mt-[4px] border border-n400 rounded-control bg-paper py-[6px] px-[8px] text-[13px] text-ink";
const caption = "block font-mono text-[9.5px] tracking-[0.12em] uppercase text-n600";

export function ClaimJudgementFields({ shape, lang }: { shape: string | null; lang: string | null }) {
  // Row ids only, so a removed row keeps the others' typed values.
  const [rows, setRows] = useState<number[]>([0]);
  const [next, setNext] = useState(1);
  if (shape !== "claim_judgement") return null;
  return (
    <fieldset data-judgement="claim_judgement" className="m-0 p-0 border-0 flex flex-col gap-[10px]">
      <legend className={caption}>Model judgement: entered by you, never by a model (T-217)</legend>
      <p className="m-0 text-[12px] text-n600">
        The act gives the question and criteria. You give the labelled examples, each in the language it is printed in,
        and the confidence below which the model&apos;s answer is withheld, never passed. A panel language with no example
        of its own is not judged. Keep these apart from the evaluation sets.
      </p>
      <label className="text-[13px] max-w-[220px]">
        <span className={caption}>min_confidence</span>
        <input type="number" name="min_confidence" required min={0.01} max={1} step={0.01}
               defaultValue={DEFAULT_MIN_CONFIDENCE.toFixed(2)} className={cx(field, "font-mono")} />
      </label>
      <div className="flex flex-col gap-[8px]">
        {rows.map((id, i) => (
          <div key={id} data-example-row className="grid grid-cols-1 md:grid-cols-[160px_minmax(0,1fr)_160px_auto] gap-[8px] items-end">
            <label className="text-[13px]">
              <span className={caption}>Example {i + 1} · printed language</span>
              <select name={`example_lang.${id}`} required={i === 0} defaultValue={lang ?? ""} className={field}>
                <option value="" disabled>Choose</option>
                {LANGUAGES.map((l) => <option key={l} value={l}>{l} · {languageName(l)}</option>)}
              </select>
            </label>
            <label className="text-[13px]">
              <span className={caption}>Text exactly as printed</span>
              <input name={`example_text.${id}`} required={i === 0} className={field} />
            </label>
            <label className="text-[13px]">
              <span className={caption}>Label</span>
              <select name={`example_label.${id}`} required={i === 0} defaultValue="" className={field}>
                <option value="" disabled>Choose</option>
                {CLAIM_LABELS.map((l) => <option key={l} value={l}>{label(l)}</option>)}
              </select>
            </label>
            <Button variant="secondary" disabled={rows.length === 1} onClick={() => setRows(rows.filter((r) => r !== id))}
                    aria-label={`Remove example ${i + 1}`}>Remove</Button>
          </div>
        ))}
      </div>
      <div>
        <Button variant="secondary" onClick={() => { setRows([...rows, next]); setNext(next + 1); }}>Add an example</Button>
      </div>
    </fieldset>
  );
}
