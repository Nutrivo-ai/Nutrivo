// The label report as Fix mode (S-FIX-001, T-1114): picking a market and reading its result sets, the same at 1600 px
// (the Market buttons) and at 390 px (the Market select).
import { expect, type Page } from "@playwright/test";

// Next keeps the page navigated away from mounted but hidden (React Activity), so a previous report, or the product
// page's own markets list, can still be in the DOM: every locator here reads the visible Fix mode screen only.
const screen = (page: Page) => page.locator('[data-screen="S-NV2-003"]').filter({ visible: true });
export const fixReport = (page: Page) => screen(page).locator('[data-region="report"]');
export const checklist = (page: Page) => screen(page).locator('[data-region="findings"]');
const marketButtons = (page: Page) => screen(page).locator('[data-region="markets"] [data-node]');
/** At md (768 px) and up the report offers Market buttons; below it, the Market select (FixMode.tsx). */
const hasButtons = (page: Page) => (page.viewportSize()?.width ?? 1600) >= 768;

/** The markets the report offers, in order. */
export async function marketsOf(page: Page): Promise<string[]> {
  await expect(fixReport(page)).toBeVisible();
  if (!hasButtons(page)) {
    return screen(page).getByRole("combobox", { name: "Market" }).locator("option").evaluateAll((els) => els.map((e) => (e as HTMLOptionElement).value));
  }
  return marketButtons(page).evaluateAll((els) => els.map((e) => e.getAttribute("data-node")!));
}

export async function chooseMarket(page: Page, node: string) {
  await expect(fixReport(page)).toBeVisible();
  if (hasButtons(page)) await screen(page).locator(`[data-region="markets"] [data-node="${node}"]`).click();
  else await screen(page).getByRole("combobox", { name: "Market" }).selectOption(node);
  await expect(fixReport(page)).toHaveAttribute("data-node", node);
  await expect(checklist(page)).toHaveAttribute("data-node", node);
}

/** The app.checks ids the selected market shows: one per printed panel, each its own result set. */
export async function panelChecks(page: Page): Promise<string[]> {
  return screen(page).locator('[data-region="artwork"] [data-panel]').evaluateAll((els) => els.map((e) => e.getAttribute("data-check-id")!));
}

/** Every result set the report shows, market by market. */
export async function allResultSets(page: Page): Promise<{ node: string; checkId: string }[]> {
  const out: { node: string; checkId: string }[] = [];
  for (const node of await marketsOf(page)) {
    await chooseMarket(page, node);
    for (const checkId of await panelChecks(page)) out.push({ node, checkId });
  }
  return out;
}
