/**
 * The filters panel (components/filters-panel.tsx, lib/filters.ts): every
 * control belongs to the header's form, the default-on toggles round-trip in a
 * plain GET, and the header writes the shortest URL that means the same.
 */
import { render, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { FiltersPanel } from "@/components/filters-panel";
import { SEARCH_FORM_ID, filtersInForce, normalizeSearch, scopeLevels } from "@/lib/filters";
import { parseResultsQuery } from "@/lib/results-query";

/** What a plain GET of the panel's controls sends, in the browser's order. */
function submitted(container: HTMLElement): [string, string][] {
  const out: [string, string][] = [];
  for (const el of container.querySelectorAll<HTMLInputElement>("input[name]")) {
    if ((el.type === "checkbox" || el.type === "radio") && !el.checked) continue;
    out.push([el.name, el.value]);
  }
  return out;
}

/** The URL's reading of it: repeated keys as Next hands them to a page. */
function asRaw(pairs: [string, string][]): Record<string, string | string[]> {
  const raw: Record<string, string | string[]> = {};
  for (const [key, value] of pairs) {
    const had = raw[key];
    raw[key] = had === undefined ? value : [...(Array.isArray(had) ? had : [had]), value];
  }
  return raw;
}

describe("scopeLevels", () => {
  it("lists shop, department and category, broadest first", () => {
    const query = { shop: "shop-a", domain: "electronics", category: "electronics:ics" };
    expect(
      scopeLevels(query, {
        shopName: "Shop A",
        names: new Map([["electronics:ics", "Integrated Circuits"]]),
        categoryLevel: true,
      }).map((l) => [l.name, l.value, l.label]),
    ).toEqual([
      ["shop", "shop-a", "Shop A"],
      ["domain", "electronics", "Electronics"],
      ["category", "electronics:ics", "Integrated Circuits"],
    ]);
  });

  it("leaves the category to the Category list where there is one", () => {
    expect(
      scopeLevels({ domain: "electronics", category: "electronics:ics" }, { categoryLevel: false }),
    ).toHaveLength(1);
  });
});

describe("filtersInForce", () => {
  it("is zero on a plain search", () => {
    expect(filtersInForce(parseResultsQuery({ q: "relay" }))).toBe(0);
  });

  it("counts each level, 2+ shops, a price range once, and defaults turned off", () => {
    expect(
      filtersInForce({
        ...parseResultsQuery({
          q: "relay",
          domain: "electronics",
          category: "electronics:ics",
          min_suppliers: "2",
          min_price: "10",
          max_price: "90",
          in_stock: "all",
          stale: "all",
        }),
      }),
    ).toBe(6);
  });

  it("counts Checked recently against the page's own default", () => {
    const shown = { freshByDefault: false };
    expect(filtersInForce({ ...parseResultsQuery({}, shown), shop: "stale-shop" })).toBe(1);
    expect(filtersInForce({ ...parseResultsQuery({ stale: "hide" }, shown), shop: "s" })).toBe(2);
  });
});

describe("normalizeSearch", () => {
  const url = (pairs: [string, string][], options = {}) =>
    normalizeSearch(pairs, options).toString();

  it("drops the defaults and the empty fields", () => {
    expect(
      url([
        ["q", "relay"],
        ["in_stock", "true"],
        ["in_stock", "all"],
        ["stale", "hide"],
        ["stale", "all"],
        ["min_price", ""],
        ["max_price", ""],
      ]),
    ).toBe("q=relay");
  });

  it("keeps what departs from them, in a fixed order", () => {
    expect(
      url([
        ["in_stock", "all"],
        ["stale", "all"],
        ["min_suppliers", "2"],
        ["q", "relay"],
        ["domain", "electronics"],
        ["max_price", "90"],
        ["sort", "price:asc"],
      ]),
    ).toBe(
      "q=relay&domain=electronics&in_stock=all&stale=all&min_suppliers=2&max_price=90&sort=price%3Aasc",
    );
  });

  it("reads Checked recently against a stale shop's default while the shop is kept", () => {
    const unticked: [string, string][] = [
      ["shop", "stale-shop"],
      ["stale", "all"],
    ];
    expect(url(unticked, { freshByDefaultWithShop: false })).toBe("shop=stale-shop");
    const ticked: [string, string][] = [
      ["shop", "stale-shop"],
      ["stale", "hide"],
      ["stale", "all"],
    ];
    expect(url(ticked, { freshByDefaultWithShop: false })).toBe("shop=stale-shop&stale=hide");
    // The shop unticked: the search lands where recently checked is the default.
    expect(
      url(
        [
          ["q", "x"],
          ["stale", "all"],
        ],
        { freshByDefaultWithShop: false },
      ),
    ).toBe("q=x&stale=all");
  });

  it("lists everything for Show results with nothing to search, not the landing page", () => {
    expect(url([["min_suppliers", "2"]], { listAll: true })).toBe("min_suppliers=2&all=1");
    expect(
      url(
        [
          ["q", "relay"],
          ["all", "1"],
        ],
        { listAll: true },
      ),
    ).toBe("q=relay");
    expect(url([], {})).toBe("");
  });
});

describe("the filters panel", () => {
  const panel = (raw: Record<string, string> = {}, options = {}) => {
    const query = { ...parseResultsQuery(raw, options) };
    return render(
      <FiltersPanel
        query={query}
        levels={scopeLevels(query, { shopName: "Shop A", categoryLevel: false })}
        categories={{
          groups: [{ domain: "electronics", categories: [{ ref: "electronics:ics", count: 4 }] }],
          picked: query.category,
          anyCount: 9,
          names: new Map([["electronics:ics", "Integrated Circuits"]]),
        }}
      />,
    );
  };

  it("is a popover dialog whose every control belongs to the header's form", () => {
    const { container } = panel({ q: "relay", shop: "shop-a" });
    const root = container.querySelector("[data-filters-panel]")!;
    expect(root).toHaveAttribute("popover", "auto");
    expect(root).toHaveAttribute("id", "filters");
    expect(root).toHaveAttribute("role", "dialog");
    expect(document.getElementById(root.getAttribute("aria-labelledby")!)).toHaveTextContent(
      "Filters",
    );
    for (const control of root.querySelectorAll("input, button[type=submit]")) {
      expect(control).toHaveAttribute("form", SEARCH_FORM_ID);
    }
    expect(
      within(root as HTMLElement).getByText("Show results", { selector: "button" }),
    ).toHaveAttribute("type", "submit");
  });

  it("round-trips the defaults: untouched, it submits what the page shows", () => {
    const raw = { q: "relay", shop: "shop-a", category: "electronics:ics", sort: "price:asc" };
    const { container } = panel(raw);
    const back = parseResultsQuery({ q: "relay", ...asRaw(submitted(container)) });
    expect(back).toMatchObject({
      shop: "shop-a",
      category: "electronics:ics",
      inStockOnly: true,
      freshOnly: true,
      minSuppliers: undefined,
      sort: "price:asc",
    });
  });

  it("round-trips the defaults turned off, and the rest", () => {
    const raw = { q: "relay", in_stock: "all", stale: "all", min_suppliers: "2", min_price: "5" };
    const { container } = panel(raw);
    const back = parseResultsQuery({ q: "relay", ...asRaw(submitted(container)) });
    expect(back).toMatchObject({
      inStockOnly: false,
      freshOnly: false,
      minSuppliers: 2,
      minPrice: 5,
    });
  });

  it("unticked, In stock and Checked recently still say everything without JavaScript", () => {
    const { container } = panel({ q: "relay" });
    for (const name of ["in_stock", "stale"]) {
      const box = container.querySelector<HTMLInputElement>(`input[type=checkbox][name=${name}]`)!;
      expect(box.checked).toBe(true);
      box.checked = false;
    }
    const back = parseResultsQuery(asRaw(submitted(container)));
    expect(back).toMatchObject({ inStockOnly: false, freshOnly: false });
  });

  it("on a stale shop's page, Checked recently starts unticked and means it", () => {
    const { container } = panel({ shop: "stale-shop" }, { freshByDefault: false });
    const box = container.querySelector<HTMLInputElement>("input[type=checkbox][name=stale]")!;
    expect(box.checked).toBe(false);
    const sent = asRaw(submitted(container));
    expect(parseResultsQuery(sent, { freshByDefault: false }).freshOnly).toBe(false);
    // And to a search that is not the stale shop's any more, it still says "show them".
    expect(parseResultsQuery(sent).freshOnly).toBe(false);
  });

  it("offers the categories with their counts, the pick checked", () => {
    const { container } = panel({ q: "relay", category: "electronics:ics" });
    const picked = container.querySelector<HTMLInputElement>("input[name=category]:checked")!;
    expect(picked.value).toBe("electronics:ics");
    expect(container.querySelector("[data-filter-category='']")).toHaveTextContent("Any category9");
  });
});
