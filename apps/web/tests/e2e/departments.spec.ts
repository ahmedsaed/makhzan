import { expect, test } from "@playwright/test";

import {
  filter,
  filtersButton,
  filtersPanel,
  openFilters,
  pick,
  place,
  showResults,
} from "./helpers/filters";

/**
 * All departments, a department and a category; home is in home.spec.ts. Stub data:
 * tests/e2e/fixtures/departments.mjs.
 */

// "Trade" names a profession, not a kind of product; the grouping is a
// "department" (November 2026). Nothing a visitor reads may still say trade —
// not the nav, the headings, the stat tiles or the page title.
for (const path of ["/", "/departments", "/departments/seals-bearings"]) {
  test(`no visible text on ${path} says "trade"`, async ({ page }) => {
    await page.goto(path);
    expect(await page.locator("body").innerText()).not.toMatch(/trade/i);
    expect(await page.title()).not.toMatch(/trade/i);
  });
}

test("all departments lists every department by size", async ({ page }) => {
  await page.goto("/departments");
  await expect(page.getByRole("heading", { level: 1, name: "All 11 departments" })).toBeVisible();
  await expect(page.locator("[data-department]")).toHaveCount(11);
  await expect(page.locator("[data-department]").last()).toHaveAttribute(
    "data-department",
    "cleaning",
  );
  await expect(page).toHaveTitle(/All departments/);
});

test("all departments is a directory across the whole width on a desktop", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/departments");
  const directory = page.locator("ul:has(> [data-department])");
  expect((await directory.boundingBox())?.width).toBeGreaterThan(1000);

  // The department that holds most of the catalogue is mapped group by group.
  const seals = page.locator("[data-department=seals-bearings]");
  await expect(seals).toHaveAttribute("data-major", "true");
  await expect(seals.locator("[data-group]")).toHaveCount(2);
  await expect(seals.getByRole("link", { name: /^Seals & Gaskets/ })).toHaveAttribute(
    "href",
    "/departments/seals-bearings/seals",
  );
  const oRings = seals.getByRole("link", { name: /^O-Rings/ });
  await expect(oRings).toBeVisible();
  await expect(oRings).toHaveText("O-Rings 400");
  await expect(oRings).toHaveAttribute("href", "/departments/seals-bearings/o-rings");
  // Biggest first, but the "Other" bucket last however big it is.
  await expect(seals.locator("[data-group='seals-bearings:seals'] li")).toHaveText([
    "O-Rings 400",
    "Oil Seals 250",
    "Gaskets 90",
    "Other Seals 500",
  ]);

  // A smaller department lists its categories as links too, and is not folded away.
  const piping = page.locator("[data-department=piping]");
  await expect(piping).not.toHaveAttribute("data-major", "true");
  await expect(piping.getByRole("link", { name: "Butterfly Valves 120" })).toHaveAttribute(
    "href",
    "/departments/piping/valves",
  );
  await expect(page.getByRole("button", { name: /^Categories in/ })).toHaveCount(0);
});

test("on a phone each department is a row, its categories behind a chevron", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 800 });
  await page.goto("/departments");
  const seals = page.locator("[data-department=seals-bearings]");
  await expect(seals.getByRole("link", { name: /Seals & Bearings/ })).toHaveAttribute(
    "href",
    "/departments/seals-bearings",
  );
  const phrase = seals.getByText("O-Rings, bearings, oil seals, gaskets", { exact: true });
  await expect(phrase).toBeVisible();
  // Wrapped, never cut off with an ellipsis.
  expect(
    await phrase.evaluate(
      (el) => el.scrollWidth <= el.clientWidth && getComputedStyle(el).textOverflow !== "ellipsis",
    ),
  ).toBe(true);
  const oRings = seals.getByRole("link", { name: "O-Rings 400" });
  await expect(oRings).toBeHidden();

  const toggle = seals.getByRole("button", { name: "Categories in Seals & Bearings" });
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
  expect((await toggle.boundingBox())?.height).toBeGreaterThanOrEqual(44);
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-expanded", "true");
  await expect(oRings).toBeVisible();
  // Rule S4: a link in the list is a full finger's height.
  expect((await oRings.boundingBox())?.height).toBeGreaterThanOrEqual(44);
  await oRings.click();
  await expect(page).toHaveURL("/departments/seals-bearings/o-rings");
});

test("all departments does not scroll sideways at 320px", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 700 });
  await page.goto("/departments");
  await page.getByRole("button", { name: "Categories in Seals & Bearings" }).click();
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
});

test("a department page puts its tree beside the products on a wide screen", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/departments/seals-bearings");
  // Layout B: the tree on the left, the products straight away on the right.
  const tree = page.getByRole("complementary").getByRole("navigation", {
    name: "Browse Seals & Bearings",
  });
  await expect(tree).toBeVisible();
  const side = await tree.boundingBox();
  const list = await page.locator("[data-result=row]").first().boundingBox();
  expect(side!.x + side!.width).toBeLessThan(list!.x);
  expect(list!.width).toBeGreaterThan(700);
});

test("a department page shows its tree and results", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/departments/seals-bearings");
  await expect(page).toHaveTitle(/Seals & Bearings/);
  await expect(page.getByRole("heading", { level: 1, name: "Seals & Bearings" })).toBeVisible();

  // "All of" is current; the empty Filtration group is not listed, it would
  // lead nowhere. Each group has its count.
  const tree = page.getByRole("complementary").getByRole("navigation", {
    name: "Browse Seals & Bearings",
  });
  await expect(tree.getByRole("link", { name: /^All of Seals & Bearings/ })).toHaveAttribute(
    "aria-current",
    "page",
  );
  // Counted as the results are: in stock by default, so the bearings (out of
  // stock) leave their group at 0.
  await expect(tree.locator("[data-tree-group]")).toHaveText([
    /^Seals & Gaskets\s*2$/,
    /^Bearings & Transmission\s*0$/,
  ]);
  // No category tiles, chips or shortcuts any more: the tree navigates.
  await expect(page.getByRole("navigation", { name: "Categories" })).toHaveCount(0);
  await expect(page.getByRole("navigation", { name: "Groups" })).toHaveCount(0);

  // In stock is on by default, and what it hides is counted and one click away.
  await openFilters(page);
  await expect(filter(page, "In stock")).toBeChecked();
  await page.keyboard.press("Escape");
  await expect(page.locator("[data-result=row]")).toHaveCount(2);
  // The heading counts what the page lists, as the tree and the toolbar do.
  await expect(page.locator("[data-catalogue-count]")).toHaveText("2 products");
  await expect(page.locator("[data-count]")).toHaveText("2 in stock · 2 more out of stock");
  await page.getByRole("link", { name: "2 more out of stock" }).click();
  await expect(page).toHaveURL(/in_stock=all/);
  await expect(page.locator("[data-result=row]")).toHaveCount(4);
  await expect(page.locator("[data-count]")).toHaveText("4 results");
  await openFilters(page);
  await expect(filter(page, "In stock")).not.toBeChecked();
});

test("an old in_stock=false link still shows everything", async ({ page }) => {
  await page.goto("/departments/seals-bearings?in_stock=false");
  await expect(page.locator("[data-result=row]")).toHaveCount(4);
});

test("a group page narrows to the products filed under its categories", async ({ page }) => {
  await page.goto("/departments/seals-bearings/seals?in_stock=all");
  await expect(page.locator("[data-result=row]")).toHaveCount(2);
  await expect(page.locator("[data-result=row]")).toContainText([/O-Ring/, /Oil Seal/]);
  await expect(page.getByText(/Showing everything in/)).toHaveCount(0);

  await page.goto("/departments/seals-bearings/transmission?in_stock=all");
  await expect(page.locator("[data-result=row]")).toHaveCount(2);
  await expect(page.locator("[data-result=row]").first()).toContainText("Ball Bearing");
});

test("a browse page's filters: the same panel and tree, applied on the same page", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/departments/seals-bearings?in_stock=all");
  // No rail, chip bar or price chip: every filter is in the panel.
  await expect(page.getByRole("complementary", { name: "Filters" })).toHaveCount(0);
  await expect(page.getByRole("navigation", { name: "Quick filters" })).toHaveCount(0);
  await expect(page.locator("[data-price-chip]")).toHaveCount(0);
  // The department is the page, not a filter: only In stock turned off counts.
  await expect(filtersButton(page)).toHaveAccessibleName("Filters, 1 in use");
  await openFilters(page);
  await expect(filtersPanel(page).locator("[data-scope-level]")).toHaveCount(0);
  await expect(place(page, "seals-bearings")).toBeChecked();

  await filtersPanel(page).getByRole("spinbutton", { name: "Max" }).fill("100");
  await showResults(page);
  // The department's own page, the filters with it.
  await expect(page).toHaveURL(/^[^?]*\/departments\/seals-bearings\?/);
  await expect(page).toHaveURL(/max_price=100/);
  await expect(page).toHaveURL(/in_stock=all/);
  await expect(page.locator("[data-result=row]")).not.toHaveCount(4);
  await expect(filtersButton(page)).toHaveAccessibleName("Filters, 2 in use");

  // Emptying it brings everything back.
  await openFilters(page);
  await filtersPanel(page).getByRole("spinbutton", { name: "Max" }).fill("");
  await showResults(page);
  await expect(page).not.toHaveURL(/max_price/);
  await expect(page.locator("[data-result=row]")).toHaveCount(4);
});

test("a category picked in the panel waits, then goes to its page with the filters", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/departments/seals-bearings?in_stock=all");
  await openFilters(page);
  await pick(page, "seals-bearings:bearings");
  // Picking applies nothing by itself.
  await expect(filtersPanel(page)).toBeVisible();
  await expect(page).toHaveURL("/departments/seals-bearings?in_stock=all");
  await showResults(page);
  await expect(page).toHaveURL("/departments/seals-bearings/bearings?in_stock=all");
  await expect(page.getByRole("heading", { level: 1, name: "Bearings" })).toBeVisible();
  await expect(page.locator("[data-result=row]")).toHaveCount(2);
});

test("every listing page's panel has the same category tree", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  for (const [path, picked] of [
    ["/search?q=relay", ""],
    ["/search?q=relay&category=electronics:ics", "electronics:ics"],
    ["/departments/seals-bearings", "seals-bearings"],
    ["/departments/seals-bearings/seals", "seals-bearings:seals"],
    ["/departments/seals-bearings/o-rings", "seals-bearings:o-rings"],
    ["/shops/shop-a", ""],
  ]) {
    await page.goto(path);
    await openFilters(page);
    const tree = filtersPanel(page).getByRole("radiogroup", { name: "Category" });
    await expect(tree, path).toBeVisible();
    await expect(tree.locator("input:checked"), path).toHaveValue(picked);
    await expect(place(page, ""), path).toBeVisible();
    await page.keyboard.press("Escape");
  }
});

test("a category from another department is ignored, not shown under this one", async ({
  page,
}) => {
  await page.goto("/departments/seals-bearings?category=electronics:ics");
  await expect(page.locator("[data-result=row]")).toHaveCount(2);
});

test("bad parameters degrade instead of failing", async ({ page }) => {
  let response = await page.goto(
    "/departments/seals-bearings?sort=title:asc&offset=-3&min_price=x",
  );
  expect(response?.status()).toBe(200);
  await expect(page.locator("[data-result=row]")).toHaveCount(2);

  // The API caps min_suppliers at 50; the page clamps rather than errors.
  response = await page.goto("/departments/seals-bearings?min_suppliers=500");
  expect(response?.status()).toBe(200);
  await expect(page.getByText("Nothing matched")).toBeVisible();
  await expect(page.locator("[data-state=not-answering]")).toHaveCount(0);
  await page.getByRole("link", { name: "Remove “2+ shops”" }).click();
  await expect(page.locator("[data-result=row]")).toHaveCount(2);
});

test("an API failure is a message on the page, not an error page", async ({ page }) => {
  // The stub fails every search in Gaskets.
  const response = await page.goto("/departments/seals-bearings/ptfe-stock");
  expect(response?.status()).toBe(200);
  await expect(page.getByRole("heading", { level: 1, name: "Gaskets" })).toBeVisible();
  await expect(page.getByText("Search is not answering")).toBeVisible();
  // The funnel still opens its panel, so a new search keeps the category.
  await openFilters(page);
  await expect(place(page, "seals-bearings:ptfe-stock")).toBeChecked();
});

test("a taxonomy failure degrades too, rather than claiming a 404", async ({ page }) => {
  // The stub fails /categories for this department.
  for (const path of ["/departments/catfail", "/departments/catfail/anything"]) {
    const response = await page.goto(path);
    expect(response?.status(), path).toBe(200);
    await expect(page.getByText("The catalogue is not answering")).toBeVisible();
  }
});

test("a department page has one search box, the header's", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/departments/seals-bearings/bearings");
  // One field on the page: two ask the visitor to choose between them. Its
  // scope is tests/e2e/search-scope.spec.ts's.
  await expect(page.getByRole("searchbox")).toHaveCount(1);
  await expect(page.getByRole("banner").getByRole("searchbox")).toBeVisible();
});

test("searching a department for nothing says everything in it", async ({ page }) => {
  await page.goto("/search?domain=seals-bearings&q=");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "Everything in Seals & Bearings",
  );
});

test("the tree narrows the department page", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/departments/seals-bearings");
  const tree = page.getByRole("complementary").getByRole("navigation", {
    name: "Browse Seals & Bearings",
  });
  await tree.getByRole("link", { name: /^Bearings & Transmission/ }).click();
  await expect(page).toHaveURL("/departments/seals-bearings/transmission");
  // The current group is expanded and marked; its categories carry counts.
  await expect(tree.locator("[data-tree-group='seals-bearings:transmission']")).toHaveAttribute(
    "aria-current",
    "page",
  );
  await expect(tree.locator("[data-tree-category]:visible")).toHaveText([
    /^Bearings\s*0$/,
    /^Couplings\s*0$/,
  ]);

  await tree.getByRole("link", { name: /^Bearings\s*0/ }).click();
  await expect(page).toHaveURL("/departments/seals-bearings/bearings");
  await expect(page.getByRole("heading", { level: 1, name: "Bearings" })).toBeVisible();
  await expect(tree.getByRole("link", { name: /^Bearings\s*0/ })).toHaveAttribute(
    "aria-current",
    "page",
  );
  await expect(page.getByRole("navigation", { name: "Breadcrumb" })).toContainText(
    "Departments›Seals & Bearings›Bearings & Transmission›Bearings",
  );
  // Both bearings are out of stock: nothing shows, and the page says why.
  await expect(page.getByText("Nothing in stock", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "2 more out of stock" }).click();
  await expect(page.locator("[data-result=row]")).toHaveCount(2);
  await expect(page.locator("[data-result=row]").first()).toContainText("6204-2RS");
});

test("the department page works with JavaScript off", async ({ browser }) => {
  const context = await browser.newContext({ javaScriptEnabled: false });
  const page = await context.newPage();
  await page.goto("/departments/seals-bearings/oil-seals");
  await expect(page.locator("[data-view=list] [data-result=row]")).toHaveCount(1);
  await openFilters(page);
  await filter(page, "Sold by 2+ shops").check();
  await showResults(page);
  await expect(page).toHaveURL(/min_suppliers=2/);
  await expect(page).toHaveURL(/category=seals-bearings%3Aoil-seals/);
  await expect(page.locator("[data-result=row]")).toHaveCount(1);
  await context.close();
});

test("an unknown category is a 404", async ({ page }) => {
  const response = await page.goto("/departments/seals-bearings/not-a-category");
  expect(response?.status()).toBe(404);
});

test("an unknown department is a 404 on its category pages too", async ({ page }) => {
  const response = await page.goto("/departments/not-a-department/bearings");
  expect(response?.status()).toBe(404);
});

test.describe("canonical URLs of results pages", () => {
  test("filters drop out, so a filtered view counts as the page", async ({ page }) => {
    await page.goto("/departments/seals-bearings?sort=price_asc&in_stock=all&min_price=50");
    await expect(page.locator('link[rel="canonical"]')).toHaveAttribute(
      "href",
      "https://makhzan.test/departments/seals-bearings",
    );
  });

  test("paging stays, so page 2 is its own page", async ({ page }) => {
    await page.goto("/departments/seals-bearings?sort=price_asc&offset=24");
    await expect(page.locator('link[rel="canonical"]')).toHaveAttribute(
      "href",
      "https://makhzan.test/departments/seals-bearings?offset=24",
    );
  });
});
