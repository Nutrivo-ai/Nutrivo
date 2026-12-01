import { expect, test } from "@playwright/test";

test("health endpoint answers ok with a request id @smoke", async ({ request }) => {
  const response = await request.get("/api/health");
  expect(response.status()).toBe(200);
  expect(await response.json()).toMatchObject({ status: "ok" });
  expect(response.headers()["x-request-id"]).toMatch(/^[A-Za-z0-9-]{8,64}$/);
});

test("home page renders without console errors @smoke", async ({ page }) => {
  const errors: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/");
  // The public home (S-WEB-001, T-1116; before it S-LND-001, T-603) replaced the placeholder home page.
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  expect(errors).toEqual([]);
});
