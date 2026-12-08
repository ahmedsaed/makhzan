/**
 * The category tree's counts (lib/place-tree.ts): one source for the filters
 * panel, the department pages' sidebar and their heading.
 */
import { describe, expect, it } from "vitest";

import type { Category } from "@/lib/api";
import { facetCounter, placeTree } from "@/lib/place-tree";

const cat = (domain: string, slug: string, parent: string | null, count: number): Category => ({
  ref: `${domain}:${slug}`,
  domain,
  slug,
  name_en: slug,
  name_ar: null,
  parent: parent ? `${domain}:${parent}` : null,
  count,
});

const TAXONOMY = [
  cat("electronics", "components", null, 0),
  cat("electronics", "ics", "components", 120),
  cat("electronics", "resistors", "components", 80),
  cat("electronics", "power", null, 0),
  cat("electronics", "batteries", "power", 5),
  cat("tools", "measurement", null, 30),
];

describe("facetCounter", () => {
  it("reads a group from category_refs, the engine's own count", () => {
    const count = facetCounter(
      { domain: { electronics: 5 }, category_refs: { "electronics:components": 5 } },
      TAXONOMY,
    );
    expect(count.ref("electronics:components")).toBe(5);
    expect(count.ref("electronics:power")).toBe(0);
    expect(count.department("electronics")).toBe(5);
    expect(count.department("tools")).toBe(0);
  });

  it("sums a group's children from an API without category_refs", () => {
    const count = facetCounter(
      { category_ref: { "electronics:ics": 3, "electronics:resistors": 2 } },
      TAXONOMY,
    );
    expect(count.ref("electronics:components")).toBe(5);
    expect(count.ref("electronics:ics")).toBe(3);
  });

  it("has no counts without facets", () => {
    expect(facetCounter(null, TAXONOMY).ref("electronics:ics")).toBeNull();
  });
});

describe("placeTree", () => {
  const facets = {
    domain: { electronics: 5 },
    category_refs: { "electronics:components": 5, "electronics:ics": 5 },
  };

  it("is departments, groups and categories, largest first, empty ones left out", () => {
    const tree = placeTree(TAXONOMY, facets, "");
    expect(tree.map((n) => [n.value, n.count])).toEqual([["electronics", 5]]);
    expect(tree[0].children.map((n) => n.value)).toEqual(["electronics:components"]);
    expect(tree[0].children[0].children.map((n) => [n.value, n.kind])).toEqual([
      ["electronics:ics", "category"],
    ]);
    expect(tree.every((n) => !n.open)).toBe(true);
  });

  it("keeps the place picked, and what holds it, at zero, open", () => {
    const tree = placeTree(TAXONOMY, facets, "electronics:batteries");
    const electronics = tree.find((n) => n.value === "electronics")!;
    const power = electronics.children.find((n) => n.value === "electronics:power")!;
    expect(electronics.open && power.open).toBe(true);
    expect(power.children.map((n) => [n.value, n.count])).toEqual([["electronics:batteries", 0]]);
    expect(placeTree(TAXONOMY, facets, "tools").map((n) => n.value)).toContain("tools");
  });

  it("without counts, is the taxonomy's tree of what has products", () => {
    const tree = placeTree(TAXONOMY, null, "");
    expect(tree.map((n) => [n.value, n.count])).toEqual([
      ["electronics", null],
      ["tools", null],
    ]);
  });
});
