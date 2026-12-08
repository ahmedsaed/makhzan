import { describe, expect, it } from "vitest";

import { searchScope } from "@/lib/search-scope";

describe("searchScope", () => {
  it("names a category, and sends its department with it", () => {
    expect(searchScope({ category: "electronics:resistors", categoryName: "Resistors" })).toEqual({
      params: { domain: "electronics", category: "electronics:resistors" },
      label: "Resistors",
    });
  });

  it("names a department", () => {
    expect(searchScope({ domain: "seals-bearings" })).toEqual({
      params: { domain: "seals-bearings" },
      label: "Seals & Bearings",
    });
  });

  it("names a shop, and a category at a shop", () => {
    expect(searchScope({ shop: "shop-a", shopName: "Shop A" })).toEqual({
      params: { shop: "shop-a" },
      label: "Shop A",
    });
    expect(
      searchScope({
        shop: "shop-a",
        shopName: "Shop A",
        category: "electronics:ics",
        categoryName: "Integrated Circuits",
      }),
    ).toEqual({
      params: { shop: "shop-a", domain: "electronics", category: "electronics:ics" },
      label: "Integrated Circuits at Shop A",
    });
  });

  it("falls back to the slug or ref when a name could not be fetched", () => {
    expect(searchScope({ shop: "shop-a" })?.label).toBe("shop-a");
    expect(searchScope({ category: "electronics:ics" })?.label).toBe("ics");
  });

  it("is null for a page narrowed to nothing", () => {
    expect(searchScope({})).toBeNull();
  });
});
