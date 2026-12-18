// T-233: an internal code (K01, BE-10, D-31, data_missing) with its one-line tooltip, shown on hover and on keyboard
// focus. The line is drawn from data-tip by CSS and given to assistive technology as the code's description, so the
// text around the code (a status line, a refusal) reads exactly as before.
import type { ReactNode } from "react";
import { CODES, splitCodes } from "@/lib/admin/codes";

const TIP =
  "relative inline-block border-b border-dotted border-current cursor-help no-underline focus:outline focus:outline-1 focus:outline-accent " +
  "after:content-[attr(data-tip)] after:hidden hover:after:block focus:after:block after:absolute after:left-0 after:top-full after:z-20 " +
  "after:mt-[4px] after:w-max after:max-w-[320px] after:bg-ink after:text-paper after:py-[5px] after:px-[8px] after:font-head " +
  "after:text-[12px] after:leading-[1.4] after:normal-case after:tracking-normal after:font-normal after:whitespace-normal";

export function CodeTip({ code, children }: { code: string; children?: ReactNode }) {
  const line = CODES[code];
  if (!line) return <>{children ?? code}</>;
  return (
    <abbr tabIndex={0} data-code={code} data-tip={line} aria-description={line} className={TIP}>
      {children ?? code}
    </abbr>
  );
}

/** Plain text with every known code in it given its tooltip. */
export function WithCodes({ text }: { text: string }) {
  return <>{splitCodes(text).map((p, i) => (p.code ? <CodeTip key={i} code={p.text} /> : p.text))}</>;
}
