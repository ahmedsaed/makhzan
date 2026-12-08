import { expect, test, type Page } from "@playwright/test";

import {
  pick,
  place,
  filter,
  filtersButton,
  filtersPanel,
  openFilters,
  showResults,
} from "./helpers/filters";

/**
 * The results page against fixtures/search.mjs: "relay" is 30 products in
 * stock (exactly one page) and 6 out of stock, "obsolete" is only out of stock.
 */

const rows = (page: Page) => page.locator("[data-result=row]");
const count = (page: Page) => page.locator("[data-count]");

test("out of stock is hidden by default, and the page says how many (C2)", async ({ page }) => {
  await page.goto("/search?q=relay");
  await expect(count(page)).toHaveText("30 in stock · 6 more out of stock");
  await openFilters(page);
  await expect(filter(page, "In stock")).toBeChecked();
  await page.keyboard.press("Escape");

  await page.getByRole("link", { name: "6 more out of stock" }).click();
  await expect(page).toHaveURL(/in_stock=all/);
  await expect(count(page)).toHaveText("36 results");
  await openFilters(page);
  await expect(filter(page, "In stock")).not.toBeChecked();
});

test("the panel's filters combine, applied together by Show results", async ({ page }) => {
  await page.goto("/search?q=relay");
  await expect(filtersButton(page)).toHaveAccessibleName("Filters");
  await openFilters(page);
  await filter(page, "Sold by 2+ shops").check();
  // Nothing applies until Show results.
  await expect(page).not.toHaveURL(/min_suppliers/);
  await showResults(page);
  await expect(page).toHaveURL("/search?q=relay&min_suppliers=2");
  // 0, 4, 8 … 28 in stock; 32 is out of stock.
  await expect(count(page)).toHaveText("8 in stock · 1 more out of stock");
  await expect(filtersButton(page)).toHaveAccessibleName("Filters, 1 in use");
  await expect(page.locator("[data-filters-count]")).toHaveText("1");

  await openFilters(page);
  await expect(filter(page, "Sold by 2+ shops")).toBeChecked();
  await filter(page, "In stock").uncheck();
  await showResults(page);
  await expect(page).toHaveURL("/search?q=relay&in_stock=all&min_suppliers=2");
  await expect(count(page)).toHaveText("9 results");
  await expect(filtersButton(page)).toHaveAccessibleName("Filters, 2 in use");

  await openFilters(page);
  await filter(page, "In stock").check();
  await filter(page, "Sold by 2+ shops").uncheck();
  await showResults(page);
  await expect(page).toHaveURL("/search?q=relay");
  await expect(page.locator("[data-filters-count]")).toHaveCount(0);
});

test("Checked recently applies through Show results", async ({ page }) => {
  await page.goto("/search?q=relay");
  await openFilters(page);
  await expect(filter(page, /^Checked recently/)).toBeChecked();
  await filter(page, /^Checked recently/).uncheck();
  await showResults(page);
  await expect(page).toHaveURL("/search?q=relay&stale=all");
  await openFilters(page);
  await expect(filter(page, /^Checked recently/)).not.toBeChecked();
});

test("Show results submits the words in the field with the filters", async ({ page }) => {
  await page.goto("/search?q=obsolete");
  await page.getByRole("banner").getByRole("searchbox").fill("relay");
  await openFilters(page);
  await filter(page, "Sold by 2+ shops").check();
  await showResults(page);
  await expect(page).toHaveURL("/search?q=relay&min_suppliers=2");
  await expect(filtersPanel(page)).toBeHidden();
});

test("top categories for the query narrow the search", async ({ page }) => {
  await page.goto("/search?q=relay");
  const top = page.getByRole("region", { name: /Top categories for “relay”/ });
  await expect(top.getByRole("link")).toHaveCount(3);
  await top.getByRole("link", { name: /Resistors/ }).click();
  await expect(page).toHaveURL(/\/search\?q=relay&category=electronics%3Aresistors/);
  // The category in force is counted on the funnel, and picked in the panel.
  await expect(filtersButton(page)).toHaveAccessibleName("Filters, 1 in use");
  await openFilters(page);
  await expect(place(page, "electronics:resistors")).toBeChecked();
});

test("on a phone, the filters work without JavaScript", async ({ browser }) => {
  const context = await browser.newContext({
    javaScriptEnabled: false,
    viewport: { width: 390, height: 844 },
  });
  const page = await context.newPage();
  await page.goto("/search?q=relay&min_suppliers=2");
  await expect(filtersPanel(page)).toBeHidden();

  // The funnel opens the panel by itself (popovertarget), and every choice
  // goes with the header's form.
  await openFilters(page);
  await expect(filtersPanel(page).getByText("Electronics", { exact: true })).toBeVisible();
  await pick(page, "electronics:ics");
  await filtersPanel(page).getByRole("spinbutton", { name: "Max" }).fill("300");
  await showResults(page);

  await expect(page).toHaveURL(/category=electronics%3Aics/);
  await expect(page).toHaveURL(/max_price=300/);
  await expect(page).toHaveURL(/min_suppliers=2/);
  await expect(page).toHaveURL(/q=relay/);
  await expect(filtersButton(page)).toHaveAccessibleName("Filters, 3 in use");
  await expect(count(page)).toHaveText(/in stock/);

  // Unticking a default-on filter sticks without JavaScript too.
  await openFilters(page);
  await expect(place(page, "electronics:ics")).toBeChecked();
  await filter(page, "In stock").uncheck();
  await showResults(page);
  await expect(count(page)).toHaveText(/results?$/);
  await context.close();
});

test("on a phone, the panel is a bottom sheet; Show results closes it and narrows the results", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/search?q=relay");
  const sheet = await openFilters(page);
  const box = (await sheet.boundingBox())!;
  expect(Math.round(box.x)).toBe(0);
  expect(Math.round(box.width)).toBe(390);
  expect(Math.round(box.y + box.height)).toBe(844);
  // The page behind stays put while it is open.
  await expect(page.locator("html")).toHaveCSS("overflow", "hidden");
  await pick(page, "tools:measurement");
  await showResults(page);
  await expect(page).toHaveURL(/category=tools%3Ameasurement/);
  await expect(sheet).toBeHidden();
  // 0, 5 … 25 are measuring tools and in stock.
  await expect(count(page)).toHaveText(/^6 in stock/);
});

test("the sheet closes with Escape, Close, or a tap outside it, applying nothing unchanged", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/search?q=relay");
  await openFilters(page);
  await page.keyboard.press("Escape");
  await expect(filtersPanel(page)).toBeHidden();
  await expect(filtersButton(page)).toBeFocused();
  await openFilters(page);
  await filtersPanel(page).getByRole("button", { name: "Close filters" }).click();
  await expect(filtersPanel(page)).toBeHidden();
  await openFilters(page);
  // A change undone is no change.
  await filter(page, "Sold by 2+ shops").check();
  await filter(page, "Sold by 2+ shops").uncheck();
  await page.mouse.click(195, 20);
  await expect(filtersPanel(page)).toBeHidden();
  await page.waitForTimeout(300);
  await expect(page).toHaveURL("/search?q=relay");
});

for (const [how, close] of [
  ["Escape", (page: Page) => page.keyboard.press("Escape")],
  [
    "Close",
    (page: Page) => filtersPanel(page).getByRole("button", { name: "Close filters" }).click(),
  ],
  ["a tap outside", (page: Page) => page.mouse.click(195, 20)],
] as const) {
  test(`closing the sheet by ${how} applies what changed, as Show results would`, async ({
    page,
  }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/search?q=relay");
    await openFilters(page);
    await filter(page, "Sold by 2+ shops").check();
    await pick(page, "electronics:ics");
    await close(page);
    await page.waitForURL("/search?q=relay&category=electronics%3Aics&min_suppliers=2");
    await expect(filtersPanel(page)).toBeHidden();
    await expect(filtersButton(page)).toHaveAccessibleName("Filters, 2 in use");
  });
}

test("closing applies once: Show results does not submit twice", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/search?q=relay");
  const navigations: string[] = [];
  page.on("framenavigated", (frame) => {
    if (frame === page.mainFrame()) navigations.push(frame.url());
  });
  await openFilters(page);
  await filter(page, "Sold by 2+ shops").check();
  await showResults(page);
  await page.waitForTimeout(500);
  expect(navigations.filter((url) => url.includes("min_suppliers=2"))).toHaveLength(1);
  await expect(page).toHaveURL("/search?q=relay&min_suppliers=2");
});

test("a price the browser refuses reopens the panel on it instead of losing it", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/search?q=relay");
  await openFilters(page);
  await filtersPanel(page).getByRole("spinbutton", { name: "Min" }).fill("-5");
  await page.keyboard.press("Escape");
  await expect(filtersPanel(page)).toBeVisible();
  await expect(page).toHaveURL("/search?q=relay");
});

test("on desktop, the panel's Category list picks a category", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/search?q=relay&offset=30&in_stock=all");
  await openFilters(page);
  await expect(place(page, "")).toBeChecked();
  await pick(page, "tools:measurement");
  await showResults(page);
  await expect(page).toHaveURL(/category=tools%3Ameasurement/);
  // A new pick starts at the first page and keeps the other filters.
  await expect(page).not.toHaveURL(/offset=/);
  await expect(page).toHaveURL(/in_stock=all/);
  // Every place stays pickable once one is picked; only the pick is checked.
  await openFilters(page);
  await expect(place(page, "electronics")).toBeVisible();
  await expect(place(page, "tools:measurement")).toBeChecked();
  await expect(place(page, "tools:measurement")).toBeVisible();
  await expect(filtersPanel(page).locator("input[name=place]:checked")).toHaveCount(1);
  await pick(page, "electronics:resistors");
  await expect(place(page, "tools:measurement")).not.toBeChecked();

  // "All departments" clears it, from the keyboard too.
  await place(page, "").focus();
  await page.keyboard.press("Space");
  await filtersPanel(page).getByRole("button", { name: "Show results" }).focus();
  await page.keyboard.press("Enter");
  await page.waitForURL((url) => !url.search.includes("category="));
  await expect(page).not.toHaveURL(/category=/);
});

test("the panel's price applies with the category kept, and emptying it clears it", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/search?q=relay&category=electronics%3Aresistors");
  await openFilters(page);
  await filtersPanel(page).getByRole("spinbutton", { name: "Min" }).fill("100");
  await showResults(page);
  await expect(page).toHaveURL(/min_price=100/);
  await expect(page).toHaveURL(/category=electronics%3Aresistors/);
  await expect(filtersButton(page)).toHaveAccessibleName("Filters, 2 in use");
  await openFilters(page);
  await expect(filtersPanel(page).getByRole("spinbutton", { name: "Min" })).toHaveValue("100");
  await filtersPanel(page).getByRole("spinbutton", { name: "Min" }).fill("");
  await showResults(page);
  await expect(page).not.toHaveURL(/min_price/);
  await expect(page).toHaveURL(/category=electronics%3Aresistors/);
});

test("on desktop the panel hangs under the field, as wide as it, with the category icons", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/search?q=relay");
  const panel = await openFilters(page);
  await pick(page, "electronics:resistors");
  await expect(panel.locator("[data-icon='electronics:resistors']")).toBeVisible();
  await expect(panel.locator("[data-department-icon=electronics]")).toBeVisible();
  const row = panel.locator("[data-place='electronics:resistors']");
  expect((await row.boundingBox())!.height).toBeGreaterThanOrEqual(36);
  const field = (await page.locator("[data-search-field]").boundingBox())!;
  const box = (await panel.boundingBox())!;
  expect(Math.abs(box.x - field.x)).toBeLessThan(1);
  expect(Math.abs(box.width - field.width)).toBeLessThan(1);
  expect(box.y - (field.y + field.height)).toBeGreaterThanOrEqual(4);
  expect(box.y - (field.y + field.height)).toBeLessThanOrEqual(8);
  // No rail and no chip bar: the panel is the one place filters live.
  await expect(page.getByRole("complementary", { name: "Filters" })).toHaveCount(0);
  await expect(page.getByRole("navigation", { name: "Quick filters" })).toHaveCount(0);
  // Not modal: the page behind still takes a click, which closes it (and,
  // something being picked, applies it).
  await page.getByRole("heading", { level: 1 }).click();
  await expect(panel).toBeHidden();
  await page.waitForURL(/category=electronics%3Aresistors/);
});

test("sort works without JavaScript", async ({ browser }) => {
  const context = await browser.newContext({ javaScriptEnabled: false });
  const page = await context.newPage();
  await page.goto("/search?q=relay&min_suppliers=2");
  await page.getByRole("combobox", { name: "Sort" }).selectOption("price:asc");
  await page.getByRole("button", { name: "Sort" }).click();
  await expect(page).toHaveURL(/sort=price%3Aasc/);
  await expect(page).toHaveURL(/min_suppliers=2/);
  await expect(rows(page).first()).toContainText("Relay module 0 channel");
  await context.close();
});

test("sort navigates on change with JavaScript", async ({ page }) => {
  await page.goto("/search?q=relay");
  await page.getByRole("combobox", { name: "Sort" }).selectOption("price:asc");
  await expect(page).toHaveURL(/sort=price%3Aasc/);
  await page.getByRole("combobox", { name: "Sort" }).selectOption("");
  await expect(page).not.toHaveURL(/sort=/);
});

test("list and grid carry the same facts (C1)", async ({ page }) => {
  await page.goto("/search?q=relay");
  const facts = async (selector: string) =>
    page.locator(selector).evaluateAll((items) =>
      items.map((item) => {
        const text = (item as HTMLElement).innerText;
        return {
          price: item.querySelector("[data-price]")?.textContent,
          shops: /\d shops|Shop [AC]/.exec(text)?.[0],
          checked: item.querySelector("[data-freshness]")?.textContent,
          title: /Relay module \d+ channel \d+V/.exec(text)?.[0],
        };
      }),
    );
  const list = await facts("[data-result=row]");
  await page.getByRole("button", { name: "Grid view" }).click();
  await expect(page.locator("[data-result=card]")).toHaveCount(30);
  const grid = await facts("[data-result=card]");
  expect(list).toHaveLength(30);
  expect(grid).toEqual(list);
  for (const fact of list) {
    expect(fact.price && fact.shops && fact.checked && fact.title).toBeTruthy();
  }
});

test("pages forward and back by offset", async ({ page }) => {
  // 36 with out of stock shown: a page of 30, then 6.
  await page.goto("/search?q=relay&in_stock=all");
  await expect(rows(page)).toHaveCount(30);
  await expect(page.getByText("1–30 of 36")).toBeVisible();
  await page.getByRole("link", { name: "Next" }).click();
  await expect(page).toHaveURL(/offset=30/);
  await expect(rows(page)).toHaveCount(6);
  await expect(page.getByText("31–36 of 36")).toBeVisible();
  await page.getByRole("link", { name: "Previous" }).click();
  await expect(page).not.toHaveURL(/offset/);
});

test("a search within a shop says so and can be widened", async ({ page }) => {
  await page.goto("/search?q=relay&shop=shop-a");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Results for “relay” in Shop A");
  // 0, 3, 4, 6, 8, 9, 12 … — every product Shop A sells, alone or with others.
  await expect(count(page)).toContainText("15 in stock");
  await page.getByRole("link", { name: "Search all shops" }).click();
  await expect(page).toHaveURL("/search?q=relay");
});

test("no results suggests dropping the filters that caused it", async ({ page }) => {
  await page.goto("/search?q=relay&min_price=5000");
  await expect(page.getByText("Nothing matched")).toBeVisible();
  await page.getByRole("link", { name: "Any price" }).click();
  await expect(page).toHaveURL("/search?q=relay");
  await expect(rows(page)).toHaveCount(30);
});

test("only out-of-stock matches say so and offer to show them", async ({ page }) => {
  await page.goto("/search?q=obsolete");
  await expect(page.getByText("Nothing in stock")).toBeVisible();
  await page.getByRole("link", { name: "Show 2 out of stock" }).click();
  await expect(rows(page)).toHaveCount(2);
});

test("an API failure is a plain message, not a crash", async ({ page }) => {
  const response = await page.goto("/search?q=searchfail");
  expect(response?.status()).toBe(200);
  await expect(page.getByText("Search is not answering")).toBeVisible();
});

test("an empty query prompts and offers departments", async ({ page }) => {
  await page.goto("/search");
  await expect(page.getByRole("heading", { level: 1, name: "Search the catalogue" })).toBeVisible();
  await expect(page.getByRole("link", { name: /Electronics/ })).toHaveAttribute(
    "href",
    "/departments/electronics",
  );
});

test("?all=1 lists every product, and its filters keep it", async ({ page }) => {
  await page.goto("/search?all=1");
  await expect(page.getByRole("heading", { level: 1, name: "All products" })).toBeVisible();
  await expect(page.locator("[data-result]").first()).toBeVisible();
  // A filter applied keeps the page listing everything rather than falling
  // back to the landing page.
  await openFilters(page);
  await filter(page, "Sold by 2+ shops").check();
  await showResults(page);
  await expect(page).toHaveURL(/all=1/);
  await expect(page).toHaveURL(/min_suppliers=2/);
  await expect(page.getByRole("heading", { level: 1, name: "All products" })).toBeVisible();
});

test("the landing page has no funnel: it lists nothing to filter", async ({ page }) => {
  await page.goto("/search");
  await expect(filtersButton(page)).toHaveCount(0);
  await expect(filtersPanel(page)).toHaveCount(0);
});

test("the title names the query", async ({ page }) => {
  await page.goto("/search?q=relay");
  await expect(page).toHaveTitle("relay · makhzan");
});

/**
 * A full page ends on a complete row: the grid's columns divide the page size
 * (tests/result-grid.test.tsx holds the classes to it; this checks the layout
 * the browser actually makes of them, on search and on a category page).
 */
for (const [name, url] of [
  ["search", "/search?q=relay"],
  ["a category page", "/departments/piping/valves"],
] as const) {
  for (const width of [390, 700, 1100, 1440]) {
    test(`on ${name} at ${width}px, a full page's last grid row is complete`, async ({ page }) => {
      await page.addInitScript(() => window.localStorage.setItem("makhzan:view", "grid"));
      await page.setViewportSize({ width, height: 900 });
      await page.goto(url);
      const cards = page.locator("[data-result=card]");
      await expect(cards).toHaveCount(30);
      const tops = await cards.evaluateAll((items) =>
        items.map((item) => Math.round(item.getBoundingClientRect().top)),
      );
      const rowsOf = new Map<number, number>();
      for (const top of tops) rowsOf.set(top, (rowsOf.get(top) ?? 0) + 1);
      const perRow = [...rowsOf.values()];
      expect(perRow[0]).toBeGreaterThan(1);
      expect(new Set(perRow), `cards per row: ${perRow.join(", ")}`).toEqual(new Set([perRow[0]]));
    });
  }
}

test("the panel is reached from the keyboard, its focus visible", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/search?q=relay");
  await filtersButton(page).focus();
  await page.keyboard.press("Enter");
  await expect(filtersPanel(page)).toBeVisible();
  await expect(page.getByRole("button", { name: "Filters", expanded: true })).toBeVisible();
  // Tab goes from the funnel into the panel, not past it.
  await page.keyboard.press("Tab");
  const close = filtersPanel(page).getByRole("button", { name: "Close filters" });
  await expect(close).toBeFocused();
  await expect(close).toHaveCSS("outline-style", "solid");
  await page.keyboard.press("Tab");
  const box = filter(page, "In stock");
  await expect(box).toBeFocused();
  await expect(box).toHaveCSS("outline-style", "solid");
  await page.keyboard.press("Escape");
  await expect(filtersPanel(page)).toBeHidden();
  await expect(filtersButton(page)).toBeFocused();
});

test("search picks a whole department or a group, and the heading says which", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/search?q=relay");
  await openFilters(page);
  await pick(page, "electronics");
  await showResults(page);
  await expect(page).toHaveURL("/search?q=relay&domain=electronics");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "Results for “relay” in Electronics",
  );
  await expect(filtersButton(page)).toHaveAccessibleName("Filters, 1 in use");

  await openFilters(page);
  await expect(place(page, "electronics")).toBeChecked();
  await pick(page, "electronics:components");
  await showResults(page);
  await expect(page).toHaveURL("/search?q=relay&category=electronics%3Acomponents");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "Results for “relay” in Components",
  );
});

test("a category on /search is in the heading, not only in the results", async ({ page }) => {
  await page.goto("/search?q=relay&category=electronics%3Aresistors");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "Results for “relay” in Resistors",
  );
});

test("the panel's counts are the results', and agree with the toolbar", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/search?q=relay&in_stock=all");
  await openFilters(page);
  const total = await place(page, "").locator("xpath=..").innerText();
  await expect(count(page)).toContainText(total.replace(/\D/g, ""));
});
