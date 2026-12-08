import { expect, test, type Locator, type Page } from "@playwright/test";

/**
 * Rule S4 on a phone: every main control is at least 44px tall to a finger.
 *
 * Measured as the browser hit-tests it, not as the box is drawn: a control
 * can be drawn smaller with an invisible extension around it (the funnel in
 * the search field), and what counts is where a tap lands. So the height is the run of points along the
 * control's vertical centre line that `elementFromPoint` resolves to it.
 */

test.use({ viewport: { width: 390, height: 844 } });

const MIN = 44;

/** The control's tappable height, in CSS pixels. */
async function tapHeight(control: Locator): Promise<number> {
  return control.evaluate((element) => {
    element.scrollIntoView({ block: "center" });
    const box = element.getBoundingClientRect();
    const x = box.left + Math.min(box.width / 2, 8);
    const hits = (y: number) => {
      const found = document.elementFromPoint(x, y);
      return found !== null && (found === element || element.contains(found));
    };
    let top = box.top + box.height / 2;
    let bottom = top;
    while (top > box.top - 24 && hits(top - 1)) top -= 1;
    while (bottom < box.bottom + 24 && hits(bottom + 1)) bottom += 1;
    return bottom - top + 1;
  });
}

async function expectTappable(page: Page, controls: Record<string, Locator>) {
  for (const [name, control] of Object.entries(controls)) {
    await expect(control, name).toBeVisible();
    expect(await tapHeight(control), name).toBeGreaterThanOrEqual(MIN);
  }
}

test("the search page's controls", async ({ page }) => {
  await page.goto("/search?q=relay");
  await expectTappable(page, {
    "filters button": page.locator("[data-filters-button]"),
    "out of stock link": page.getByRole("link", { name: "6 more out of stock" }),
    sort: page.getByRole("combobox"),
    "list view": page.getByRole("button", { name: "List view" }),
    "grid view": page.getByRole("button", { name: "Grid view" }),
    "top category": page
      .getByRole("region", { name: /Top categories/ })
      .getByRole("link")
      .first(),
  });

  // The filters sheet's rows, each a whole label, its close and its button.
  await page.locator("[data-filters-button]").click();
  const panel = page.locator("[data-filters-panel]");
  await panel.evaluate((el) =>
    Promise.all(el.getAnimations().map((a) => a.finished.catch(() => undefined))),
  );
  await expectTappable(page, {
    "sheet close": panel.getByRole("button", { name: "Close filters" }),
    "In stock": panel.locator("label", { hasText: "In stock" }),
    "Checked recently": panel.locator("label", { hasText: "Checked recently" }),
    "2+ shops": panel.locator("label", { hasText: "Sold by 2+ shops" }),
    "price min": panel.getByRole("spinbutton", { name: "Min" }),
    "price max": panel.getByRole("spinbutton", { name: "Max" }),
    "any category": panel.locator("[data-filter-category='']"),
    "a category": panel.locator("[data-filter-category='tools:measurement']"),
    "show results": panel.getByRole("button", { name: "Show results" }),
  });
  await page.keyboard.press("Escape");

  // 36 with out of stock shown: more than the 30 a page holds.
  await page.goto("/search?q=relay&in_stock=all");
  await expectTappable(page, { "next page": page.getByRole("link", { name: "Next" }) });

  await page.goto("/search?q=relay&shop=shop-a");
  await expectTappable(page, {
    "search all shops": page.getByRole("link", { name: "Search all shops" }),
  });
});

test("a department page's controls", async ({ page }) => {
  await page.goto("/departments/seals-bearings");
  await expectTappable(page, {
    "back to all departments": page.getByRole("link", { name: "All departments", exact: true }),
    "filters button": page.locator("[data-filters-button]"),
    "out of stock link": page.getByRole("link", { name: "2 more out of stock" }),
    sort: page.getByRole("combobox"),
    "list view": page.getByRole("button", { name: "List view" }),
    "Browse pill": page.locator("[data-browse-pill]"),
  });

  // The levels of "Searching in", once the sheet has risen.
  await page.locator("[data-filters-button]").click();
  await page.locator("[data-filters-panel]").evaluate((el) =>
    Promise.all(el.getAnimations().map((a) => a.finished.catch(() => undefined))),
  );
  await expectTappable(page, {
    "a scope level": page.locator("[data-filters-panel] [data-scope-level=domain]"),
  });
  await page.keyboard.press("Escape");

  // The sheet's rows: a group, its chevron, and a category.
  await page.goto("/departments/electronics/resistors");
  await page.locator("[data-browse-pill]").click();
  const sheet = page.locator("dialog[data-browse-sheet]");
  // Measured once its 250ms rise is over, not while it moves.
  await sheet.evaluate((el) =>
    Promise.all(el.getAnimations().map((a) => a.finished.catch(() => undefined))),
  );
  await expectTappable(page, {
    "sheet close": sheet.getByRole("button", { name: "Close" }),
    "sheet group": sheet.locator("[data-tree-group='electronics:components']"),
    "sheet chevron": sheet.getByRole("button", { name: /Subcategories of Components/ }),
    "sheet category": sheet.getByRole("link", { name: /^Resistors/ }),
  });
  await page.keyboard.press("Escape");

  await page.goto("/departments/seals-bearings/oil-seals");
  const crumbs = page.getByRole("navigation", { name: "Breadcrumb" }).getByRole("link");
  await expect(crumbs).toHaveCount(3);
  for (const index of [0, 1, 2]) {
    await expectTappable(page, { [`breadcrumb ${index}`]: crumbs.nth(index) });
  }
});

test("the product page's controls", async ({ page }) => {
  await page.goto("/products/p-single");
  const crumbs = page.getByRole("navigation", { name: "Breadcrumb" }).getByRole("link");
  await expectTappable(page, {
    "bottom bar button": page.locator("[data-bottom-bar]").getByRole("link", { name: /View at/ }),
    "first breadcrumb": crumbs.first(),
    "sold by card": page.locator("[data-sold-by]"),
    "similar fact": page.locator("[data-fact=similar] a"),
    "next photo": page.getByRole("button", { name: "Next photo" }),
    "next similar products": page.getByRole("button", { name: "Next products" }),
    "read more": page.locator("summary", { hasText: "Read more" }),
  });

  await page.locator('a[data-photo="0"]').click();
  const viewer = page.locator("dialog[data-viewer]");
  await expectTappable(page, {
    "viewer close": viewer.getByRole("button", { name: "Close" }),
    "viewer next": viewer.getByRole("button", { name: "Next photo" }),
  });
  await page.keyboard.press("Escape");

  await page.goto("/products/p-multi");
  await expectTappable(page, { "shop tab": page.locator("[data-details-tab]").last() });

  await page.goto("/products/p-specs");
  await expectTappable(page, { "datasheet link": page.locator("[data-datasheet]").first() });

  await page.goto("/products/p-single");
  await expectTappable(page, {
    "contact button": page.locator('[data-contact-links="buttons"] a').first(),
  });
  await page.goto("/products/p-multi");
  await expectTappable(page, {
    "shop contact link": page.locator("[data-shop-contact-line] a[data-contact]").first(),
    "report a problem": page.locator("[data-report-button]"),
  });
});

test("the product page's shop-term controls (Phase 2)", async ({ page }) => {
  await page.goto("/products/p2-badges");
  await expectTappable(page, {
    "Fits N models": page.locator("details[data-fits] summary"),
  });
  await page.goto("/products/p2-options");
  await expectTappable(page, {
    "show more options": page.locator("[data-options-more] summary"),
    video: page.locator("a[data-video]"),
  });
  await page.goto("/products/p2-cheapopt");
  await expectTappable(page, {
    "a row's options": page.locator("[data-offer] details[data-options] summary"),
  });
  await page.goto("/products/p2-fits");
  await expectTappable(page, {
    "a row's Fits": page.locator("[data-offer] details[data-fits] summary"),
  });
});

test("nothing scrolls sideways at 320px on the Phase 2 product pages", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 700 });
  for (const id of [
    "p2-options",
    "p2-options-long",
    "p2-minorder",
    "p2-breaks",
    "p2-por",
    "p2-badges",
    "p2-multi",
    "p2-mixedmin",
    "p2-somepor",
    "p2-allpor",
    "p2-cheapopt",
    "p2-volume",
    "p2-mfrs",
    "p2-fits",
    "p2-longnotes",
  ]) {
    await page.goto(`/products/${id}`);
    await page.evaluate(() =>
      document.querySelectorAll("details").forEach((d) => d.setAttribute("open", "")),
    );
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow, id).toBeLessThanOrEqual(0);
  }
});

test("a shop page's contact links", async ({ page }) => {
  await page.goto("/shops/shop-a");
  const contact = page.locator("[data-shop-contact]");
  await expectTappable(page, {
    phone: contact.locator('a[data-contact="phone"]').first(),
    whatsapp: contact.locator('a[data-contact="whatsapp"]'),
    email: contact.locator('a[data-contact="email"]'),
    "other number": contact.getByRole("link", { name: "Call Shop A on 02 2345 6780" }),
    map: contact.locator('a[data-contact="map"]').first(),
    "branch number": contact.getByRole("link", { name: "Call Shop A Giza branch on 02 3333 4444" }),
    "branch map": contact.locator('a[data-contact="map"]').last(),
    sources: contact.locator("[data-contact-source]"),
    report: contact.locator('a[data-contact="report"]'),
  });
});

test("nothing scrolls sideways at 320px on the department pages", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 700 });
  for (const path of ["/departments/seals-bearings", "/departments/seals-bearings/oil-seals"]) {
    await page.goto(path);
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow, path).toBeLessThanOrEqual(0);
  }
});

test("the filters sheet fits 320px, on search, a shop and a department", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 640 });
  for (const path of [
    "/search?q=relay",
    "/shops/shop-a?category=electronics:ics",
    "/departments/seals-bearings/oil-seals",
  ]) {
    await page.goto(path);
    await page.locator("[data-filters-button]").click();
    const panel = page.locator("[data-filters-panel]");
    await expect(panel).toBeVisible();
    const overflow = await panel.evaluate((el) =>
      [...el.querySelectorAll<HTMLElement>("*")].some(
        (child) => child.getBoundingClientRect().right > window.innerWidth + 0.5,
      ),
    );
    expect(overflow, path).toBe(false);
    const sideways = await panel.evaluate((el) =>
      [...el.querySelectorAll<HTMLElement>("*")].some(
        (child) => child.scrollWidth > child.clientWidth + 1 && getComputedStyle(child).overflowX !== "visible",
      ),
    );
    expect(sideways, path).toBe(false);
  }
});
