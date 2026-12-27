import { expect, test } from "@playwright/test";

test("the grower sees today's recommendation for North block", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "North block" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "North block" })).toBeVisible();
  await expect(page.getByText(/^(Water for .+ minutes|No irrigation today)$/)).toBeVisible();
});
