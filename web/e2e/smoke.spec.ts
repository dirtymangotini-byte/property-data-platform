import { expect, test } from "@playwright/test";

test("the static demo renders every screen", async ({ page }) => {
  await page.goto("/");

  await expect(page.getByRole("heading", { name: /8 listings/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Top areas" })).toBeVisible();
  await expect(page.locator(".leaflet-container")).toBeVisible();

  await page.getByRole("link", { name: "Search", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Find the next one." })).toBeVisible();
  await expect(
    page.getByRole("link", { name: "1 Alder Grove, Morden, SM4 5AA", exact: true }),
  ).toBeVisible();

  await page
    .getByRole("link", { name: "1 Alder Grove, Morden, SM4 5AA", exact: true })
    .click();
  await expect(page.getByRole("heading", { name: "1 Alder Grove, Morden, SM4 5AA" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Price history" })).toBeVisible();
  await expect(page.getByText("Gross yield").first()).toBeVisible();

  await page.getByRole("link", { name: "Deal calculator" }).click();
  await expect(page.getByRole("heading", { name: "Run the numbers." })).toBeVisible();
  await page.getByRole("button", { name: "Calculate deal" }).click();
  await expect(page.getByText("£21,500").first()).toBeVisible();
  await expect(page.getByText("Total stamp duty")).toBeVisible();

  await page.getByRole("link", { name: "Report" }).click();
  await expect(page.getByRole("heading", { name: "The written read." })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Demo property analysis" })).toBeVisible();
});
