// The single source of Nutrivo's prices: the pricing page and the Stripe catalogue script
// (scripts/stripe/catalogue.ts) both read this file (docs/08-billing.md). Figures come from D-03 and the Priced Ladder
// (design/build/Nutrivo Pricing - Priced Ladder.dc.html), as revised by D-34 and D-41 (T-1117): Free is one recipe and
// Starter is up to five recipes in one region with one editor seat and no add-ons.
// Amounts are net, in minor units (cents); VAT is added on the invoice. Euro only at launch (D-22): a new currency is
// a new row in `prices`, never a runtime conversion (BE-31).
// Plain TypeScript only (no enums or namespaces), so Node runs it with type stripping and no build step.

export type Currency = "eur";
export type Interval = "month" | "year";
export type PlanKey = "free" | "starter" | "basic" | "standard" | "advanced";
export type PaidPlanKey = Exclude<PlanKey, "free">;

export interface Price {
  currency: Currency;
  interval: Interval;
  amount: number; // minor units, net of VAT
}

export interface Plan {
  key: PlanKey;
  name: string;
  /** Recipes (product families) included; null means no limit. Free's is the database's free allowance (BE-32). */
  recipes: number | null;
  /** Regions included in the plan price. */
  regionsIncluded: number;
  /** Most regions the plan can hold, add-ons included. */
  regionsMax: number;
  /** Editor seats included; null means no seat check (viewers are always free). */
  editors: number | null;
  /** Monthly cap on recipe overage, in minor units (BE-34); null where there is no overage. */
  overageCap: number | null;
  /** Price is a floor ("from"); work above it is quoted. */
  from: boolean;
  /** No Stripe product: the free allowance has no subscription (D-21). */
  billable: boolean;
  prices: Price[];
}

export type AddonKey = "region" | "recipe" | "editor_seat";

export interface Addon {
  key: AddonKey;
  name: string;
  /** Per-plan prices: a plan that is absent cannot buy the add-on. */
  prices: Partial<Record<PaidPlanKey, Price[]>>;
}

const eur = (month: number, year: number): Price[] => [
  { currency: "eur", interval: "month", amount: month * 100 },
  { currency: "eur", interval: "year", amount: year * 100 },
];

export const plans: Plan[] = [
  // One recipe (any pack variants of it), every EU market, unlimited re-checks, no card, no clock (D-34, BE-32).
  { key: "free", name: "Free", recipes: 1, regionsIncluded: 1, regionsMax: 1, editors: null, overageCap: null,
    from: false, billable: false, prices: [] },
  // Up to five recipes, one region, one editor seat, no add-ons and no overage: the sixth recipe offers Basic (D-41).
  { key: "starter", name: "Starter", recipes: 5, regionsIncluded: 1, regionsMax: 1, editors: 1, overageCap: null,
    from: false, billable: true, prices: eur(99, 990) },
  { key: "basic", name: "Basic", recipes: 10, regionsIncluded: 1, regionsMax: 1, editors: 3, overageCap: 374_00,
    from: false, billable: true, prices: eur(249, 2_490) },
  { key: "standard", name: "Standard", recipes: 30, regionsIncluded: 1, regionsMax: 2, editors: 5, overageCap: 749_00,
    from: false, billable: true, prices: eur(499, 4_990) },
  { key: "advanced", name: "Advanced", recipes: null, regionsIncluded: 3, regionsMax: 3, editors: null,
    overageCap: null, from: true, billable: true, prices: eur(999, 9_990) },
];

export const addons: Addon[] = [
  { key: "region", name: "Additional region", prices: { standard: eur(199, 1_990) } },
  { key: "recipe", name: "Additional recipe", prices: { basic: eur(15, 150), standard: eur(12, 120) } },
  { key: "editor_seat", name: "Additional editor", prices: { basic: eur(50, 500), standard: eur(50, 500) } },
];
