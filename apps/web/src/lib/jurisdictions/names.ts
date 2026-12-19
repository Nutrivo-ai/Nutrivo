// T-314 (staging QA 17 Dec 2026 item 9): the names of the UK and US nodes, so public pages read by the anon key show
// "Great Britain" or "Texas" rather than "UK-GB" or "US-TX". public.coverage_snapshot carries ids only and anon cannot
// read ref.jurisdictions, so these are copied from its seed (supabase/migrations/20261008000006_platform_and_reference_seed.sql);
// names.test.ts fails if the two drift. EU member states are named by their ISO 3166 code (Intl.DisplayNames).

/** ref.jurisdictions.name of every UK and US node, by id. */
export const NON_EU_NODE_NAMES: Readonly<Record<string, string>> = {
  "UK-GB": "Great Britain",
  "UK-NI": "Northern Ireland",
  "US-FED": "US federal (FDA CVM)",
  "US-AL": "Alabama",
  "US-AK": "Alaska",
  "US-AZ": "Arizona",
  "US-AR": "Arkansas",
  "US-CA": "California",
  "US-CO": "Colorado",
  "US-CT": "Connecticut",
  "US-DE": "Delaware",
  "US-FL": "Florida",
  "US-GA": "Georgia",
  "US-HI": "Hawaii",
  "US-ID": "Idaho",
  "US-IL": "Illinois",
  "US-IN": "Indiana",
  "US-IA": "Iowa",
  "US-KS": "Kansas",
  "US-KY": "Kentucky",
  "US-LA": "Louisiana",
  "US-ME": "Maine",
  "US-MD": "Maryland",
  "US-MA": "Massachusetts",
  "US-MI": "Michigan",
  "US-MN": "Minnesota",
  "US-MS": "Mississippi",
  "US-MO": "Missouri",
  "US-MT": "Montana",
  "US-NE": "Nebraska",
  "US-NV": "Nevada",
  "US-NH": "New Hampshire",
  "US-NJ": "New Jersey",
  "US-NM": "New Mexico",
  "US-NY": "New York",
  "US-NC": "North Carolina",
  "US-ND": "North Dakota",
  "US-OH": "Ohio",
  "US-OK": "Oklahoma",
  "US-OR": "Oregon",
  "US-PA": "Pennsylvania",
  "US-RI": "Rhode Island",
  "US-SC": "South Carolina",
  "US-SD": "South Dakota",
  "US-TN": "Tennessee",
  "US-TX": "Texas",
  "US-UT": "Utah",
  "US-VT": "Vermont",
  "US-VA": "Virginia",
  "US-WA": "Washington",
  "US-WV": "West Virginia",
  "US-WI": "Wisconsin",
  "US-WY": "Wyoming",
};

const isoName = new Intl.DisplayNames(["en"], { type: "region", fallback: "none" });

/** A market's display name: an EU member state by its ISO name, a UK or US node by its reference name, else its id. */
export function jurisdictionName(id: string): string {
  const named = NON_EU_NODE_NAMES[id];
  if (named) return named;
  const match = /^EU-([A-Z]{2})$/.exec(id);
  if (!match) return id;
  try {
    return isoName.of(match[1]) ?? id;
  } catch {
    return id;
  }
}
