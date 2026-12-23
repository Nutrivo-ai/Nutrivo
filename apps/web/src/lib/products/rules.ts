// T-401 (C01–C04, B02): what the product screens decide without the database. The database decides everything that
// matters (permissions, the recipe cap, the allowance); this turns its answers into what a person reads.
import { isOneMarket, isOneMarketRegion, marketLabel } from "@/lib/markets/label";
import { isRateLimited, rateLimitMessage } from "@/lib/rate-limit";

export const STAGES = ["brief", "in_development", "active", "discontinued"] as const;
export type Stage = (typeof STAGES)[number];
export const isStage = (v: unknown): v is Stage => typeof v === "string" && (STAGES as readonly string[]).includes(v);

/** The design's four lifecycle cards (S-NV2-022), in its order. */
export const STAGE_CARDS: Record<Stage, { label: string; body: string }> = {
  brief: { label: "Brief", body: "Partial input accepted. Produces a design envelope, not a verdict." },
  in_development: { label: "In development", body: "Checks run, findings tracked, nothing sellable yet." },
  active: { label: "Active", body: "On the board, in freshness and monitoring." },
  discontinued: { label: "Discontinued", body: "Off the board. Certificates stay resolvable." },
};

/** A product is created at one of the first three stages; app.create_product refuses discontinued. */
export const CREATE_STAGES: Stage[] = ["brief", "in_development", "active"];

export const SPECIES = ["dog", "cat", "other"] as const;
export type Species = (typeof SPECIES)[number];

/** Plans in the order the next-plan offer climbs (D-03). */
const NEXT_PLAN: Record<string, string> = { free: "Starter", starter: "Basic", basic: "Standard", standard: "Advanced", advanced: "Advanced" };

const PLAN_NAME: Record<string, string> = { starter: "Starter", basic: "Basic", standard: "Standard", advanced: "Advanced" };

/** The plan a refusal's hint names (P0032 and P0034 carry next_plan, D-34), else the fallback. */
export function nextPlanFromHint(hint: string | null | undefined, fallback: string): string {
  try {
    const h = hint ? (JSON.parse(hint) as { next_plan?: string }) : {};
    return (h.next_plan && PLAN_NAME[h.next_plan]) || fallback;
  } catch {
    return fallback;
  }
}

export type Refusal = { code: string; title: string; body: string; offer?: { label: string; href: string } };

/**
 * The database's refusals for the product RPCs (docs/03) as what the person reads. C01.fail.1: over the recipe cap the
 * answer is the next plan, never an overage line; nothing was created.
 */
export function productRefusal(code: string | undefined, workspaceId: string, hint?: string | null): Refusal {
  const plans = `/w/${workspaceId}/billing/plans`;
  if (isRateLimited({ code, hint })) return { code: "P0049", ...rateLimitMessage({ code, hint }, "Nothing was created.") };
  switch (code) {
    case "P0034": {
      let plan = "the next plan";
      let included: number | null = null;
      try {
        const h = hint ? (JSON.parse(hint) as { plan?: string; next_plan?: string; recipes_included?: number }) : {};
        if (h.next_plan) plan = PLAN_NAME[h.next_plan] ?? plan;
        else if (h.plan) plan = NEXT_PLAN[h.plan] ?? plan;
        if (typeof h.recipes_included === "number") included = h.recipes_included;
      } catch {
        // a hint that does not parse changes only the wording
      }
      return {
        code,
        title: "Every recipe on your plan is in use",
        body: `${included === null ? "All recipes your plan includes" : `All ${included} recipes your plan includes`} are live, so a new recipe needs ${plan}. Nothing was created and nothing was added to your invoice. A pack size or variant of an existing recipe can still be added to its family.`,
        offer: { label: `See ${plan === "the next plan" ? "plans" : plan}`, href: plans },
      };
    }
    case "P0032": {
      const plan = nextPlanFromHint(hint, "Starter");
      return {
        code,
        title: "Your free recipe is in use",
        body: `Nothing was created. The free plan covers one recipe: more pack sizes of it, markets and re-checks stay free, and everything already checked stays readable. A second recipe needs ${plan}.`,
        offer: { label: `See ${plan}`, href: plans },
      };
    }
    case "P0036":
      return {
        code,
        title: "New artworks are paused until payment is resolved",
        body: "Nothing was created. Everything else keeps working: reports, re-checks and verification.",
      };
    case "42501":
      return {
        code,
        title: "Your role cannot add products here",
        body: "Adding a product or a family needs an internal editor, portfolio manager or admin with access to every family. An admin of this workspace can change your role.",
      };
    case "22023":
      return {
        code,
        title: "Something in the form cannot be saved",
        body: "Check the name, the family and the markets: markets must be in your workspace's regions. Nothing was created.",
      };
    default:
      return {
        code: code ?? "unknown",
        title: "The product was not created",
        body: "Nothing was saved. Try again in a minute.",
      };
  }
}

export type ProductInput = {
  name: string;
  familyId: string | null;
  familyName: string;
  stage: Stage;
  species: Species | null;
  lifeStage: string;
  format: string;
  nodes: string[];
};

export type InputProblem = "name" | "family" | "stage" | "species" | "category";

export const INPUT_PROBLEM: Record<InputProblem, string> = {
  name: "Give the product a name of up to 200 characters, as it will appear on the label.",
  family: "Pick a family, or name a new one (up to 200 characters).",
  stage: "Pick a lifecycle stage: brief, in development or active.",
  species: "Pick dog, cat or other.",
  category: "Life stage and format are up to 100 characters each.",
};

/** What the form can say before the database does (the database checks all of it again). */
export function checkProduct(input: ProductInput): InputProblem | null {
  const name = input.name.trim();
  if (name.length < 1 || name.length > 200) return "name";
  if (!input.familyId && input.familyName.trim().length > 200) return "family";
  if (!CREATE_STAGES.includes(input.stage)) return "stage";
  if (input.species !== null && !(SPECIES as readonly string[]).includes(input.species)) return "species";
  if (input.lifeStage.length > 100 || input.format.length > 100) return "category";
  return null;
}

/** The provisional name app.create_product_from_artwork gives a product made from a file (C02 step 2). */
export function provisionalName(fileName: string): string {
  const name = fileName
    .replace(/\.[A-Za-z0-9]{1,5}$/, "")
    .replace(/[_\s]+/g, " ")
    .trim();
  return (name || "Untitled label").slice(0, 200);
}

/** The free allowance in recipes (D-34): Free holds `allowed` recipes (one), of which `used` have had an artwork. */
export type Allowance = { plan: string; used: number; allowed: number };

/**
 * B02 and the Plans and Checkout moments (S-PLN-004, S-PLN-005), counted in recipes since D-34. Nothing shows on a
 * paid plan or before the first recipe is used; from then the header counts; one panel when one recipe is left (never,
 * while Free holds one); when all are used, a product whose recipe has no artwork yet shows the next-recipe card, while
 * a pack variant of a recipe already checked keeps its free artworks, revisions and re-checks.
 */
export type AllowanceMoment =
  | { kind: "none" }
  | { kind: "counter"; left: number; used: number; allowed: number }
  | { kind: "last"; left: 1; used: number; allowed: number }
  | { kind: "spent"; used: number; allowed: number; hasArtwork: boolean };

/** `recipeHasArtwork`: this product's recipe (family) already has an artwork, so a new one here is free. */
export function allowanceMoment(a: Allowance | null, recipeHasArtwork: boolean): AllowanceMoment {
  if (!a || a.plan !== "free" || a.used < 1) return { kind: "none" };
  const left = Math.max(0, a.allowed - a.used);
  if (left === 0) return { kind: "spent", used: a.used, allowed: a.allowed, hasArtwork: recipeHasArtwork };
  if (left === 1) return { kind: "last", left: 1, used: a.used, allowed: a.allowed };
  return { kind: "counter", left, used: a.used, allowed: a.allowed };
}

const recipesWord = (n: number) => (n === 1 ? "free recipe" : "free recipes");

/** The header counter's words: "1 of 1 free recipe used", "2 of 3 free recipes left". */
export function counterText(m: AllowanceMoment): string | null {
  if (m.kind === "none") return null;
  if (m.kind === "spent") return `${m.used} of ${m.allowed} ${recipesWord(m.allowed)} used`;
  return `${m.left} of ${m.allowed} ${recipesWord(m.allowed)} left`;
}

/** Markets the form offers: the non-region nodes of the workspace's entitled regions, grouped by region. */
export type JurisdictionNode = { id: string; name: string; node_type: string; parent_id: string | null };

export function marketGroups(nodes: JurisdictionNode[], regions: string[]): { region: string; nodes: JurisdictionNode[] }[] {
  return regions
    .map((region) => ({
      region,
      nodes: nodes
        .filter((n) => n.node_type !== "region" && n.parent_id === region)
        .sort((a, b) => (a.node_type === b.node_type ? a.id.localeCompare(b.id) : a.node_type === "country" ? -1 : 1)),
    }))
    .filter((g) => g.nodes.length > 0);
}

/**
 * "EU · DE, FR, NL · UK · GB" as the design writes a market list. A region with one market prints its market's name
 * only ("Norway", never "NO · NO"; D-49, T-1152).
 */
export function marketLine(nodeIds: string[]): string {
  const byRegion = new Map<string, string[]>();
  for (const id of [...nodeIds].sort()) {
    if (isOneMarket(id) || isOneMarketRegion(id)) {
      byRegion.set(marketLabel(id), []);
      continue;
    }
    const [region, ...rest] = id.split("-");
    const list = byRegion.get(region) ?? [];
    list.push(rest.join("-") || region);
    byRegion.set(region, list);
  }
  return [...byRegion.entries()].map(([region, list]) => (list.length ? `${region} · ${list.join(", ")}` : region)).join(" · ");
}
