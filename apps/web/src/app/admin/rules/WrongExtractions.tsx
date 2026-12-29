import type { WrongExtraction } from "@/lib/admin/reads";
import { languageName } from "@/lib/admin/language";

function List({ region, title, text, rows }: { region: "spent" | "waiting"; title: string; text: string; rows: WrongExtraction[] }) {
  if (!rows.length) return null;
  return (
    <section data-region={`${region}-extractions`} aria-labelledby={`${region}-title`} className="border border-rule bg-panel py-[14px] px-[16px]">
      <h2 id={`${region}-title`} className="m-0 font-head text-[18px] font-semibold tracking-[-0.02em]">{title}</h2>
      <p className="mt-[4px] mb-0 text-[13px] text-n700">{text}</p>
      <ul className="mt-[10px] mb-0 pl-[16px] text-[13px] leading-[1.5]">
        {rows.map((x) => (
          <li key={x.id} {...{ [`data-${region}`]: x.id }} className="mt-[6px]">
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

/**
 * Rule keys people rejected as wrongly extracted, with no newer candidate: those whose retries are spent, which only a
 * person can move on, and those the next run extracts again. A retry that finds nothing usable writes no candidate, so
 * its key stays in the second list and never drops out of sight.
 */
export function WrongExtractions({ rejected }: { rejected: WrongExtraction[] }) {
  return (
    <>
      <List region="spent" title="Needs a person: extracted wrongly three times" rows={rejected.filter((x) => !x.again)}
        text="No run extracts these again from the same text. Correct what the target asks for in content/candidates and give it a new rule key." />
      <List region="waiting" title="Waiting to be extracted again" rows={rejected.filter((x) => x.again)}
        text="The next extraction run reads these again with the note. If one is still here after a run, that run found nothing usable or did not include it: its report says which." />
    </>
  );
}
