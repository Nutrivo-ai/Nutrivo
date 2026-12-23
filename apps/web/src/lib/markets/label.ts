// T-1152 (D-49, docs/26 section 4): how a market id prints. The design writes a market under its region as
// "EU · DE" or "US · TX". Norway and Switzerland are legal regions with one market each (NO → NO-NO, CH → CH-CH):
// their id is visible in gap ids and URLs, never as a label, so such a market prints its name only ("Norway"), never
// "NO · NO", and never under the European Union.

/**
 * The seeded names of the one-market regions' markets (ref.jurisdictions, T-1130), for when no name is at hand.
 * isOneMarket reads the id alone (code repeats region); isOneMarketRegion reads this map, so a migration that seeds
 * another one-market region (an XX-XX node) adds it here and in nutrivo_worker.jurisdiction.ONE_MARKET_NAMES.
 */
const ONE_MARKET_NAMES: Readonly<Record<string, string>> = { "NO-NO": "Norway", "CH-CH": "Switzerland" };

const split = (nodeId: string): [string, string] => {
  const i = nodeId.indexOf("-");
  return i < 0 ? [nodeId, ""] : [nodeId.slice(0, i), nodeId.slice(i + 1)];
};

/** A region's only market: its code repeats its region's (NO-NO, CH-CH). */
export function isOneMarket(nodeId: string): boolean {
  const [region, code] = split(nodeId);
  return code !== "" && code === region;
}

/** The region a one-market region's market stands for ("NO" for NO-NO), or null for any other id. */
export function oneMarketRegion(nodeId: string): string | null {
  return isOneMarket(nodeId) ? split(nodeId)[0] : null;
}

/** Whether a region id holds exactly one market that prints as its name (NO, CH). */
export function isOneMarketRegion(regionId: string): boolean {
  return `${regionId}-${regionId}` in ONE_MARKET_NAMES;
}

/** A one-market region's market name: the name given, else the seeded one, else the region code (never "NO · NO"). */
export function oneMarketName(nodeId: string, name?: string | null): string {
  return name || ONE_MARKET_NAMES[nodeId] || split(nodeId)[0];
}

/**
 * The market as the design writes it: "EU · DE", "US · TX", a region alone as itself ("EU"), and a one-market region's
 * market by its name only ("Norway"). `name` is the market's ref.jurisdictions name when the caller has it.
 */
export function marketLabel(nodeId: string, name?: string | null): string {
  if (isOneMarket(nodeId)) return oneMarketName(nodeId, name);
  if (isOneMarketRegion(nodeId)) return oneMarketName(`${nodeId}-${nodeId}`, name);
  const [region, code] = split(nodeId);
  return code ? `${region} · ${code}` : region;
}
