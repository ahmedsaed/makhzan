import { expect, test } from "@playwright/test";

import {
  categoryChoice,
  filter,
  filtersButton,
  filtersPanel,
  openFilters,
  showResults,
} from "./helpers/filters";

/**
 * The URL is the only state. Every narrowing is a link or a GET form, so a
 * filtered view can be shared, bookmarked and reached with the back button —
 * and none of it needs JavaScript.
 */

test("search works with JavaScript disabled", async ({ browser }) => {
  // The home search is a plain GET form for exactly this reason.
  const context = await browser.newContext({ javaScriptEnabled: false });
  const page = await context.newPage();
  await page.goto("/");
  await page.getByRole("searchbox").fill("ESP32");
  await page.getByRole("button", { name: "Search" }).click();
  await expect(page).toHaveURL(/\/search\?q=ESP32/);
  await expect(page.getByText("ESP32-WROOM-32 DevKit V1").first()).toBeVisible();
  await context.close();
});

test("results are server-rendered, not hydrated into place", async ({ browser }) => {
  // With JavaScript off nothing can fetch or render on the client, so whatever
  // is here came from the server.
  const context = await browser.newContext({ javaScriptEnabled: false });
  const page = await context.newPage();
  await page.goto("/search?q=ESP32");
  await expect(page.locator("[data-view=list] [data-result=row]")).toHaveCount(2);
  await expect(page.getByText("EGP 185 – 210")).toBeVisible();
  await context.close();
});

test("home leads with one search field; other pages carry it in the header", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("searchbox")).toHaveCount(1);
  await page.goto("/search?q=ESP32");
  // The header field holds the query being shown, ready to edit.
  await expect(page.getByRole("searchbox")).toHaveValue("ESP32");
});

test("an identifier-shaped query explains why the order changed", async ({ page }) => {
  await page.goto("/search?q=ESP32");
  await expect(page.getByText(/ranked by identifier match first/)).toBeVisible();
});

test("a phrase gets no identifier band", async ({ page }) => {
  await page.goto("/search?q=digital%20caliper");
  await expect(page.getByText(/ranked by identifier match first/)).toHaveCount(0);
});

test("a filter narrows by navigation and can be undone", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/search?q=ESP32");
  await openFilters(page);
  await categoryChoice(page, /Integrated Circuits/).check();
  await showResults(page);
  await expect(page).toHaveURL(/category=electronics%3Aics/);

  // The filter in force is counted on the funnel, so the result count is explained.
  await expect(filtersButton(page)).toHaveAccessibleName("Filters, 1 in use");
  await page.goBack();
  await expect(page).not.toHaveURL(/category=/);
  await expect(filtersButton(page)).toHaveAccessibleName("Filters");
});

test("a filter turns its parameter on and off", async ({ page }) => {
  await page.goto("/search?q=ESP32");
  await openFilters(page);
  await filter(page, "Sold by 2+ shops").check();
  await showResults(page);
  await expect(page).toHaveURL(/min_suppliers=2/);
  await openFilters(page);
  await expect(filter(page, "Sold by 2+ shops")).toBeChecked();
  await filter(page, "Sold by 2+ shops").uncheck();
  await showResults(page);
  await expect(page).not.toHaveURL(/min_suppliers/);
});

test("the list/grid choice is remembered", async ({ page }) => {
  await page.goto("/search?q=ESP32");
  await expect(page.locator("[data-view=list]")).toBeVisible();
  await page.getByRole("button", { name: "Grid view" }).click();
  await expect(page.locator("[data-view=grid] [data-result=card]")).toHaveCount(2);

  await page.reload();
  await expect(page.locator("[data-view=grid]")).toBeVisible();
  await expect(page.getByRole("button", { name: "Grid view" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
});

test("on a phone the filters open as a sheet", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/search?q=ESP32");
  await expect(filtersPanel(page)).toBeHidden();
  const sheet = await openFilters(page);
  await expect(page.getByRole("dialog", { name: "Filters" })).toBeVisible();
  await expect(categoryChoice(page, /Integrated Circuits/)).toBeVisible();
  await page.getByRole("button", { name: "Close filters" }).click();
  await expect(sheet).toBeHidden();
});

test("nothing scrolls sideways at 320px", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 700 });
  for (const path of ["/", "/search?q=ESP32", "/products/prod-1", "/departments/electronics"]) {
    await page.goto(path);
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow, path).toBeLessThanOrEqual(0);
  }
});

test("empty results say so instead of showing an empty list", async ({ page }) => {
  await page.goto("/search?q=nothing");
  await expect(page.getByText("Nothing matched")).toBeVisible();
});

test("a category is addressed through its department, never a bare slug", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/departments/electronics");
  const tree = page
    .getByRole("complementary")
    .getByRole("navigation", { name: "Browse Electronics" });
  await tree.getByRole("button", { name: "Subcategories of Components" }).click();
  await tree.getByRole("link", { name: /Integrated Circuits/ }).click();
  await expect(page).toHaveURL("/departments/electronics/ics");
});

test("an unknown department is a 404, not an empty page", async ({ page }) => {
  const response = await page.goto("/departments/not-a-department");
  expect(response?.status()).toBe(404);
});

test("the crawling policy is reachable and indexable", async ({ page }) => {
  // The page to point a supplier at. It must not depend on the API, and must
  // not be noindex — being findable is half its purpose.
  await page.goto("/how-we-crawl");
  await expect(page.getByRole("heading", { level: 1, name: "How we crawl" })).toBeVisible();
  await expect(page.getByText("We fetch it before anything else", { exact: false })).toBeVisible();
  await expect(page.getByRole("link", { name: "crawler@makhzan.merope.dev" })).toHaveAttribute(
    "href",
    "mailto:crawler@makhzan.merope.dev",
  );
  await expect(page.locator('meta[name="robots"][content*="noindex"]')).toHaveCount(0);
});

test("the footer groups its links: makhzan, for shops, legal", async ({ page }) => {
  await page.goto("/");
  const footer = page.getByRole("contentinfo");
  const groups: [string, [string, string][]][] = [
    [
      "makhzan",
      [
        ["About", "/about"],
        ["How we use AI", "/how-we-use-ai"],
        ["FAQ", "/faq"],
        ["Contact", "/contact"],
      ],
    ],
    [
      "For shops",
      [
        ["For suppliers", "/for-suppliers"],
        ["How we crawl", "/how-we-crawl"],
      ],
    ],
    [
      "Legal",
      [
        ["Privacy", "/privacy"],
        ["Terms", "/terms"],
      ],
    ],
  ];
  // One landmark, the groups inside it as lists named by their headings.
  await expect(footer.getByRole("navigation")).toHaveCount(1);
  const nav = footer.getByRole("navigation", { name: "Footer" });
  for (const [title, links] of groups) {
    const list = nav.getByRole("list", { name: title, exact: true });
    for (const [name, href] of links) {
      await expect(list.getByRole("link", { name, exact: true })).toHaveAttribute("href", href);
    }
  }
});

test("the footer theme control overrides the device", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "light" });
  await page.goto("/");
  await expect(page.locator("html")).not.toHaveClass(/dark/);
  await page.getByRole("button", { name: "Dark" }).click();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await page.getByRole("button", { name: "Device" }).click();
  await expect(page.locator("html")).not.toHaveClass(/dark/);
});

test("the theme follows the device by default", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "dark" });
  await page.goto("/");
  await expect(page.locator("html")).toHaveClass(/dark/);
});
