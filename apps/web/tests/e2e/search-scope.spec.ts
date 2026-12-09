import { expect, test, type Page } from "@playwright/test";

/**
 * A new search from the header keeps what the page is narrowed to — shop,
 * department, category — and the standing filters (In stock, Checked
 * recently, 2+ shops, sort), and drops what belonged to the last results
 * (price range, page). Those are the filters panel's controls, each belonging
 * to the header's form (components/filters-panel.tsx, lib/filters.ts). With
 * JavaScript it stays on the page the visitor is on when that page can show
 * the result (`searchTarget`); without it, it goes to /search.
 *
 * A search from the Resistors page once searched all of Electronics, and one
 * from a filtered /search kept nothing but the query.
 */

/** Type words in the header's field and press Enter: where it lands, and the
 *  parameters (their order is the form's, not a contract). */
async function searchFrom(
  page: Page,
  query: string,
): Promise<{ path: string; params: Record<string, string> }> {
  const field = page.getByRole("banner").getByRole("searchbox");
  await field.fill(query);
  await field.press("Enter");
  await page.waitForURL((url) => url.searchParams.get("q") === query);
  const url = new URL(page.url());
  return { path: url.pathname, params: Object.fromEntries(url.searchParams) };
}

const field = (page: Page) => page.getByRole("banner").getByRole("searchbox");
const panel = (page: Page) => page.locator("[data-filters-panel]");
const openFilters = async (page: Page) => {
  await page.locator("[data-filters-button]").click();
  await expect(panel(page)).toBeVisible();
};
const place = (page: Page, value: string) => panel(page).locator(`[data-place="${value}"] input`);

test("a category page's search stays on the category page", async ({ page }) => {
  await page.goto("/departments/seals-bearings/bearings");
  await expect(field(page)).toHaveAttribute("placeholder", "Search in Bearings");
  expect(await searchFrom(page, "6204")).toEqual({
    path: "/departments/seals-bearings/bearings",
    params: { q: "6204" },
  });
  // The words are in the field to edit, the heading says what it lists, and
  // the next search keeps the place.
  await expect(field(page)).toHaveValue("6204");
  await expect(field(page)).toHaveAttribute("placeholder", "Search in Bearings");
  await expect(page.locator("[data-catalogue-count]")).toContainText("matching “6204”");
  await openFilters(page);
  await expect(place(page, "seals-bearings:bearings")).toBeChecked();
});

test("a department page's search stays in the department, or the category it narrows to", async ({
  page,
}) => {
  await page.goto("/departments/seals-bearings");
  await expect(field(page)).toHaveAttribute("placeholder", "Search in Seals & Bearings");
  expect(await searchFrom(page, "seal")).toEqual({
    path: "/departments/seals-bearings",
    params: { q: "seal" },
  });

  await page.goto("/departments/seals-bearings?category=seals-bearings:o-rings");
  await expect(field(page)).toHaveAttribute("placeholder", "Search in O-Rings");
  expect(await searchFrom(page, "nbr")).toEqual({
    path: "/departments/seals-bearings/o-rings",
    params: { q: "nbr" },
  });
});

test("a filtered search keeps its scope and standing filters, and drops price and page", async ({
  page,
}) => {
  await page.goto(
    "/search?q=relay&domain=electronics&category=electronics%3Aresistors&in_stock=all&stale=all&min_suppliers=2&sort=price%3Aasc&min_price=10&max_price=90&offset=30",
  );
  await expect(field(page)).toHaveAttribute("placeholder", "Search in Resistors");
  expect(await searchFrom(page, "10k")).toEqual({
    path: "/search",
    params: {
      q: "10k",
      category: "electronics:resistors",
      in_stock: "all",
      stale: "all",
      min_suppliers: "2",
      sort: "price:asc",
    },
  });
});

test("a price applied from the panel belongs to those results, not the next search", async ({
  page,
}) => {
  await page.goto("/search?q=relay");
  await openFilters(page);
  await panel(page).getByRole("spinbutton", { name: "Max" }).fill("300");
  // Closing the panel applies it.
  await page.keyboard.press("Escape");
  await page.waitForURL(/max_price=300/);
  expect((await searchFrom(page, "relay module")).params).toEqual({ q: "relay module" });
  // Show results with the words unchanged keeps it as it stands.
  await openFilters(page);
  await panel(page).getByRole("spinbutton", { name: "Max" }).fill("200");
  await panel(page).getByRole("button", { name: "Show results" }).click();
  await page.waitForURL(/max_price=200/);
  expect(new URL(page.url()).searchParams.get("q")).toBe("relay module");
});

test("a shop's page, narrowed to a category, keeps both and stays on the shop", async ({
  page,
}) => {
  await page.goto("/shops/shop-a?category=electronics:ics");
  await expect(field(page)).toHaveAttribute(
    "placeholder",
    "Search in Integrated Circuits at Shop A",
  );
  expect(await searchFrom(page, "lm358")).toEqual({
    path: "/shops/shop-a",
    params: { q: "lm358", category: "electronics:ics" },
  });
  await expect(field(page)).toHaveValue("lm358");
  await expect(page.getByRole("heading", { name: "Products matching “lm358”" })).toBeVisible();
});

test("picking every department searches wider, and the standing filters stay", async ({ page }) => {
  await page.goto("/departments/seals-bearings/bearings?in_stock=all");
  await openFilters(page);
  await place(page, "").check();
  await panel(page).getByRole("button", { name: "Show results" }).click();
  await page.waitForURL(/\/search\?/);
  expect(Object.fromEntries(new URL(page.url()).searchParams)).toEqual({
    in_stock: "all",
    all: "1",
  });
  // Nothing narrowed any more: every product, and the placeholder says so.
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("All products");
  await expect(field(page)).toHaveAttribute("placeholder", "Part number or name");
});

test("picking the department from a category page goes to the department's page", async ({
  page,
}) => {
  await page.goto("/departments/seals-bearings/bearings?in_stock=all");
  await openFilters(page);
  await place(page, "seals-bearings").check();
  await panel(page).getByRole("button", { name: "Show results" }).click();
  await page.waitForURL("/departments/seals-bearings?in_stock=all");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Seals & Bearings");
});

test("the scope and filters are in the server's HTML, and hold without JavaScript", async ({
  browser,
}) => {
  const context = await browser.newContext({ javaScriptEnabled: false });
  const page = await context.newPage();
  await page.goto("/departments/seals-bearings/bearings?sort=price:asc");
  await expect(field(page)).toHaveAttribute("placeholder", "Search in Bearings");
  // Without JavaScript the form goes to /search, as its action says.
  const sent = await searchFrom(page, "6204");
  expect(sent.path).toBe("/search");
  expect(sent.params).toMatchObject({
    category: "seals-bearings:bearings",
    sort: "price:asc",
    q: "6204",
  });
  // The picker's `place` became the contract's `category` on the way.
  expect(sent.params).not.toHaveProperty("place");
  // The form sends In stock and Checked recently as "on" ahead of a hidden
  // "all", and the empty price fields; /search redirects that to the tidy
  // address the header would have navigated to with JavaScript.
  const url = new URL(page.url());
  expect(url.searchParams.getAll("in_stock")).toEqual([]);
  expect(url.searchParams.getAll("stale")).toEqual([]);
  expect(url.searchParams.has("min_price")).toBe(false);
  expect(url.searchParams.has("max_price")).toBe(false);
  expect(Object.fromEntries(url.searchParams)).toEqual({
    q: "6204",
    category: "seals-bearings:bearings",
    sort: "price:asc",
  });
  // /search too: the query to edit, the scope, and the defaults still in force.
  await expect(field(page)).toHaveValue("6204");
  await expect(field(page)).toHaveAttribute("placeholder", "Search in Bearings");
  await expect(page.locator("[data-filters-button]")).toHaveAccessibleName("Filters, 1 in use");
  await expect(page.locator("[data-count]")).toContainText("in stock");
  await context.close();
});

test("leaving a scoped page inside the site leaves its scope and the funnel behind", async ({
  page,
}) => {
  await page.goto("/shops/shop-a");
  await expect(field(page)).toHaveAttribute("placeholder", "Search in Shop A");
  await expect(page.locator("[data-filters-button]")).toBeVisible();
  await page.getByRole("banner").getByRole("link", { name: "Departments" }).click();
  await page.waitForURL(/\/departments$/);
  await expect(field(page)).toHaveAttribute("placeholder", "Part number or name");
  await expect(page.locator("[data-filters-button]")).toHaveCount(0);
  await page.getByRole("contentinfo").getByRole("link", { name: "About" }).click();
  await page.waitForURL(/\/about$/);
  await expect(page.locator("[data-filters-button]")).toHaveCount(0);
  await expect(field(page)).toHaveAttribute("placeholder", "Part number or name");
});

test("on a phone the field keeps the full width, the funnel inside it", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/departments/seals-bearings/bearings");
  const box = (await page.locator("[data-search-field]").boundingBox())!;
  const button = (await page.locator("[data-filters-button]").boundingBox())!;
  expect(box.width).toBeGreaterThan(350);
  // At the field's end, inside its border.
  expect(button.x + button.width).toBeLessThanOrEqual(box.x + box.width);
  expect(button.x + button.width).toBeGreaterThan(box.x + box.width - 3);
  expect(button.y).toBeGreaterThanOrEqual(box.y);
  expect(button.y + button.height).toBeLessThanOrEqual(box.y + box.height);
});
