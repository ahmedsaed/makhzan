import { expect, test } from "@playwright/test";

import { filter, filtersButton, openFilters, showResults } from "./helpers/filters";

/**
 * The filters panel's Condition boxes (components/filters-panel.tsx): all
 * ticked by default, any of them can be left out, and the address says which
 * are shown (lib/condition.ts).
 */

const NAMES = [/^New/, /^Used/, /^Refurbished/, /^Open box/];

test("every condition is ticked, and unticking some shows the rest", async ({ page }) => {
  await page.goto("/search?q=relay");
  await openFilters(page);
  for (const name of NAMES) await expect(filter(page, name)).toBeChecked();

  await filter(page, /^Refurbished/).uncheck();
  await filter(page, /^Open box/).uncheck();
  await showResults(page);
  expect(new URL(page.url()).searchParams.get("condition")).toBe("new,used");

  await openFilters(page);
  await expect(filter(page, /^New/)).toBeChecked();
  await expect(filter(page, /^Used/)).toBeChecked();
  await expect(filter(page, /^Refurbished/)).not.toBeChecked();

  // Every box ticked again is the default, which the address leaves unsaid.
  await filter(page, /^Refurbished/).check();
  await filter(page, /^Open box/).check();
  await showResults(page);
  expect(new URL(page.url()).searchParams.has("condition")).toBe(false);
});

test("none ticked shows every condition, and the boxes say so", async ({ page }) => {
  await page.goto("/search?q=relay");
  await openFilters(page);
  for (const name of NAMES) await filter(page, name).uncheck();
  await page.getByRole("button", { name: "Show results" }).click();
  await expect(page.locator("[data-filters-panel]")).toBeHidden();
  expect(new URL(page.url()).searchParams.has("condition")).toBe(false);
  await openFilters(page);
  for (const name of NAMES) await expect(filter(page, name)).toBeChecked();
});

test.describe("without JavaScript", () => {
  test.use({ javaScriptEnabled: false });

  test("several boxes become one list in the address", async ({ page }) => {
    await page.goto("/search?q=relay");
    await filtersButton(page).click();
    await filter(page, /^New/).uncheck();
    await filter(page, /^Open box/).uncheck();
    await showResults(page);
    expect(new URL(page.url()).searchParams.getAll("condition")).toEqual(["used,refurbished"]);
    await filtersButton(page).click();
    await expect(filter(page, /^Used/)).toBeChecked();
    await expect(filter(page, /^New/)).not.toBeChecked();
  });
});
