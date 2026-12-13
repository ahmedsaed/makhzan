/**
 * The filters panel (components/filters-panel.tsx, lib/filters.ts): every
 * control belongs to the header's form, the default-on toggles round-trip in a
 * plain GET, and the header writes the shortest URL that means the same.
 */
import { render, within } from "@testing-library/react";
import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { FiltersPanel } from "@/components/filters-panel";
import type { Category, SearchResponse } from "@/lib/api";
import {
  SEARCH_FORM_ID,
  filtersInForce,
  normalizeSearch,
  searchTarget,
  tidySearchAddress,
} from "@/lib/filters";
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

describe("filtersInForce", () => {
  it("is zero on a plain search", () => {
    expect(filtersInForce(parseResultsQuery({ q: "relay" }))).toBe(0);
  });

  it("counts a place once, 2+ shops, a price range once, and defaults turned off", () => {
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
    ).toBe(5);
  });

  it("never counts what the page itself is, on every page type", () => {
    const relays = parseResultsQuery({ category: "electronics:relays" });
    // The same results: /search?category=… is filtered, the category's page is not.
    expect(filtersInForce(relays)).toBe(1);
    expect(filtersInForce(relays, { place: "electronics:relays" })).toBe(0);
    // A department page narrowed further by the query counts the narrowing.
    expect(filtersInForce(relays, { place: "electronics" })).toBe(1);
    const shop = { ...parseResultsQuery({}), shop: "shop-a" };
    expect(filtersInForce(shop)).toBe(1);
    expect(filtersInForce(shop, { shop: "shop-a" })).toBe(0);
    expect(filtersInForce({ ...shop, category: "electronics:ics" }, { shop: "shop-a" })).toBe(1);
  });

  it("counts Checked recently against the page's own default", () => {
    const shown = { freshByDefault: false };
    expect(filtersInForce({ ...parseResultsQuery({}, shown), shop: "stale-shop" })).toBe(1);
    expect(filtersInForce({ ...parseResultsQuery({ stale: "hide" }, shown), shop: "s" })).toBe(2);
    expect(
      filtersInForce({ ...parseResultsQuery({ stale: "hide" }, shown), shop: "s" }, { shop: "s" }),
    ).toBe(1);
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

  it("turns the category picker's place into a department or a category", () => {
    expect(url([["place", "electronics"]])).toBe("domain=electronics");
    expect(url([["place", "electronics:components"]])).toBe("category=electronics%3Acomponents");
    // The picker's choice replaces whatever the form also carried.
    expect(
      url([
        ["q", "relay"],
        ["domain", "tools"],
        ["place", "electronics:ics"],
      ]),
    ).toBe("q=relay&category=electronics%3Aics");
    // Every department: no place at all.
    expect(
      url([
        ["q", "relay"],
        ["domain", "tools"],
        ["place", ""],
      ]),
    ).toBe("q=relay");
    expect(url([["place", ""]], { listAll: true })).toBe("all=1");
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

describe("searchTarget: a search stays on the page that can show it", () => {
  const to = (query: string, pathname: string) =>
    searchTarget(new URLSearchParams(query), pathname);

  it("on a department page, a place inside a department goes to its page", () => {
    expect(to("domain=electronics", "/departments/electronics")).toBe("/departments/electronics");
    expect(to("category=electronics:ics&min_price=10", "/departments/electronics")).toBe(
      "/departments/electronics/ics?min_price=10",
    );
    expect(to("q=relay&category=electronics:components", "/departments/electronics/ics")).toBe(
      "/departments/electronics/components?q=relay",
    );
    // Another department's page is a page of the same kind.
    expect(to("domain=tools&in_stock=all", "/departments/electronics")).toBe(
      "/departments/tools?in_stock=all",
    );
  });

  it("goes to /search for what no department page shows", () => {
    expect(to("q=relay", "/departments/electronics")).toBe("/search?q=relay");
    expect(to("all=1&min_suppliers=2", "/departments/electronics")).toBe(
      "/search?all=1&min_suppliers=2",
    );
    expect(to("shop=shop-a&domain=electronics", "/departments/electronics")).toBe(
      "/search?shop=shop-a&domain=electronics",
    );
    // A bare slug from an old link names no department.
    expect(to("category=resistors", "/departments/electronics")).toBe("/search?category=resistors");
  });

  it("on a shop's page, stays while the shop is ticked", () => {
    expect(to("shop=shop-a&category=electronics:ics&q=relay", "/shops/shop-a")).toBe(
      "/shops/shop-a?category=electronics%3Aics&q=relay",
    );
    expect(to("shop=shop-a", "/shops/shop-a")).toBe("/shops/shop-a");
    expect(to("q=relay", "/shops/shop-a")).toBe("/search?q=relay");
  });

  it("from /search, stays on /search", () => {
    expect(to("domain=electronics", "/search")).toBe("/search?domain=electronics");
    expect(to("shop=shop-a", "/search")).toBe("/search?shop=shop-a");
    expect(to("", "/search")).toBe("/search");
  });
});

const cat = (domain: string, slug: string, name_en: string, parent: string | null, count: number) =>
  ({
    ref: `${domain}:${slug}`,
    domain,
    slug,
    name_en,
    name_ar: null,
    parent: parent ? `${domain}:${parent}` : null,
    count,
  }) satisfies Category;

const TAXONOMY: Category[] = [
  cat("electronics", "components", "Components", null, 0),
  cat("electronics", "ics", "Integrated Circuits", "components", 120),
  cat("electronics", "resistors", "Resistors", "components", 80),
  cat("tools", "measurement", "Measuring Tools", null, 30),
];

const WIDE = {
  query: "relay",
  identifier_query: false,
  total: 9,
  limit: 1,
  offset: 0,
  hits: [],
  facets: {
    domain: { electronics: 7, tools: 2 },
    category_ref: { "electronics:ics": 4, "electronics:resistors": 3, "tools:measurement": 2 },
    category_refs: {
      "electronics:components": 7,
      "electronics:ics": 4,
      "electronics:resistors": 3,
      "tools:measurement": 2,
    },
    in_stock: { true: 9 },
  },
} satisfies SearchResponse;

describe("the filters panel", () => {
  const panel = (
    raw: Record<string, string> = {},
    options = {},
    own = {},
    taxonomy: Category[] | null = TAXONOMY,
  ) => {
    const query = { ...parseResultsQuery(raw, options) };
    return render(
      <FiltersPanel
        query={query}
        context={{ taxonomy, own, shopName: "Shop A", pill: "Relays" }}
        wide={WIDE}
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
      domain: undefined,
      inStockOnly: true,
      freshOnly: true,
      minSuppliers: undefined,
      sort: "price:asc",
    });
  });

  it("round-trips a department, and every department", () => {
    let back = parseResultsQuery(asRaw(submitted(panel({ domain: "electronics" }).container)));
    expect(back).toMatchObject({ domain: "electronics", category: undefined });
    document.body.innerHTML = "";
    back = parseResultsQuery({
      // A domain the URL had, which the picker's "All departments" overrides.
      ...asRaw(submitted(panel({ q: "relay" }).container)),
      domain: "tools",
    });
    expect(back).toMatchObject({ domain: undefined, category: undefined });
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

  it("only the shop is a level of Searching in; the place is the tree's", () => {
    const { container } = panel({ shop: "shop-a", category: "electronics:ics" });
    const levels = container.querySelectorAll("[data-scope-level]");
    expect([...levels].map((l) => l.getAttribute("data-scope-level"))).toEqual(["shop"]);
    document.body.innerHTML = "";
    expect(
      panel({ category: "electronics:ics" }).container.querySelector("[data-scope-level]"),
    ).toBeNull();
  });

  it("is one radio group of departments, groups and categories, with facet counts", () => {
    const { container } = panel({ q: "relay", category: "electronics:ics" });
    const group = container.querySelector("[role=radiogroup]")!;
    expect(document.getElementById(group.getAttribute("aria-labelledby")!)).toHaveTextContent(
      "Category",
    );
    const radios = [...group.querySelectorAll<HTMLInputElement>("input[type=radio]")];
    expect(new Set(radios.map((r) => r.name))).toEqual(new Set(["place"]));
    expect(radios.filter((r) => r.checked).map((r) => r.value)).toEqual(["electronics:ics"]);
    const count = (value: string) =>
      container.querySelector(`[data-place='${value}']`)?.textContent;
    expect(count("")).toBe("All departments9");
    expect(count("electronics")).toBe("Electronics7");
    // The group's count is the engine's (category_refs), not a sum in the page.
    expect(count("electronics:components")).toBe("Components7");
    expect(count("electronics:ics")).toBe("Integrated Circuits4");
    expect(count("tools")).toBe("Tools2");
    // Largest first.
    expect(radios.map((r) => r.value).slice(0, 3)).toEqual([
      "",
      "electronics",
      "electronics:components",
    ]);
  });

  it("leaves out what the results do not have, but never the place picked", () => {
    const wide = { ...WIDE, facets: { ...WIDE.facets, domain: { electronics: 7 } } };
    const { container } = render(
      <FiltersPanel
        query={parseResultsQuery({ domain: "tools" })}
        context={{ taxonomy: TAXONOMY, pill: "Tools" }}
        wide={{
          ...wide,
          facets: {
            ...wide.facets,
            category_refs: { "electronics:components": 7, "electronics:ics": 7 },
          },
        }}
      />,
    );
    expect(container.querySelector("[data-place='electronics:resistors']")).toBeNull();
    expect(container.querySelector("[data-place='tools']")).toHaveTextContent("Tools0");
    expect(container.querySelector<HTMLInputElement>("[data-place='tools'] input")!.checked).toBe(
      true,
    );
  });

  it("without JavaScript every branch is open, so every row can be picked", () => {
    // The server's HTML, which is all a browser without JavaScript gets.
    const html = renderToString(
      <FiltersPanel
        query={parseResultsQuery({ q: "relay" })}
        context={{ taxonomy: TAXONOMY, pill: "Relays" }}
        wide={WIDE}
      />,
    );
    const server = document.createElement("div");
    server.innerHTML = html;
    expect(server.querySelectorAll("[data-fold]").length).toBeGreaterThan(0);
    for (const fold of server.querySelectorAll("[data-fold]")) {
      expect(fold.firstElementChild).not.toHaveAttribute("inert");
    }
    // Once hydrated, only the picked place's branch stays open.
    const { container } = panel({ q: "relay" });
    for (const fold of container.querySelectorAll("[data-fold]")) {
      expect(fold.firstElementChild).toHaveAttribute("inert");
    }
  });

  it("without a taxonomy, keeps the place in force as it is", () => {
    const { container } = panel({ category: "electronics:ics" }, {}, {}, null);
    expect(container.querySelector("[role=radiogroup]")).toBeNull();
    expect(container.querySelector("input[type=hidden][name=place]")).toHaveAttribute(
      "value",
      "electronics:ics",
    );
  });

  it("gives the phone a pill naming the place, with the badge's count", () => {
    const { container } = panel(
      { category: "electronics:ics", min_suppliers: "2" },
      {},
      { place: "electronics:ics" },
    );
    const pill = container.querySelector("[data-filters-pill]")!;
    expect(pill).toHaveAttribute("popovertarget", "filters");
    expect(pill).toHaveTextContent("Relays· Filters1");
    expect(pill).toHaveAccessibleName("Relays: filters, 1 in use");
  });
});

describe("tidySearchAddress", () => {
  it("tidies what the panel sends without JavaScript", () => {
    expect(
      tidySearchAddress({
        q: "relay",
        in_stock: ["true", "all"],
        stale: ["hide", "all"],
        min_price: "",
        max_price: "",
        sort: "price:asc",
      }),
    ).toBe("/search?q=relay&sort=price%3Aasc");
  });

  it("keeps a toggle the visitor turned off, once", () => {
    expect(tidySearchAddress({ q: "relay", in_stock: "all", min_price: "" })).toBe(
      "/search?q=relay&in_stock=all",
    );
  });

  it("turns the picker's place into the contract's, listing everything when nothing narrows", () => {
    expect(tidySearchAddress({ place: "electronics:resistors", category: "x" })).toBe(
      "/search?category=electronics%3Aresistors",
    );
    expect(tidySearchAddress({ place: "" })).toBe("/search?all=1");
  });

  it("sends a retired category to the one that holds it now", () => {
    expect(tidySearchAddress({ q: "padlock", category: "security:locks" })).toBe(
      "/search?q=padlock&category=security%3Adoor-access",
    );
    expect(tidySearchAddress({ place: "garden:irrigation" })).toBe(
      "/search?category=garden%3Asprinklers",
    );
    expect(tidySearchAddress({ category: "security:door-access" })).toBeNull();
  });

  it("leaves a tidy address alone, whatever the order of its parameters", () => {
    expect(tidySearchAddress({ q: "relay", in_stock: "all", min_suppliers: "2" })).toBeNull();
    expect(tidySearchAddress({ min_suppliers: "2", in_stock: "all", q: "relay" })).toBeNull();
    expect(tidySearchAddress({ all: "1" })).toBeNull();
    expect(tidySearchAddress({})).toBeNull();
  });

  it("reads Checked recently against a stale shop's own default", () => {
    // A stale shop shows its out-of-date products by default, so "all" is
    // the default there and goes; "hide" is the choice and stays.
    expect(
      tidySearchAddress({ shop: "s", stale: ["all"] }, { freshByDefaultWithShop: false }),
    ).toBe("/search?shop=s");
    expect(
      tidySearchAddress({ shop: "s", stale: "hide" }, { freshByDefaultWithShop: false }),
    ).toBeNull();
    expect(tidySearchAddress({ shop: "s", stale: "all" })).toBeNull();
  });
});
