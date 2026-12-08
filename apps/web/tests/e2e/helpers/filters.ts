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

/** Show results, then wait for the page it lands on: /search, or with
 *  JavaScript the page the visitor is on when it can show the result. */
export async function showResults(page: Page, to: RegExp = /./) {
  const before = page.url();
  await filtersPanel(page).getByRole("button", { name: "Show results" }).click();
  await page.waitForURL((url) => url.href !== before && to.test(url.href));
}

/** A checkbox in the panel, by its row's text. */
export const filter = (page: Page, name: string | RegExp) =>
  filtersPanel(page).getByRole("checkbox", { name });

/** A row of the panel's category tree (components/place-tree.tsx), by its value:
 *  a department's slug, a ref, or "" for every department. */
export const place = (page: Page, value: string) =>
  filtersPanel(page).locator(`[data-place="${value}"] input[type=radio]`);

/** The phone's floating "{place} · Filters" pill. */
export const filtersPill = (page: Page) => page.locator("[data-filters-pill]");

/** Pick a row of the category tree, opening the folds that hold it first. */
export async function pick(page: Page, value: string) {
  const radio = place(page, value);
  const folded = await radio.evaluate((el) => {
    const refs: string[] = [];
    for (let at = el.closest("[data-tree-node]"); at; at = at.parentElement) {
      if (!at.matches("[data-tree-node]")) continue;
      const toggle = at.querySelector(":scope > div:first-child > button[aria-controls]");
      const holds = !at.querySelector(":scope > div:first-child [data-place]")?.contains(el);
      if (holds && toggle?.getAttribute("aria-expanded") === "false") {
        refs.unshift(at.getAttribute("data-tree-node")!);
      }
    }
    return refs;
  });
  for (const ref of folded) {
    await filtersPanel(page)
      .locator(`[data-tree-node="${ref}"] > div:first-child > button[aria-controls]`)
      .click();
  }
  await radio.check();
}
