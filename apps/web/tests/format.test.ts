import { describe, expect, it } from "vitest";

import { formatPrice, formatPriceRange, plural } from "@/lib/format";
import { shopUrl } from "@/lib/shop-url";

describe("prices", () => {
  it("puts the currency first", () => {
    expect(formatPrice(850)).toBe("EGP 850");
  });

  it("keeps a fractional price exact — a resistor is 3.50, not 4", () => {
    expect(formatPrice(3.5)).toBe("EGP 3.50");
  });

  it("does not invent decimals on a whole price", () => {
    expect(formatPrice(350)).toBe("EGP 350");
  });

  it("groups thousands", () => {
    expect(formatPrice(39000)).toBe("EGP 39,000");
  });

  it("uses whatever currency the supplier published", () => {
    // Supplier data is not guaranteed to be a valid ISO code.
    expect(formatPrice(10, "ZZZ")).toBe("ZZZ 10");
  });
});

describe("price ranges (rule C3)", () => {
  it("reads 'EGP 260 – 400', the currency once", () => {
    expect(formatPriceRange(260, 400)).toBe("EGP 260 – 400");
    expect(formatPriceRange(850, 1450)).toBe("EGP 850 – 1,450");
  });

  it("collapses to one price when the ends agree", () => {
    expect(formatPriceRange(850, 850)).toBe("EGP 850");
  });

  it("shows the one price it has when an end is missing", () => {
    expect(formatPriceRange(850, null)).toBe("EGP 850");
    expect(formatPriceRange(null, 400)).toBe("EGP 400");
    expect(formatPriceRange(850)).toBe("EGP 850");
  });

  it("says 'Price on request' with no price, never zero", () => {
    expect(formatPriceRange(null, null)).toBe("Price on request");
    expect(formatPriceRange(undefined, undefined)).toBe("Price on request");
  });

  it("does not mistake a free item for a missing price", () => {
    expect(formatPriceRange(0, 0)).toBe("EGP 0");
  });
});

describe("counts", () => {
  it("pluralises", () => {
    expect(plural(1, "shop")).toBe("1 shop");
    expect(plural(3, "shop")).toBe("3 shops");
    expect(plural(1200, "product")).toBe("1,200 products");
  });
});

describe("links to shops carry our tags (rule P4)", () => {
  const TAGS =
    "ref=makhzan.merope.dev&utm_source=makhzan.merope.dev&utm_medium=referral&utm_campaign=makhzan";

  it("adds ref and the UTM source, medium and campaign", () => {
    expect(shopUrl("https://shop-a.test/p/esp32")).toBe(`https://shop-a.test/p/esp32?${TAGS}`);
  });

  it("keeps the shop's own parameters", () => {
    expect(shopUrl("https://shop-a.test/p?id=12&variant=3")).toBe(
      `https://shop-a.test/p?id=12&variant=3&${TAGS}`,
    );
  });

  it("keeps the fragment after the query", () => {
    expect(shopUrl("https://shop-a.test/p?id=1#specs")).toBe(
      `https://shop-a.test/p?id=1&${TAGS}#specs`,
    );
  });

  it("does not add a tag twice", () => {
    expect(shopUrl(`https://shop-a.test/p?${TAGS}`)).toBe(`https://shop-a.test/p?${TAGS}`);
  });

  it("replaces a campaign the crawled URL carried: the visit is ours", () => {
    expect(shopUrl("https://shop-a.test/p?utm_source=facebook&utm_medium=social")).toBe(
      `https://shop-a.test/p?utm_source=makhzan.merope.dev&utm_medium=referral&ref=makhzan.merope.dev&utm_campaign=makhzan`,
    );
  });

  it("leaves a URL it cannot parse as it was", () => {
    expect(shopUrl("not a url")).toBe("not a url");
  });
});
