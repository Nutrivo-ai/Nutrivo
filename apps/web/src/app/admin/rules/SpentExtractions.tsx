import type { SpentExtraction } from "@/lib/admin/reads";
import { languageName } from "@/lib/admin/language";

/** Rule keys people rejected as wrongly extracted until the retries were spent: only a person can move them on. */
export function SpentExtractions({ spent }: { spent: SpentExtraction[] }) {
  if (!spent.length) return null;
  return (
    <section data-region="spent-extractions" aria-labelledby="spent-title" className="border border-rule bg-panel py-[14px] px-[16px]">
      <h2 id="spent-title" className="m-0 font-head text-[18px] font-semibold tracking-[-0.02em]">Needs a person: extracted wrongly three times</h2>
      <p className="mt-[4px] mb-0 text-[13px] text-n700">
        No run extracts these again from the same text. Correct what the target asks for in content/candidates and give it a new rule key.
      </p>
      <ul className="mt-[10px] mb-0 pl-[16px] text-[13px] leading-[1.5]">
        {spent.map((x) => (
          <li key={x.id} data-spent={x.id} className="mt-[6px]">
            <span className="font-mono text-[12px] break-all">{x.ruleKey ?? "No rule key"}</span> · {x.article}
            {x.source ? ` · ${x.source.celex ?? x.source.kind}, ${languageName(x.source.language)}` : ""}
            {x.decidedAt ? ` · rejected ${x.decidedAt.slice(0, 10)}` : ""}
            {x.note ? <span className="block text-n700">Last note: {x.note}</span> : null}
          </li>
        ))}
      </ul>
    </section>
  );
}
