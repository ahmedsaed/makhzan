import { expect, test, type Locator, type Page } from "@playwright/test";

import {
  filtersButton,
  filtersPanel,
  filtersPill,
  openFilters,
  place,
  settled,
  showResults,
} from "./helpers/filters";

/**
 * Layout B on the department, group and category pages (docs/DESIGN.md,
 * "Department and category"; the owner's choice of 18 November 2026): the
 * department's tree as a sticky sidebar from `md`, its counts the facets of
 * the page's own search and its links keeping the filters in force; on a
 * phone no category row at all, but a floating "{place} · Filters" pill, on
 * every page that lists products, that opens the filters panel with its
 * category tree (December 2026). Stub data: the Electronics groups in
 * tests/e2e/stub-api.mjs, Seals & Bearings in tests/e2e/fixtures/departments.mjs.
 */

const sidebar = (page: Page, department = "Electronics") =>
  page.getByRole("complementary").getByRole("navigation", { name: `Browse ${department}` });

async function noPageOverflow(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
}

test.describe("the sidebar, from a tablet up", () => {
  test.use({ viewport: { width: 1280, height: 900 } });

  test("lists the groups with their icons and counts, collapsed on the department page", async ({
    page,
  }) => {
    await page.goto("/departments/electronics");
    const tree = sidebar(page);
    await expect(tree.getByRole("link", { name: /^All of Electronics/ })).toHaveAttribute(
      "aria-current",
      "page",
    );
    const groups = tree.locator("[data-tree-group]");
    // The taxonomy's branches, whatever the filters; the counts are the
    // results' (the stub's two in-stock products, both Integrated Circuits).
    await expect(groups).toHaveCount(6);
    await expect(groups.first()).toHaveText(/^Components\s*2$/);
    await expect(tree.locator("[data-tree-group='electronics:tools']")).toHaveText(
      /^Tools & Equipment\s*0$/,
    );
    for (const ref of ["electronics:components", "electronics:tools", "electronics:power"]) {
      await expect(tree.locator(`svg[data-icon="${ref}"]`)).toHaveCount(1);
    }
    // No category shows until its group is opened.
    await expect(tree.locator("[data-tree-category]").first()).toBeHidden();
  });

  test("expands a group in place, its categories with their symbols and counts", async ({
    page,
  }) => {
    await page.goto("/departments/electronics");
    const tree = sidebar(page);
    const toggle = tree.locator("[data-tree-node='electronics:components'] button");
    await expect(toggle).toHaveAccessibleName("Subcategories of Components");
    await expect(toggle).toHaveAttribute("aria-expanded", "false");
    await toggle.click();
    await expect(toggle).toHaveAttribute("aria-expanded", "true");
    await expect(toggle).toHaveAccessibleName("Subcategories of Components");
    const ics = tree.locator("[data-tree-category='electronics:ics']");
    await expect(ics).toBeVisible();
    await expect(ics).toHaveText(/^Integrated Circuits\s*2$/);
    await expect(ics.locator('svg[data-icon="electronics:ics"]')).toHaveCount(1);
    await expect(ics).toHaveAttribute("href", "/departments/electronics/ics");
  });

  test("on a category page, expands its group and outlines the category", async ({ page }) => {
    await page.goto("/departments/electronics/resistors");
    const tree = sidebar(page);
    const here = tree.locator("[data-tree-category='electronics:resistors']");
    await expect(here).toBeVisible();
    await expect(here).toHaveAttribute("aria-current", "page");
    const style = await here.evaluate((el) => {
      const s = getComputedStyle(el);
      return { outline: s.outlineStyle, weight: s.fontWeight, fill: s.backgroundColor };
    });
    expect(style.outline).toBe("solid");
    expect(Number(style.weight)).toBeGreaterThanOrEqual(600);
    // Outlined, never filled.
    expect(style.fill).toMatch(/rgba\(0, 0, 0, 0\)|transparent/);
    await expect(tree.locator("[data-tree-group='electronics:power']")).toBeVisible();
    await expect(tree.locator("[data-tree-category='electronics:batteries']")).toBeHidden();
  });

  test("links a group of one category straight to it", async ({ page }) => {
    await page.goto("/departments/electronics");
    await expect(sidebar(page).locator("[data-tree-group='electronics:other']")).toHaveAttribute(
      "href",
      "/departments/electronics/accessories",
    );
    await page.goto("/departments/electronics/accessories");
    await expect(sidebar(page).locator("[data-tree-group='electronics:other']")).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  test("draws a drawn department's icons, keyed by ref", async ({ page }) => {
    // Seals & Bearings has its set now; a department still undrawn shows plain
    // categories, which tests/browse-tree.test.tsx covers.
    await page.goto("/departments/seals-bearings/seals");
    const tree = sidebar(page, "Seals & Bearings");
    // Seals & Gaskets is open; Bearings & Transmission's categories are collapsed.
    await expect(tree.locator("[data-tree-category]:visible")).toHaveCount(4);
    // The fixture's group refs are not the taxonomy's, so they keep the department icon.
    await expect(tree.locator("[data-tree-group] svg[data-department-icon]")).toHaveCount(2);
    await expect(
      tree.locator("[data-tree-category] svg[data-icon='seals-bearings:o-rings']"),
    ).toHaveCount(1);
  });

  test("stays in view while the products scroll, and scrolls by itself", async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 500 });
    await page.goto("/departments/electronics/resistors?in_stock=all&stale=all");
    const box = page.locator("aside > div").first();
    expect(await box.evaluate((el) => getComputedStyle(el).position)).toBe("sticky");
    expect(await box.evaluate((el) => getComputedStyle(el).overflowY)).toBe("auto");
  });

  test("opens the filters panel under the header's field", async ({ page }) => {
    await page.goto("/departments/electronics/resistors");
    const panel = await openFilters(page);
    const field = (await page.locator("[data-search-field]").boundingBox())!;
    const f = (await panel.boundingBox())!;
    expect(Math.abs(f.x - field.x)).toBeLessThan(2);
    expect(f.y).toBeGreaterThan(field.y + field.height);
    // The page's place is the tree's pick, not a level of "Searching in".
    await expect(panel.locator("[data-scope-level]")).toHaveCount(0);
    await expect(place(page, "electronics:resistors")).toBeChecked();
  });

  test("leaves an empty price out of the address", async ({ page }) => {
    await page.goto("/departments/seals-bearings?in_stock=all");
    await openFilters(page);
    await filtersPanel(page).getByRole("spinbutton", { name: "Min" }).fill("40");
    await showResults(page);
    // With JavaScript it stays on the department's page.
    await expect(page).toHaveURL(/^[^?]*\/departments\/seals-bearings\?.*min_price=40/);
    expect(page.url()).not.toMatch(/max_price/);
    await openFilters(page);
    await filtersPanel(page).getByRole("spinbutton", { name: "Min" }).fill("");
    await showResults(page);
    await expect(page).not.toHaveURL(/min_price/);
    expect(page.url()).not.toMatch(/max_price/);
    expect(page.url()).toMatch(/in_stock=all/);
  });

  test("puts the filters in the panel, with no chip bar, no rail and no pill", async ({ page }) => {
    await page.goto("/departments/electronics/resistors");
    await expect(page.getByRole("navigation", { name: "Quick filters" })).toHaveCount(0);
    await expect(page.getByRole("complementary", { name: "Filters" })).toHaveCount(0);
    await expect(filtersButton(page)).toBeVisible();
    await expect(filtersPill(page)).toBeHidden();
    // The toolbar keeps the count, the sort and list/grid.
    await expect(page.locator("[data-count]")).toBeVisible();
    await expect(page.getByRole("combobox", { name: "Sort" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Grid view" })).toBeVisible();
  });
  test("counts what the filters leave, as the heading, the toolbar and the panel do", async ({
    page,
  }) => {
    await page.goto("/departments/seals-bearings?in_stock=all");
    const tree = sidebar(page, "Seals & Bearings");
    await expect(tree.getByRole("link", { name: /^All of Seals & Bearings/ })).toHaveText(
      /Bearings4$/,
    );
    await expect(tree.locator("[data-tree-group='seals-bearings:transmission']")).toHaveText(
      /Transmission2$/,
    );
    await expect(page.locator("[data-catalogue-count]")).toHaveText("4 products");
    await expect(page.locator("[data-count]")).toHaveText(/^4 results/);
    await openFilters(page);
    await expect(filtersPanel(page).locator("[data-place='seals-bearings']")).toHaveText(
      /Seals & Bearings\s*4$/,
    );
    await expect(
      filtersPanel(page).locator("[data-place='seals-bearings:transmission']"),
    ).toHaveText(/Transmission\s*2$/);
    // In stock only (the default), the out-of-stock bearings leave their group empty.
    await page.goto("/departments/seals-bearings");
    await expect(page.locator("[data-catalogue-count]")).toHaveText("2 products");
    await expect(
      sidebar(page, "Seals & Bearings").locator("[data-tree-group='seals-bearings:transmission']"),
    ).toHaveText(/Transmission0$/);
  });

  test("keeps the filters in force on every link, and they hold through a click", async ({
    page,
  }) => {
    await page.goto("/departments/seals-bearings?in_stock=all&min_price=10&offset=30");
    const tree = sidebar(page, "Seals & Bearings");
    const bearings = tree.locator("[data-tree-group='seals-bearings:transmission']");
    await expect(bearings).toHaveAttribute(
      "href",
      "/departments/seals-bearings/transmission?in_stock=all&min_price=10",
    );
    // Not a page of its own to a search engine: the canonical is the bare path.
    await expect(bearings).toHaveAttribute("rel", "nofollow");
    await bearings.click();
    await expect(page).toHaveURL(
      "/departments/seals-bearings/transmission?in_stock=all&min_price=10",
    );
    await expect(page.locator("[data-result]")).toHaveCount(2);
    // Plain links when nothing is in force.
    await page.goto("/departments/seals-bearings");
    await expect(
      sidebar(page, "Seals & Bearings").locator("[data-tree-group='seals-bearings:transmission']"),
    ).toHaveAttribute("href", "/departments/seals-bearings/transmission");
  });
});

test.describe("on a phone", () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });

  for (const width of [320, 390]) {
    test(`the filters sheet is drawn and usable at ${width}px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 700 });
      await page.goto("/departments/seals-bearings?in_stock=all");
      await filtersButton(page).tap();
      const panel = filtersPanel(page);
      await expect(panel).toBeVisible();
      await settled(panel);
      const f = (await panel.boundingBox())!;
      expect(Math.round(f.x)).toBe(0);
      expect(Math.round(f.width)).toBe(width);
      // Drawn on top: what is at its centre is the panel.
      const hit = await page.evaluate(
        ([x, y]) => Boolean(document.elementFromPoint(x, y)?.closest("[data-filters-panel]")),
        [f.x + f.width / 2, f.y + f.height / 2],
      );
      expect(hit).toBe(true);
      // And it works by touch, at the coordinates a finger would use.
      const min = panel.getByRole("spinbutton", { name: "Min" });
      await min.scrollIntoViewIfNeeded();
      const m = (await min.boundingBox())!;
      await page.touchscreen.tap(m.x + m.width / 2, m.y + m.height / 2);
      await page.keyboard.type("40");
      const apply = (await panel.getByRole("button", { name: "Show results" }).boundingBox())!;
      await page.touchscreen.tap(apply.x + apply.width / 2, apply.y + apply.height / 2);
      await expect(page).toHaveURL(/min_price=40/);
      await noPageOverflow(page);
    });
  }

  for (const [path, words] of [
    ["/departments/electronics/resistors", /^Resistors\s*· Filters$/],
    ["/departments/electronics/components", /^Components\s*· Filters$/],
    ["/departments/electronics", /^Electronics\s*· Filters$/],
    ["/search?q=relay", /^“relay”\s*· Filters$/],
    ["/search?q=relay&category=electronics:ics", /^Integrated Circuits\s*· Filters\s*1$/],
    ["/shops/shop-a", /^Shop A\s*· Filters$/],
  ] as const) {
    test(`${path} has the pill, naming where it is, and no category row`, async ({ page }) => {
      await page.goto(path);
      await expect(page.getByRole("navigation", { name: "Categories" })).toHaveCount(0);
      await expect(page.getByRole("complementary")).toBeHidden();
      const pill = filtersPill(page);
      await expect(pill).toBeVisible();
      await expect(pill).toHaveText(words);
      // Bottom centre, clear of the home bar.
      const box = (await pill.boundingBox())!;
      expect(Math.abs(box.x + box.width / 2 - 195)).toBeLessThan(2);
      expect(844 - (box.y + box.height)).toBeGreaterThanOrEqual(12);
      expect(Math.round(box.height)).toBe(44);
      // It opens the same panel as the header's funnel, tree and all.
      await pill.click();
      await expect(filtersPanel(page)).toBeVisible();
      await expect(pill).toHaveAttribute("aria-expanded", "true");
      await expect(filtersPanel(page).getByRole("radiogroup", { name: "Category" })).toBeVisible();
    });
  }

  test("the panel's tree starts on the page's place, its branch open", async ({ page }) => {
    await page.goto("/departments/electronics/resistors");
    await filtersPill(page).click();
    const panel = filtersPanel(page);
    await settled(panel);
    await expect(place(page, "electronics:resistors")).toBeChecked();
    await expect(place(page, "electronics:resistors")).toBeVisible();
    for (const ref of ["electronics", "electronics:components"]) {
      await expect(
        panel.locator(`[data-tree-node='${ref}'] > div:first-child > button`),
      ).toHaveAttribute("aria-expanded", "true");
    }
    // The page behind does not scroll.
    expect(await page.evaluate(() => getComputedStyle(document.documentElement).overflow)).toBe(
      "hidden",
    );
  });

  test("Escape closes it and gives focus back to the pill", async ({ page }) => {
    await page.goto("/departments/electronics/resistors");
    const pill = filtersPill(page);
    await pill.focus();
    await page.keyboard.press("Enter");
    await expect(filtersPanel(page)).toBeVisible();
    await page.keyboard.press("Tab");
    expect(
      await page.evaluate(() => Boolean(document.activeElement?.closest("[data-filters-panel]"))),
    ).toBe(true);
    await page.keyboard.press("Escape");
    await expect(filtersPanel(page)).toBeHidden();
    await expect(pill).toBeFocused();
    await expect(pill).toHaveAttribute("aria-expanded", "false");
    await expect(page).toHaveURL("/departments/electronics/resistors");
  });

  test("the results leave room for the pill under the last product", async ({ page }) => {
    // A shorter phone, so the fixture's few results run past the bottom of the
    // screen: at 844 they end above it, and the scroll below reaches no case.
    const height = 700;
    await page.setViewportSize({ width: 390, height });
    for (const path of ["/departments/seals-bearings?in_stock=all", "/search?q=relay"]) {
      await page.goto(path);
      // Scroll so the end of the results meets the bottom of the screen: where
      // the last card would sit under the pill if they left no room.
      await page.evaluate(() => {
        const main = document.querySelector("[data-results]")!;
        const end = main.getBoundingClientRect().bottom + window.scrollY - window.innerHeight;
        window.scrollTo(0, end);
      });
      const pill = filtersPill(page);
      await pill.focus(); // brings it back if the scroll hid it
      await expect(pill).toHaveAttribute("data-shown", "true");
      const last = (await page.locator("[data-result]").last().boundingBox())!;
      const box = (await pill.boundingBox())!;
      expect(last.y + last.height).toBeLessThanOrEqual(box.y);
    }
  });

  test("the footer ends with room for the pill too", async ({ page }) => {
    await page.goto("/departments/electronics");
    await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
    const pill = filtersPill(page);
    await pill.focus();
    const merope = (await page.getByRole("link", { name: "Merope" }).boundingBox())!;
    const box = (await pill.boundingBox())!;
    expect(merope.y + merope.height).toBeLessThanOrEqual(box.y);
  });

  test("slides away while scrolling down and comes back on scroll up", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 500 });
    await page.goto("/departments/seals-bearings?in_stock=all");
    const pill = filtersPill(page);
    await expect(pill).toHaveAttribute("data-shown", "true");
    await page.mouse.wheel(0, 300);
    await expect(pill).not.toHaveAttribute("data-shown");
    await expect.poll(() => pill.evaluate((el) => getComputedStyle(el).opacity)).toBe("0");
    await page.mouse.wheel(0, -120);
    await expect(pill).toHaveAttribute("data-shown", "true");
    // Keyboard focus always brings it back.
    await page.mouse.wheel(0, 300);
    await expect(pill).not.toHaveAttribute("data-shown");
    await pill.focus();
    await expect(pill).toHaveAttribute("data-shown", "true");
  });

  test("with reduced motion it shows and hides without animating", async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.setViewportSize({ width: 390, height: 500 });
    await page.goto("/departments/seals-bearings?in_stock=all");
    const pill = filtersPill(page);
    const duration = await pill.evaluate((el) =>
      parseFloat(getComputedStyle(el).transitionDuration),
    );
    expect(duration).toBeLessThan(0.001);
    await page.mouse.wheel(0, 300);
    await expect(pill).not.toHaveAttribute("data-shown");
    await expect.poll(() => pill.evaluate((el) => getComputedStyle(el).opacity)).toBe("0");
  });

  test("with JavaScript off the pill opens the panel, every branch of its tree open", async ({
    browser,
  }) => {
    const context = await browser.newContext({
      javaScriptEnabled: false,
      viewport: { width: 390, height: 844 },
    });
    const page = await context.newPage();
    await page.goto("/departments/seals-bearings/o-rings?in_stock=all");
    await filtersPill(page).click();
    await expect(filtersPanel(page)).toBeVisible();
    await settled(filtersPanel(page));
    // Folds do nothing without JavaScript, so nothing is folded away: the
    // bearings, in another group, are there to pick.
    const bearings = place(page, "seals-bearings:bearings");
    await bearings.scrollIntoViewIfNeeded();
    await expect(bearings).toBeVisible();
    await bearings.check();
    await showResults(page, /\/search\?/);
    await expect(page).toHaveURL(/\/search\?.*category=seals-bearings%3Abearings/);
    expect(page.url()).not.toContain("place=");
    await context.close();
  });
});

for (const width of [320, 375, 390]) {
  test.describe(`at ${width}px`, () => {
    test.use({ viewport: { width, height: 800 } });
    for (const path of [
      "/departments/electronics",
      "/departments/electronics/components",
      "/departments/electronics/resistors",
      "/departments/seals-bearings/seals",
    ]) {
      test(`${path} does not scroll sideways`, async ({ page }) => {
        await page.goto(path);
        await noPageOverflow(page);
        await filtersPill(page).click();
        await noPageOverflow(page);
      });
    }
  });
}

test.describe("both themes", () => {
  for (const scheme of ["light", "dark"] as const) {
    test(`the panel and the pill sit on the ${scheme} surface`, async ({ browser }) => {
      const context = await browser.newContext({
        colorScheme: scheme,
        viewport: { width: 390, height: 844 },
      });
      const page = await context.newPage();
      await page.goto("/departments/electronics/resistors");
      const surface = scheme === "light" ? "rgb(255, 255, 255)" : "rgb(27, 29, 33)";
      const pill = filtersPill(page);
      expect(await pill.evaluate((el) => getComputedStyle(el).backgroundColor)).toBe(surface);
      await pill.click();
      expect(await filtersPanel(page).evaluate((el) => getComputedStyle(el).backgroundColor)).toBe(
        surface,
      );
      await context.close();
    });
  }
});

// The owner's sheet-motion mockup, option A (18 November 2026), its fold control a
// chevron since December (the funnel is the search field's filters button),
// first the Browse sheet's, now the filters panel's category tree on a phone.
test.describe("the panel's tree on a phone, option A", () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });

  // Both of the department's groups have results with out of stock shown;
  // the page's own, Seals & Gaskets, is open, Bearings & Transmission folded.
  async function openSheet(page: Page) {
    await page.goto("/departments/seals-bearings/o-rings?in_stock=all");
    await filtersPill(page).click();
    const sheet = filtersPanel(page);
    await settled(sheet);
    return sheet;
  }

  test("a group is two separate tinted buttons, 44px, 6px apart", async ({ page }) => {
    const sheet = await openSheet(page);
    const node = sheet.locator("[data-tree-node='seals-bearings:transmission']");
    await node.scrollIntoViewIfNeeded();
    const name = node.locator("[data-place='seals-bearings:transmission']");
    const funnel = node.locator("button[data-fold-toggle]");
    const n = (await name.boundingBox())!;
    const f = (await funnel.boundingBox())!;
    expect(Math.round(n.height)).toBe(44);
    expect(Math.round(f.height)).toBe(44);
    expect(Math.round(f.width)).toBe(44);
    expect(Math.round(f.x - (n.x + n.width))).toBe(6);
    const style = (el: Locator) =>
      el.evaluate((e) => {
        const s = getComputedStyle(e);
        return { bg: s.backgroundColor, radius: s.borderTopLeftRadius };
      });
    const ns = await style(name);
    const fs = await style(funnel);
    expect(ns.bg).toBe(fs.bg);
    expect(ns.bg).not.toMatch(/rgba\(0, 0, 0, 0\)/);
    expect(ns.radius).toBe("8px");
    expect(fs.radius).toBe("8px");
    await expect(funnel.locator("svg.lucide-chevron-down")).toHaveCount(1);
    await expect(funnel).toHaveAccessibleName("Subcategories of Bearings & Transmission");
  });

  test("every level's chevron sits in one column", async ({ page }) => {
    const sheet = await openSheet(page);
    // Seals & Bearings is open (department), and Seals & Gaskets inside it
    // (group): a department's chevron and its group's end at the same x.
    const toggles = sheet.locator("button[data-fold-toggle]:visible");
    const ends = new Set<number>();
    for (const toggle of await toggles.all()) {
      const box = await toggle.boundingBox();
      if (box && box.height > 0) ends.add(Math.round(box.x + box.width));
    }
    expect(await toggles.count()).toBeGreaterThan(1);
    expect([...ends]).toHaveLength(1);
  });

  test("an open group's chevron fills solid in chip-on", async ({ page }) => {
    const sheet = await openSheet(page);
    const chipOn = await page.evaluate(() => {
      const probe = document.createElement("span");
      probe.className = "bg-chip-on";
      document.body.append(probe);
      const color = getComputedStyle(probe).backgroundColor;
      probe.remove();
      return color;
    });
    const components = sheet.locator(
      "[data-tree-node='seals-bearings:seals'] > div:first-child > button[data-fold-toggle]",
    );
    await expect(components).toHaveAttribute("aria-expanded", "true");
    await expect
      .poll(() => components.evaluate((e) => getComputedStyle(e).backgroundColor))
      .toBe(chipOn);
    const tools = sheet.locator(
      "[data-tree-node='seals-bearings:transmission'] > div:first-child > button[data-fold-toggle]",
    );
    expect(await tools.evaluate((e) => getComputedStyle(e).backgroundColor)).not.toBe(chipOn);
    await tools.click();
    await expect(tools).toHaveAttribute("aria-expanded", "true");
    await expect
      .poll(() => tools.evaluate((e) => getComputedStyle(e).backgroundColor))
      .toBe(chipOn);
  });

  test("a group opens by grid rows, its categories in the page all along", async ({ page }) => {
    const sheet = await openSheet(page);
    const fold = sheet.locator("[data-tree-node='seals-bearings:transmission'] [data-fold]");
    expect(await fold.evaluate((e) => getComputedStyle(e).transitionProperty)).toContain(
      "grid-template-rows",
    );
    expect(await fold.evaluate((e) => e.getBoundingClientRect().height)).toBe(0);
    await sheet
      .locator("[data-tree-node='seals-bearings:transmission'] > div:first-child > button")
      .click();
    await expect
      .poll(() => fold.evaluate((e) => e.getBoundingClientRect().height))
      .toBeGreaterThan(40);
    await expect(place(page, "seals-bearings:bearings")).toBeVisible();
    // Opening a fold applies nothing.
    await expect(page).toHaveURL("/departments/seals-bearings/o-rings?in_stock=all");
  });

  test("the row picked is outlined, never filled", async ({ page }) => {
    const sheet = await openSheet(page);
    const row = sheet.locator("[data-place='seals-bearings:o-rings']");
    const style = await row.evaluate((el) => {
      const s = getComputedStyle(el);
      return { outline: s.outlineStyle, weight: s.fontWeight };
    });
    expect(style.outline).toBe("solid");
    expect(Number(style.weight)).toBeGreaterThanOrEqual(600);
  });

  test("an open group's rows have room for a focus ring", async ({ page }) => {
    const sheet = await openSheet(page);
    const room = await sheet
      .locator("[data-tree-node='seals-bearings:seals'] [data-fold] > div")
      .evaluate((clip) => {
        const box = clip.getBoundingClientRect();
        const rows = [...clip.querySelectorAll("label")].map((a) => a.getBoundingClientRect());
        return {
          top: rows[0].top - box.top,
          bottom: box.bottom - rows[rows.length - 1].bottom,
          right: Math.min(...rows.map((l) => box.right - l.right)),
        };
      });
    // A 2px ring 2px out reaches 4px past the row.
    expect(room.top).toBeGreaterThanOrEqual(4);
    expect(room.bottom).toBeGreaterThanOrEqual(4);
    expect(room.right).toBeGreaterThanOrEqual(4);
  });

  test("the radios move by arrow keys, their focus ring visible", async ({ page }) => {
    const sheet = await openSheet(page);
    const link = await linkColour(page);
    const rings = place(page, "seals-bearings:o-rings");
    await rings.focus();
    await page.keyboard.press("Shift+Tab");
    await page.keyboard.press("Tab");
    await expect(rings).toBeFocused();
    const ring = await rings.evaluate((el) => ({
      colour: getComputedStyle(el).outlineColor,
      visible: el.matches(":focus-visible"),
    }));
    expect(ring).toEqual({ colour: link, visible: true });
    // Arrow keys pick the next row in view, and that is all they do.
    await page.keyboard.press("ArrowUp");
    await expect(place(page, "seals-bearings:seals")).toBeChecked();
    await expect(place(page, "seals-bearings:seals")).toBeFocused();
    await expect(sheet).toBeVisible();
    await expect(page).toHaveURL("/departments/seals-bearings/o-rings?in_stock=all");
  });

  test("a swipe down past the threshold glides it out and closes it", async ({ page }) => {
    const sheet = await openSheet(page);
    const handle = (await sheet.locator("[data-sheet-handle]").boundingBox())!;
    const x = handle.x + handle.width / 4;
    const y = handle.y + 10;
    await page.mouse.move(x, y);
    await page.mouse.down();
    for (let step = 1; step <= 10; step++) {
      await page.mouse.move(x, y + step * 20);
      // The sheet follows the finger.
      if (step === 5) {
        expect(await sheet.evaluate((el) => (el as HTMLElement).style.transform)).toBe(
          "translateY(100px)",
        );
      }
    }
    await page.mouse.up();
    await expect(sheet).toBeHidden();
    // Nothing changed, so closing applied nothing.
    await expect(page).toHaveURL("/departments/seals-bearings/o-rings?in_stock=all");
  });

  test("a short, slow swipe springs back", async ({ page }) => {
    const sheet = await openSheet(page);
    const handle = (await sheet.locator("[data-sheet-handle]").boundingBox())!;
    const x = handle.x + handle.width / 4;
    const y = handle.y + 10;
    await page.mouse.move(x, y);
    await page.mouse.down();
    await page.mouse.move(x, y + 40, { steps: 8 });
    await page.waitForTimeout(120); // held still: no flick
    await page.mouse.up();
    expect(await sheet.evaluate((el) => (el as HTMLElement).style.transition)).toBe(
      "transform 380ms cubic-bezier(0.3, 1.35, 0.5, 1)",
    );
    await expect.poll(() => sheet.evaluate((el) => (el as HTMLElement).style.transform)).toBe("");
    await expect(sheet).toBeVisible();
  });
});

test("the sidebar's current item shows the focus ring under keyboard focus", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/departments/electronics/resistors");
  const link = await linkColour(page);
  const here = sidebar(page).locator("[data-tree-category='electronics:resistors']");
  // Reach it by keyboard from its group's chevron, through the categories before it.
  await sidebar(page).locator("[data-tree-node='electronics:components'] button").focus();
  for (let i = 0; i < 6 && !(await here.evaluate((el) => el === document.activeElement)); i++) {
    await page.keyboard.press("Tab");
  }
  await expect(here).toBeFocused();
  const ring = await here.evaluate((el) => {
    const s = getComputedStyle(el);
    return { colour: s.outlineColor, offset: s.outlineOffset };
  });
  expect(ring).toEqual({ colour: link, offset: "2px" });
});

/** The `link` token as the browser computes it. */
async function linkColour(page: Page) {
  return page.evaluate(() => {
    const probe = document.createElement("span");
    probe.className = "text-link";
    document.body.append(probe);
    const colour = getComputedStyle(probe).color;
    probe.remove();
    return colour;
  });
}

test("the pill fits a long place name at 390px rather than cutting it short", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/departments/seals-bearings");
  const name = filtersPill(page).locator("span.truncate");
  await expect(name).toHaveText("Seals & Bearings");
  expect(await name.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
  const box = (await filtersPill(page).boundingBox())!;
  expect(Math.abs(box.x + box.width / 2 - 195)).toBeLessThan(1);
});
