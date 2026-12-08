import { expect, test, type Page } from "@playwright/test";

/**
 * A new search from the header keeps what the page is narrowed to — shop,
 * department, category — and the standing filters (In stock, Checked
 * recently, 2+ shops, sort), and drops what belonged to the last results
 * (price range, page). lib/search-scope.ts.
 *
 * A search from the Resistors page once searched all of Electronics, and one
 * from a filtered /search kept nothing but the query.
 */

/** The search the header submits, as parameters: their order is the form's, not a contract. */
async function searchFrom(page: Page, query: string): Promise<Record<string, string>> {
  const field = page.getByRole("banner").getByRole("searchbox");
  await field.fill(query);
  await field.press("Enter");
  await page.waitForURL(/\/search\?/);
  const url = new URL(page.url());
  return Object.fromEntries(url.searchParams);
}

const chip = (page: Page) => page.getByRole("banner").locator("[data-search-scope]");

test("a category page's search stays in the category", async ({ page }) => {
  await page.goto("/departments/seals-bearings/bearings");
  await expect(chip(page)).toHaveText("Bearings");
  await expect(page.getByRole("banner").getByRole("searchbox")).toHaveAttribute(
    "placeholder",
    "Search in Bearings",
  );
  expect(await searchFrom(page, "6204")).toEqual({
    domain: "seals-bearings",
    category: "seals-bearings:bearings",
    q: "6204",
  });
  // And the results page keeps it for the search after that.
  await expect(chip(page)).toHaveText("Bearings");
  await expect(page.getByRole("banner").getByRole("searchbox")).toHaveValue("6204");
});

test("a department page's search stays in the department, or the category it narrows to", async ({
  page,
}) => {
  await page.goto("/departments/seals-bearings");
  await expect(chip(page)).toHaveText("Seals & Bearings");
  expect(await searchFrom(page, "seal")).toEqual({ domain: "seals-bearings", q: "seal" });

  await page.goto("/departments/seals-bearings?category=seals-bearings:o-rings");
  await expect(chip(page)).toHaveText("O-Rings");
  expect(await searchFrom(page, "nbr")).toMatchObject({ category: "seals-bearings:o-rings" });
});

test("a filtered search keeps its scope and standing filters, and drops price and page", async ({
  page,
}) => {
  await page.goto(
    "/search?q=relay&category=electronics%3Aresistors&in_stock=all&stale=all&min_suppliers=2&sort=price%3Aasc&min_price=10&max_price=90&offset=30",
  );
  await expect(chip(page)).toHaveText("Resistors");
  expect(await searchFrom(page, "10k")).toEqual({
    domain: "electronics",
    category: "electronics:resistors",
    in_stock: "all",
    stale: "all",
    min_suppliers: "2",
    sort: "price:asc",
    q: "10k",
  });
});

test("a shop's page, narrowed to a category, keeps both", async ({ page }) => {
  await page.goto("/shops/shop-a?category=electronics:ics");
  await expect(chip(page)).toHaveText("Integrated Circuits at Shop A");
  expect(await searchFrom(page, "lm358")).toEqual({
    shop: "shop-a",
    domain: "electronics",
    category: "electronics:ics",
    q: "lm358",
  });
});

test("removing the chip searches everywhere, and keeps the standing filters", async ({ page }) => {
  await page.goto("/departments/seals-bearings/bearings?in_stock=all");
  const field = page.getByRole("banner").getByRole("searchbox");
  await page.getByRole("button", { name: "Search everywhere, not only in Bearings" }).click();
  await expect(chip(page)).toHaveCount(0);
  await expect(field).toBeFocused();
  await expect(field).toHaveAttribute("placeholder", "Part number or name");
  expect(await searchFrom(page, "6204")).toEqual({ in_stock: "all", q: "6204" });
  // Nothing narrowed any more, so no chip on the results either.
  await expect(chip(page)).toHaveCount(0);
});

test("the scope and filters are in the server's HTML, and hold without JavaScript", async ({
  browser,
}) => {
  const context = await browser.newContext({ javaScriptEnabled: false });
  const page = await context.newPage();
  await page.goto("/departments/seals-bearings/bearings?sort=price:asc");
  await expect(chip(page)).toHaveText("Bearings");
  // The ✕ needs JavaScript, so it is not drawn without it.
  await expect(page.getByRole("button", { name: /Search everywhere/ })).toHaveCount(0);
  expect(await searchFrom(page, "6204")).toEqual({
    domain: "seals-bearings",
    category: "seals-bearings:bearings",
    sort: "price:asc",
    q: "6204",
  });
  // /search too: the query to edit, and the scope.
  await expect(page.getByRole("banner").getByRole("searchbox")).toHaveValue("6204");
  await expect(chip(page)).toHaveText("Bearings");
  await context.close();
});

test("leaving a scoped page inside the site leaves its scope behind", async ({ page }) => {
  await page.goto("/shops/shop-a");
  await expect(chip(page)).toHaveText("Shop A");
  await page.getByRole("banner").getByRole("link", { name: "Departments" }).click();
  await page.waitForURL(/\/departments$/);
  await expect(chip(page)).toHaveCount(0);
  await page.getByRole("contentinfo").getByRole("link", { name: "About" }).click();
  await page.waitForURL(/\/about$/);
  await expect(chip(page)).toHaveCount(0);
  await expect(page.getByRole("banner").getByRole("searchbox")).toHaveAttribute(
    "placeholder",
    "Part number or name",
  );
});

test("on a phone the chip sits under the field, which keeps the full width", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/departments/seals-bearings/bearings");
  const field = (await page.getByRole("banner").getByRole("searchbox").boundingBox())!;
  const scope = (await chip(page).boundingBox())!;
  expect(scope.y).toBeGreaterThan(field.y + field.height - 1);
  expect(field.width).toBeGreaterThan(300);
  // From `sm` it sits beside the field.
  await page.setViewportSize({ width: 1280, height: 900 });
  const wide = (await page.getByRole("banner").getByRole("searchbox").boundingBox())!;
  const beside = (await chip(page).boundingBox())!;
  expect(Math.abs(beside.y + beside.height / 2 - (wide.y + wide.height / 2))).toBeLessThan(4);
  expect(beside.x).toBeGreaterThan(wide.x + wide.width);
});
