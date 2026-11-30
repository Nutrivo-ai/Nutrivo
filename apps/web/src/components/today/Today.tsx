"use client";

import { ButtonLink, StateGlyph, cx } from "@/components/kit";
import { PROVENANCE_LABEL, STATE_TEXT, type VerdictState } from "@/components/kit/states";
import { useShell } from "@/components/shell/context";
import { roleAllows, type Role } from "@/lib/shell/routes";
import { ITEMS_SHOWN, plural, type ItemKind, type MarketCard, type TodayItem, type TodayModel } from "@/lib/today/model";

const MONO = "font-mono text-[10.5px] tracking-[0.06em] text-n600";

/**
 * T-1108 · Today (S-TDY-001 to S-TDY-007; design/product/Nutrivo Today*.dc.html): the workspace's open items ranked
 * (blocked registration → label findings → expiring documents → rule changes), each with its reason, market and one
 * primary action, beside the label state of every market. A workspace with no product shows the first step (S-TDY-004,
 * Upload a label only: the sample label has no flow before release 1.5); one with nothing open says so (S-TDY-003).
 * Loading, error and no permission are the shell's (loading.tsx, error.tsx, NoAccess, S-TDY-006). Every control is a
 * link: Today writes nothing.
 */
export function Today({ today }: { today: TodayModel }) {
  const { current } = useShell();
  return <TodayView today={today} role={current.role} />;
}

/** Today for a role: Upload a label needs an editor (app.create_product), See plans an admin. */
export function TodayView({ today, role }: { today: TodayModel; role: Role }) {
  const canAdd = roleAllows(role, "editor");
  const canPlans = roleAllows(role, "admin");
  // "Nothing open" only when nothing is: a market that counts open findings not listed here keeps the page open.
  const state = today.productCount === 0 ? "first-time" : today.items.length === 0 && today.unlisted === 0 ? "nothing-open" : "open";
  return (
    <div data-region="today" data-today={state} className="flex flex-col gap-[28px] max-w-[1400px]">
      <div data-region="lede" className="flex flex-wrap items-center justify-between gap-[16px]">
        <p className="m-0 text-[15px] text-n700">{today.summary}</p>
        <div className="flex flex-wrap items-center gap-[8px]">
          {today.free ? (
            <>
              <span data-plan="free" className="font-mono text-[11px] leading-[normal] tracking-[0.08em] uppercase border border-rule rounded-[4px] bg-panel py-[3px] px-[8px]">
                Free plan
              </span>
              {canPlans ? (
                <a href={today.links.plans} className="kit-transition text-[14px] font-medium py-[10px] px-[8px]">
                  See plans
                </a>
              ) : null}
            </>
          ) : null}
          {canAdd && state !== "first-time" ? (
            <ButtonLink href={today.links.addProduct} size="md" className="min-h-[44px] inline-flex items-center">
              Upload a label
            </ButtonLink>
          ) : null}
        </div>
      </div>
      {state === "first-time" ? <FirstTime today={today} canAdd={canAdd} /> : null}
      {state === "nothing-open" ? (
        <>
          <NothingOpen today={today} />
          <Markets markets={today.markets} grid />
        </>
      ) : null}
      {state === "open" ? (
        <div className="flex flex-wrap gap-[32px] items-start">
          <OpenItems today={today} role={role} />
          <div className="flex-[1_1_300px] min-w-0">
            <Markets markets={today.markets} />
          </div>
        </div>
      ) : null}
    </div>
  );
}

function FirstTime({ today, canAdd }: { today: TodayModel; canAdd: boolean }) {
  return (
    <section aria-labelledby="start-h" data-region="first-time" className="border border-rule flex flex-wrap overflow-hidden">
      <div className="flex-[1_1_480px] p-[32px] md:p-[48px] flex flex-col gap-[20px]">
        <span className={cx(MONO, "uppercase tracking-[0.08em]")}>First step</span>
        <h2 id="start-h" className="m-0 text-[28px] leading-[1.2] font-semibold tracking-[-0.01em]">
          Upload a label to see what needs you
        </h2>
        <p className="m-0 text-[16px] leading-[1.55] text-n700 max-w-[520px]">
          Nutrivo checks each printed language panel against encoded EU feed law for each market, and shows the rule and
          citation behind every result.
        </p>
        {canAdd ? (
          <div>
            <ButtonLink href={today.links.addProduct} variant="primary" size="md" className="min-h-[44px] inline-flex items-center">
              Upload a label
            </ButtonLink>
          </div>
        ) : (
          <p className="m-0 text-[14px] text-n700">An editor or admin of {today.name} adds the first product and its label.</p>
        )}
      </div>
      <div className="flex-[1_1_420px] bg-panel p-[32px] md:p-[40px] flex flex-col justify-center">
        <ol className="m-0 p-0 list-none flex flex-col gap-[10px] text-[14px]">
          {["Upload the label artwork", "Choose markets and the language panels printed", "Get results per panel: Label clear, Action needed or Not assessed"].map(
            (step, i) => (
              <li key={step} className="flex gap-[10px]">
                <span className="font-mono text-n600">{String(i + 1).padStart(2, "0")}</span>
                {step}
              </li>
            ),
          )}
        </ol>
      </div>
    </section>
  );
}

function NothingOpen({ today }: { today: TodayModel }) {
  return (
    <section aria-labelledby="calm-h" data-region="nothing-open" className="border border-rule rounded-[10px] md:rounded-[12px] p-[20px] md:p-[40px] flex flex-col gap-[10px] max-w-[880px]">
      <h2 id="calm-h" className="m-0 text-[18px] md:text-[24px] leading-[normal] tracking-normal font-semibold">
        Nothing open
      </h2>
      <p className="m-0 text-[16px] leading-[1.5]">No blocked registrations, label findings, expiring documents or rule changes need you today.</p>
      {today.calm ? <p className="m-0 text-[16px] leading-[1.5] text-n700">{today.calm}</p> : null}
    </section>
  );
}

const CHIP = "inline-flex items-center gap-[6px] py-[4px] px-[10px] text-[13px]";

function OpenItems({ today, role }: { today: TodayModel; role: Role }) {
  const all = Object.values(today.counts).reduce((s, n) => s + n, 0);
  const { blocked, finding, document, rule } = today.counts;
  return (
    <section aria-labelledby="open-h" data-region="open-items" className="flex-[999_1_720px] min-w-0 flex flex-col gap-[14px]">
      <div className="flex flex-wrap items-baseline justify-between gap-[12px]">
        <h2 id="open-h" className="m-0 text-[20px] leading-[normal] tracking-normal font-semibold">
          {plural(all + today.unlisted, "open item")}
        </h2>
        <span className={MONO}>Ranked: blocked registration → label findings → expiring documents → rule changes</span>
      </div>
      <div data-region="counts" className="flex flex-wrap gap-[8px]">
        {blocked ? (
          <span data-count="blocked" className={cx(CHIP, "bg-blocked-bg font-semibold", STATE_TEXT.blocked)}>
            <StateGlyph state="blocked" size="sm" />
            {blocked} Blocked
          </span>
        ) : null}
        {finding ? (
          <span data-count="finding" className={cx(CHIP, "bg-action-bg font-semibold", STATE_TEXT.action)}>
            <StateGlyph state="action" size="sm" />
            Action needed · {finding} open
          </span>
        ) : null}
        {document ? (
          <span data-count="document" className={cx(CHIP, "bg-panel")}>
            {plural(document, "document")} expiring
          </span>
        ) : null}
        {rule ? (
          <span data-count="rule" className={cx(CHIP, "bg-panel")}>
            {plural(rule, "rule change")}
          </span>
        ) : null}
      </div>
      <ol className={cx("m-0 p-0 list-none border border-rule", !today.items.length && "hidden")}>
        {today.items.map((item, i) => (
          <Item key={item.key} item={item} first={i === 0} role={role} />
        ))}
      </ol>
      {all > today.items.length ? (
        <p data-region="more" className="m-0 text-[13.5px] text-n700">
          The first {ITEMS_SHOWN} are listed. The rest:{" "}
          <a href={today.links.board} className="kit-transition">
            open findings on the board
          </a>
          , documents in{" "}
          <a href={today.links.suppliers} className="kit-transition">
            Suppliers
          </a>
          , rule changes in{" "}
          <a href={today.links.alerts} className="kit-transition">
            Alerts
          </a>
          .
        </p>
      ) : null}
      {today.unlisted > 0 ? (
        <p data-region="unlisted" className="m-0 text-[13.5px] text-n700">
          {today.unlisted === 1 ? "1 open finding is" : `${today.unlisted} open findings are`} not listed here.{" "}
          <a href={today.links.board} className="kit-transition">
            See every open finding on the board
          </a>
          .
        </p>
      ) : null}
    </section>
  );
}

const KIND_TAG: Record<ItemKind, { label: string; state: VerdictState | null }> = {
  blocked: { label: "Blocked", state: "blocked" },
  finding: { label: "Action needed", state: "action" },
  document: { label: "Document", state: null },
  rule: { label: "Rule change", state: null },
};

function Item({ item, first, role }: { item: TodayItem; first: boolean; role: Role }) {
  const tag = KIND_TAG[item.kind];
  // An action the role cannot take would open a no-access screen: offer the item's read action instead.
  const action = item.action.needs && !roleAllows(role, item.action.needs) && item.action.read ? item.action.read : item.action;
  return (
    <li data-item={item.kind} className={cx("flex flex-wrap items-center gap-x-[20px] gap-y-[12px] py-[18px] px-[20px] bg-paper", !first && "border-t border-rule")}>
      <div className="flex-[0_0_140px]">
        {tag.state ? (
          <span data-state={tag.state} className={cx("inline-flex items-center gap-[6px] py-[3px] px-[9px] text-[13px] font-semibold", tag.state === "blocked" ? "bg-blocked-bg" : "bg-action-bg", STATE_TEXT[tag.state])}>
            <StateGlyph state={tag.state} size="sm" />
            {tag.label}
          </span>
        ) : (
          <span className="inline-flex items-center py-[3px] px-[9px] text-[13px] font-medium bg-panel">{tag.label}</span>
        )}
      </div>
      <div className="flex-[1_1_260px] min-w-0 flex flex-col gap-[4px]">
        <span className="text-[15px] font-semibold">{item.title}</span>
        <span className="text-[14px] text-n700">{item.reason}</span>
        <span className="font-mono text-[12px] text-n600" data-cite>
          {item.cite}
          {item.provenance ? (
            <span data-provenance={item.provenance} className="ml-[6px] py-[1px] px-[6px] border border-rule text-ink">
              {PROVENANCE_LABEL[item.provenance]}
            </span>
          ) : null}
        </span>
      </div>
      <div className="flex-[0_0_190px] flex flex-col gap-[4px] items-start">
        <span className="text-[14px] font-medium">{item.product}</span>
        <span className="font-mono text-[11px] text-n600">{item.productKind}</span>
        <span className="font-mono text-[12px] py-[2px] px-[7px] border border-rule bg-panel" data-market>
          {item.market}
        </span>
      </div>
      <div className="flex-[0_0_170px] flex justify-end">
        <ButtonLink href={action.href} variant="primary" size="md" className="min-h-[44px] inline-flex items-center whitespace-nowrap">
          {action.label}
          <span className="sr-only">: {item.title}, {item.product}</span>
        </ButtonLink>
      </div>
    </li>
  );
}

function Markets({ markets, grid }: { markets: MarketCard[]; grid?: boolean }) {
  if (!markets.length) return null;
  return (
    <section aria-labelledby="mk-h" data-region="markets" className="flex flex-col gap-[12px]">
      <h2 id="mk-h" className="m-0 text-[16px] leading-[normal] tracking-normal font-semibold">
        Label state by market
      </h2>
      <div className={grid ? "grid gap-[12px] grid-cols-[repeat(auto-fill,minmax(220px,1fr))]" : "flex flex-col gap-[12px]"}>
        {markets.map((m) => (
          <Market key={m.nodeId} market={m} />
        ))}
      </div>
    </section>
  );
}

function LabelChip({ state, children }: { state: VerdictState; children: React.ReactNode }) {
  const tint = { clear: "bg-clear-bg", action: "bg-action-bg", not_assessed: "bg-na-bg", blocked: "bg-blocked-bg" }[state];
  return (
    <span data-label-state={state} className={cx("inline-flex items-center gap-[6px] py-[3px] px-[9px] font-semibold", tint, STATE_TEXT[state])}>
      <StateGlyph state={state} size="sm" />
      {children}
    </span>
  );
}

function Market({ market: m }: { market: MarketCard }) {
  return (
    <div data-market-card={m.nodeId} className="border border-rule bg-panel py-[14px] px-[16px] flex flex-col gap-[8px]">
      <div className="flex flex-wrap justify-between items-baseline gap-[8px]">
        <span className="text-[15px] font-semibold">{m.name}</span>
        <span className="font-mono text-[11px] text-n600">{m.panel}</span>
      </div>
      <div className="flex flex-wrap gap-[6px] text-[13px]">
        {!m.inPlan ? (
          <span data-label-state="not-in-plan" className="font-mono text-[11px] uppercase tracking-[0.06em] text-n600">
            Not in your plan
          </span>
        ) : null}
        {m.label.clear ? <LabelChip state="clear">Label clear · {plural(m.label.clear, "product")}</LabelChip> : null}
        {m.label.action ? <LabelChip state="action">Action needed · {m.label.open ? `${m.label.open} open` : plural(m.label.action, "product")}</LabelChip> : null}
        {m.label.notAssessed ? (
          <a href={m.coverageHref} className="kit-transition underline">
            <LabelChip state="not_assessed">
              Not assessed · {plural(m.label.notAssessed, "product")} · {m.checked ? "see coverage gap" : "no check yet"}
            </LabelChip>
          </a>
        ) : null}
      </div>
      <div className="flex items-center gap-[6px] text-[13px]" data-registration>
        <span className="font-mono text-[11px] text-n600 uppercase tracking-[0.06em]">Registration</span>
        <span className={cx("inline-flex items-center gap-[5px] font-medium", m.registrationBlocked ? STATE_TEXT.blocked : "text-ink")}>
          {m.registrationBlocked ? <StateGlyph state="blocked" size="sm" /> : null}
          {m.registration}
        </span>
      </div>
    </div>
  );
}
