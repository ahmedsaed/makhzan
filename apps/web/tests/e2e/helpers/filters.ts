import { expect, type Locator, type Page } from "@playwright/test";

/**
 * The filters panel (components/filters-panel.tsx), opened by the funnel
 * button in the header's search field.
 */
export const filtersButton = (page: Page) => page.locator("[data-filters-button]");
export const filtersPanel = (page: Page) => page.locator("[data-filters-panel]");

/** Open the panel and wait for it to settle: on a phone it rises for 250ms. */
export async function openFilters(page: Page) {
  await filtersButton(page).click();
  const panel = filtersPanel(page);
  await expect(panel).toBeVisible();
  await settled(panel);
  return panel;
}

/** Wait until an element's own animations have run out. */
export async function settled(element: Locator) {
  await element.evaluate((el) =>
    Promise.all(el.getAnimations().map((a) => a.finished.catch(() => undefined))),
  );
}

/** Show results, then wait for the search it lands on. */
export async function showResults(page: Page) {
  await filtersPanel(page).getByRole("button", { name: "Show results" }).click();
  await page.waitForURL(/\/search(\?|$)/);
}

/** A checkbox or radio in the panel, by its row's text. */
export const filter = (page: Page, name: string | RegExp) =>
  filtersPanel(page).getByRole("checkbox", { name });
export const categoryChoice = (page: Page, name: string | RegExp) =>
  filtersPanel(page).getByRole("radio", { name });
