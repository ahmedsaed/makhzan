import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type {
  Category,
  HomeChangeKind,
  HomeChanges,
  HomeShelves,
  SearchHit,
  SearchResponse,
  ShopSummary,
  Stats,
} from "@/lib/api";
import { EXAMPLE_SEARCHES, exampleHref, departmentCards, pageRows } from "@/lib/home";

const cat = (
  domain: string,
  slug: string,
  name_en: string,
  parent: string | null,
  count: number,
): Category => ({
  ref: `${domain}:${slug}`,
  domain,
  slug,
  name_en,
  name_ar: null,
  parent: parent ? `${domain}:${parent}` : null,
  count,
});

const CATEGORIES = [
  cat("seals-bearings", "seals", "Seals & Gaskets", null, 0),
  cat("seals-bearings", "o-rings", "O-Rings", "seals", 400),
  cat("seals-bearings", "oil-seals", "Oil Seals", "seals", 250),
  cat("seals-bearings", "seals-other", "Other Seals", "seals", 500),
  cat("seals-bearings", "bearings", "Bearings", null, 300),
  cat("seals-bearings", "empty", "Empty", null, 0),
  cat("tools", "calipers", "Calipers", null, 30),
  cat("garden", "nothing", "Nothing Yet", null, 0),
];

describe("departmentCards", () => {
  it("lists departments largest first with their biggest leaf categories as links", () => {
    const cards = departmentCards(CATEGORIES);
    expect(cards.map((card) => card.domain)).toEqual(["seals-bearings", "tools"]);
    // Leaves only, biggest first; "Other" and empty categories are left out.
    expect(cards[0].categories.map((c) => c.ref)).toEqual([
      "seals-bearings:o-rings",
      "seals-bearings:bearings",
      "seals-bearings:oil-seals",
    ]);
    expect(cards[0]).toMatchObject({ label: "Seals & Bearings", count: 1450 });
  });

  it("caps the categories per department", () => {
    expect(departmentCards(CATEGORIES, 1)[0].categories).toHaveLength(1);
  });
});

describe("example searches", () => {
  it("link to the same URL the search field submits", () => {
    expect(exampleHref("relay module")).toBe("/search?q=relay+module");
    expect(new Set(EXAMPLE_SEARCHES).size).toBe(EXAMPLE_SEARCHES.length);
  });
});

// --------------------------------------------------------------------------- //
// The page fails soft, one section at a time
// --------------------------------------------------------------------------- //

const api = vi.hoisted(() => ({
  fetchCategories: vi.fn<() => Promise<Category[]>>(),
  fetchStats: vi.fn<() => Promise<Stats>>(),
  fetchSuppliers: vi.fn<() => Promise<ShopSummary[]>>(),
  searchProducts: vi.fn<() => Promise<SearchResponse>>(),
  fetchHomeChanges: vi.fn<(kind: HomeChangeKind) => Promise<HomeChanges>>(),
  fetchHomeShelves: vi.fn<() => Promise<HomeShelves>>(),
}));

vi.mock("@/lib/api", async (original) => ({
  ...(await original<typeof import("@/lib/api")>()),
  ...api,
}));

const SHOP: ShopSummary = {
  slug: "shop-a",
  name: "Shop A",
  name_ar: null,
  website_url: null,
  listing_count: 120,
  in_stock_count: 80,
  last_verified_at: new Date().toISOString(),
  domains: [{ domain: "tools", count: 120 }],
};

const SEVERAL: SearchResponse = {
  query: "",
  identifier_query: false,
  total: 42,
  limit: 6,
  offset: 0,
  hits: [
    {
      id: "p1",
      domain: "tools",
      part_number: null,
      title_en: "Digital Caliper 150 mm",
      title_ar: null,
      brand: null,
      category_slug: "calipers",
      category_ref: "tools:calipers",
      category_name: "Calipers",
      supplier_name: null,
      supplier_count: 3,
      offer_count: 3,
      min_price: 260,
      max_price: 400,
      currency: "EGP",
      in_stock: true,
      image: null,
      last_verified_at: Math.floor(Date.now() / 1000),
    },
  ],
};

async function renderHome() {
  const { default: HomePage } = await import("@/app/page");
  render(await HomePage());
}

const hit = (id: string, extra: Partial<SearchHit> = {}): SearchHit => ({
  ...SEVERAL.hits[0],
  id,
  title_en: `Product ${id}`,
  supplier_count: 1,
  supplier_name: "Shop A",
  min_price: 50,
  max_price: 50,
  ...extra,
});

const hits = (prefix: string, n: number) =>
  Array.from({ length: n }, (_, i) => hit(`${prefix}${i + 1}`));

const changes = (kind: HomeChangeKind, found: SearchHit[]): HomeChanges => ({
  kind,
  since: "2026-12-01T00:00:00Z",
  until: "2026-12-08T00:00:00Z",
  hits: found,
});

describe("pageRows", () => {
  const ids = (rows: SearchHit[][]) => rows.map((row) => row.map((h) => h.id));

  it("shows no product twice, takes six a row, and leaves out a row under four", () => {
    const rows = pageRows([
      { hits: hits("a", 8) },
      { hits: [...hits("a", 3), ...hits("b", 3)] }, // three left once a1-a3 are gone
      { hits: [hit("a1"), hit("p1")], always: true },
      { hits: [...hits("b", 2), ...hits("c", 4)] },
    ]);
    expect(ids(rows)).toEqual([
      ["a1", "a2", "a3", "a4", "a5", "a6"],
      [],
      ["p1"],
      // The row left out claimed nothing, so b1 and b2 are still free here.
      ["b1", "b2", "c1", "c2", "c3", "c4"],
    ]);
  });
});

const section = (name: string) => document.querySelector(`[data-home-section="${name}"]`);

describe("home page", () => {
  beforeEach(() => {
    api.fetchCategories.mockResolvedValue(CATEGORIES);
    api.fetchStats.mockResolvedValue({ products: 1450, suppliers: 1, categories: 8 });
    api.fetchSuppliers.mockResolvedValue([SHOP, { ...SHOP, slug: "empty", listing_count: 0 }]);
    api.searchProducts.mockResolvedValue(SEVERAL);
    // No rows unless a test asks for them: the sections above stand alone.
    api.fetchHomeChanges.mockImplementation(async (kind) => changes(kind, []));
    api.fetchHomeShelves.mockResolvedValue({ week: "2026-W50", shelves: [] });
  });

  it("asks the API only for products sold by two or more shops, in stock", async () => {
    await renderHome();
    expect(api.searchProducts).toHaveBeenCalledWith(
      expect.objectContaining({ minSuppliers: 2, inStock: true }),
    );
    expect(section("several-shops")).toHaveTextContent("42 products in stock");
    expect(section("several-shops")).toHaveTextContent("EGP 260 – 400");
    // A shop with nothing listed sends a visitor nowhere.
    expect(document.querySelectorAll("[data-home-shop]")).toHaveLength(1);
  });

  it("links a department's categories through the department", async () => {
    await renderHome();
    const link = screen.getAllByRole("link", { name: /^O-Rings/ })[0];
    expect(link).toHaveAttribute("href", "/departments/seals-bearings/o-rings");
  });

  it("leaves out each section whose fetch failed and keeps the search", async () => {
    api.fetchCategories.mockRejectedValue(new Error("down"));
    api.fetchStats.mockRejectedValue(new Error("down"));
    api.fetchSuppliers.mockRejectedValue(new Error("down"));
    api.searchProducts.mockRejectedValue(new Error("down"));
    api.fetchHomeChanges.mockRejectedValue(new Error("down"));
    api.fetchHomeShelves.mockRejectedValue(new Error("down"));
    await renderHome();
    expect(section("departments")).toBeNull();
    expect(section("several-shops")).toBeNull();
    expect(section("shops")).toBeNull();
    expect(screen.getByRole("searchbox")).toBeInTheDocument();
    // Neither of these needs the API.
    expect(section("how")).not.toBeNull();
    expect(section("for-suppliers")).not.toBeNull();
  });

  it("drops the strip when no product has several shops", async () => {
    api.searchProducts.mockResolvedValue({ ...SEVERAL, total: 0, hits: [] });
    await renderHome();
    expect(section("several-shops")).toBeNull();
    expect(section("departments")).not.toBeNull();
  });

  it("shows the change rows after the departments with no See all, then the shelves", async () => {
    api.fetchHomeChanges.mockImplementation(async (kind) =>
      changes(
        kind,
        {
          price_drop: hits("d", 7),
          back_in_stock: [...hits("d", 2), ...hits("s", 4)],
          new: hits("n", 3),
        }[kind],
      ),
    );
    api.fetchHomeShelves.mockResolvedValue({
      week: "2026-W50",
      shelves: [{ ref: "tools:calipers", name: "Calipers", domain: "tools", hits: hits("c", 6) }],
    });
    await renderHome();

    const lower = section("lower-prices")!;
    expect(lower).toHaveTextContent("Lower prices this week");
    expect(lower.querySelectorAll("li")).toHaveLength(6);
    // The ordinary card, and a heading with nothing beside it.
    expect(lower).toHaveTextContent("EGP 50");
    expect(lower).not.toHaveTextContent(/was|See all|products/i);
    // d1 and d2 are above already; the row still has four of its own.
    const back = section("back-in-stock")!;
    expect(back.querySelectorAll("li")).toHaveLength(4);
    expect(back).not.toHaveTextContent("Product d1");
    // Three cards are not a row.
    expect(section("newly-listed")).toBeNull();

    const shelf = section("shelf-tools-calipers")!;
    expect(shelf).toHaveTextContent("Calipers");
    expect(screen.getByRole("link", { name: "See all" })).toHaveAttribute(
      "href",
      "/departments/tools/calipers",
    );

    // Page order: departments, the change rows, several shops, the shelves, the shops.
    const order = [...document.querySelectorAll("[data-home-section]")].map((el) =>
      el.getAttribute("data-home-section"),
    );
    expect(order.indexOf("departments")).toBeLessThan(order.indexOf("lower-prices"));
    expect(order.indexOf("back-in-stock")).toBeLessThan(order.indexOf("several-shops"));
    expect(order.indexOf("several-shops")).toBeLessThan(order.indexOf("shelf-tools-calipers"));
    expect(order.indexOf("shelf-tools-calipers")).toBeLessThan(order.indexOf("shops"));
  });

  it("keeps a product sold by several shops out of the strip when a row above shows it", async () => {
    api.fetchHomeChanges.mockImplementation(async (kind) =>
      changes(kind, kind === "price_drop" ? [hit("p1"), ...hits("d", 5)] : []),
    );
    await renderHome();
    expect(section("lower-prices")).toHaveTextContent("Product p1");
    expect(section("several-shops")).toBeNull();
  });
});
