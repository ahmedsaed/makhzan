/**
 * Layout B's navigation (docs/DESIGN.md, "Department and category"): the
 * department's tree as the desktop sidebar, and the filters panel's category
 * tree, which draws the same rows (and on a phone the sheet's option A).
 */
import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { BrowseTree } from "@/components/browse-tree";
import { PlaceTree } from "@/components/place-tree";
import type { Category } from "@/lib/api";
import { placeTree } from "@/lib/place-tree";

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

const ELECTRONICS = [
  cat("electronics", "components", "Components", null, 0),
  cat("electronics", "resistors", "Resistors", "components", 2704),
  cat("electronics", "capacitors", "Capacitors", "components", 1351),
  cat("electronics", "empty", "Empty", "components", 0),
  cat("electronics", "power", "Power", null, 0),
  cat("electronics", "batteries", "Batteries & Chargers", "power", 1936),
  cat("electronics", "solar", "Solar", "power", 276),
  cat("electronics", "other", "Accessories & Other", null, 0),
  cat("electronics", "accessories", "Accessories", "other", 1202),
];

const UNDRAWN = [
  cat("undrawn-dept", "seals", "Seals & Gaskets", null, 0),
  cat("undrawn-dept", "o-rings", "O-Rings", "seals", 400),
  cat("undrawn-dept", "gaskets", "Gaskets", "seals", 90),
  cat("undrawn-dept", "transmission", "Bearings & Transmission", null, 0),
  cat("undrawn-dept", "bearings", "Bearings", "transmission", 300),
  cat("undrawn-dept", "couplings", "Couplings", "transmission", 40),
];

/** A group's categories: the region its control names. */
function regionOf(node: Element): HTMLElement {
  const control = node.querySelector("button[aria-controls]")!;
  return document.getElementById(control.getAttribute("aria-controls")!)!;
}

function tree(selected: string | null, categories = ELECTRONICS, department = "electronics") {
  return render(<BrowseTree department={department} categories={categories} selected={selected} />);
}

describe("the browse tree", () => {
  it("starts with the whole department, current on its own page", () => {
    tree(null);
    const all = screen.getByRole("link", { name: /^All of Electronics/ });
    expect(all).toHaveAttribute("href", "/departments/electronics");
    expect(all).toHaveAttribute("aria-current", "page");
    expect(all).toHaveTextContent("7,469");
  });

  it("lists groups by size with their counts, collapsed when none is current", () => {
    tree(null);
    const groups = document.querySelectorAll("[data-tree-group]");
    expect([...groups].map((g) => g.textContent)).toEqual([
      "Components4,055",
      "Power2,212",
      "Accessories & Other1,202",
    ]);
    const lists = document.querySelectorAll("[data-tree-node] > ul");
    expect(lists.length).toBeGreaterThan(0);
    for (const list of lists) expect(list).toHaveAttribute("hidden");
  });

  it("expands the current group and marks the current category, outlined and bold", () => {
    tree("electronics:resistors");
    const components = document.querySelector("[data-tree-node='electronics:components']")!;
    expect(components.querySelector("ul")).not.toHaveAttribute("hidden");
    const here = screen.getByRole("link", { name: /^Resistors/ });
    expect(here).toHaveAttribute("aria-current", "page");
    expect(here).toHaveAttribute("href", "/departments/electronics/resistors");
    expect(here.className).toMatch(/outline-chip-on/);
    expect(here.className).toMatch(/font-semibold/);
    // Never a fill.
    expect(here.className).not.toMatch(/\bbg-chip-on\b/);
    // Other groups stay collapsed; empty categories are left out.
    const power = document.querySelector("[data-tree-node='electronics:power']")!;
    expect(power.querySelector("ul")).toHaveAttribute("hidden");
    expect(screen.queryByRole("link", { name: /^Empty/ })).toBeNull();
  });

  it("marks a group as current on its own page", () => {
    tree("electronics:power");
    const power = document.querySelector("[data-tree-group='electronics:power']")!;
    expect(power).toHaveAttribute("aria-current", "page");
    expect(power).toHaveAttribute("href", "/departments/electronics/power");
  });

  it("expands another group in place", () => {
    tree("electronics:resistors");
    const toggle = screen.getByRole("button", { name: "Subcategories of Power" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(toggle).toHaveAccessibleName("Subcategories of Power");
    const list = document.getElementById(toggle.getAttribute("aria-controls")!)!;
    expect(list).not.toHaveAttribute("hidden");
    expect(within(list).getByRole("link", { name: /^Solar/ })).toHaveTextContent("276");
  });

  it("links a group of one category straight to that category", () => {
    tree(null);
    const other = document.querySelector("[data-tree-group='electronics:other']")!;
    expect(other).toHaveAttribute("href", "/departments/electronics/accessories");
    expect(
      screen.queryByRole("button", { name: /Subcategories of Accessories & Other/ }),
    ).toBeNull();
  });

  it("keeps a group of one category when the group holds products of its own", () => {
    tree(null, [
      ...ELECTRONICS.slice(0, 7),
      cat("electronics", "other", "Accessories & Other", null, 50),
      ELECTRONICS[8],
    ]);
    const other = document.querySelector("[data-tree-group='electronics:other']")!;
    expect(other).toHaveAttribute("href", "/departments/electronics/other");
  });

  it("draws Electronics' icons, keyed by ref", () => {
    tree("electronics:resistors");
    expect(document.querySelector("svg[data-icon='electronics:components']")).not.toBeNull();
    expect(document.querySelector("svg[data-icon='electronics:resistors']")).not.toBeNull();
  });

  it("leaves an undrawn department's categories plain, its groups with the department icon", () => {
    tree("undrawn-dept:o-rings", UNDRAWN, "undrawn-dept");
    expect(document.querySelectorAll("[data-tree-category] svg")).toHaveLength(0);
    const groups = document.querySelectorAll("[data-tree-group]");
    for (const group of groups) {
      const icon = group.querySelector("svg");
      expect(icon).not.toBeNull();
      expect(icon).not.toHaveAttribute("data-icon");
    }
  });

  it("counts what the filters in force leave, and keeps them on every link", () => {
    const facets = { domain: { electronics: 9 }, category_refs: { "electronics:components": 7 } };
    render(
      <BrowseTree
        department="electronics"
        categories={ELECTRONICS}
        selected="electronics:resistors"
        counts={{
          ref: (ref) => facets.category_refs[ref as "electronics:components"] ?? 0,
          department: () => facets.domain.electronics,
        }}
        keep={{ in_stock: "all", min_price: "10" }}
      />,
    );
    const all = screen.getByRole("link", { name: /^All of Electronics/ });
    expect(all).toHaveTextContent("All of Electronics9");
    expect(all).toHaveAttribute("href", "/departments/electronics?in_stock=all&min_price=10");
    // Not a page of its own to a search engine: its canonical is the bare path.
    expect(all).toHaveAttribute("rel", "nofollow");
    const components = document.querySelector("[data-tree-group='electronics:components']")!;
    expect(components).toHaveTextContent("Components7");
    // The structure is the taxonomy's: a branch the filters leave empty stays, at 0.
    const capacitors = document.querySelector("[data-tree-category='electronics:capacitors']")!;
    expect(capacitors).toHaveTextContent("Capacitors0");
    expect(capacitors).toHaveAttribute(
      "href",
      "/departments/electronics/capacitors?in_stock=all&min_price=10",
    );
  });

  it("links plainly, with nothing in force", () => {
    tree("electronics:resistors");
    for (const link of document.querySelectorAll("a")) {
      expect(link.getAttribute("href")).not.toContain("?");
      expect(link).not.toHaveAttribute("rel");
    }
  });

  it("leaves the desktop sidebar's look as it was", () => {
    tree("electronics:resistors");
    // The region the chevron names is the categories' own list, as before.
    for (const node of document.querySelectorAll("[data-tree-node]")) {
      const region = regionOf(node);
      expect(region.tagName).toBe("UL");
      expect(region).toHaveAttribute("role", "list");
      expect(region.parentElement).toBe(node);
    }
    expect(document.querySelector("button[data-fold-toggle]")).toBeNull();
    expect(document.querySelector(".bg-tint")).toBeNull();
  });
});

describe("the filters panel's category tree (the sheet's option A on a phone)", () => {
  const TAXONOMY = [...ELECTRONICS, ...UNDRAWN];
  function panelTree(picked: string) {
    return render(
      <PlaceTree nodes={placeTree(TAXONOMY, null, picked)} picked={picked} total={null} />,
    );
  }

  it("makes a group two separate buttons below md: its row and a chevron, 44px", () => {
    panelTree("electronics:resistors");
    const node = document.querySelector("[data-tree-node='electronics:power']")!;
    const row = node.querySelector("[data-place='electronics:power']")!;
    const toggle = node.querySelector("button[data-fold-toggle]")!;
    expect(row.tagName).toBe("LABEL");
    expect(row.contains(toggle) || toggle.contains(row)).toBe(false);
    expect(toggle.parentElement!.className).toMatch(/\bgap-1\.5\b/);
    for (const el of [row, toggle]) {
      expect(el.className).toMatch(/\bbg-tint\b/);
      expect(el.className).toMatch(/\brounded-md\b/);
    }
    expect(row.className).toMatch(/\bmin-h-11\b/);
    expect(row.className).toMatch(/\bmd:min-h-9\b/);
    expect(toggle.className).toMatch(/\bsize-11\b/);
    expect(toggle.querySelector("svg.lucide-chevron-down")).not.toBeNull();
    expect(toggle).toHaveAccessibleName("Subcategories of Power");
    expect(toggle).toHaveAttribute("aria-expanded", "false");
  });

  it("opens the picked place's branch, its chevron filled; a click opens another", () => {
    panelTree("electronics:resistors");
    const toggle = (ref: string) =>
      document.querySelector(`[data-tree-node='${ref}'] button[data-fold-toggle]`)!;
    for (const ref of ["electronics", "electronics:components"]) {
      expect(toggle(ref)).toHaveAttribute("aria-expanded", "true");
      expect(toggle(ref).className).toMatch(/\bbg-chip-on\b/);
    }
    expect(toggle("electronics:power")).toHaveAttribute("aria-expanded", "false");
    expect(toggle("undrawn-dept")).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(toggle("electronics:power"));
    expect(toggle("electronics:power")).toHaveAttribute("aria-expanded", "true");
  });

  it("keeps a folded branch's rows in the page, inert, folded by grid rows", () => {
    panelTree("electronics:resistors");
    const power = document.querySelector("[data-tree-node='electronics:power']")!;
    const fold = regionOf(power);
    expect(fold).toHaveAttribute("data-fold");
    expect(fold.className).toMatch(/grid-rows-\[0fr\]/);
    expect(fold.querySelector("input[value='electronics:solar']")).not.toBeNull();
    expect(fold.firstElementChild).toHaveAttribute("inert");
    fireEvent.click(power.querySelector("button[data-fold-toggle]")!);
    expect(fold.className).toMatch(/grid-rows-\[1fr\]/);
    expect(fold.firstElementChild).not.toHaveAttribute("inert");
  });

  it("outlines the row picked, never fills it, and picks without navigating", () => {
    panelTree("electronics:resistors");
    const row = document.querySelector("[data-place='electronics:resistors']")!;
    expect(row.className).toMatch(/has-checked:outline-chip-on/);
    expect(row.className).not.toMatch(/bg-chip-on/);
    expect(row.querySelector("input")).toBeChecked();
    expect(document.querySelector("[data-place] a")).toBeNull();
    fireEvent.click(document.querySelector("[data-place='electronics:power'] input")!);
    expect(
      document.querySelector<HTMLInputElement>("[data-place='electronics:power'] input")!.checked,
    ).toBe(true);
    expect(row.querySelector("input")).not.toBeChecked();
  });

  it("draws each level's icon: a department's, a group's, a drawn category's", () => {
    panelTree("electronics:resistors");
    expect(document.querySelector("[data-place='electronics'] svg")).not.toBeNull();
    expect(
      document.querySelector(
        "[data-place='electronics:resistors'] svg[data-icon='electronics:resistors']",
      ),
    ).not.toBeNull();
    // An undrawn department's categories are plain.
    expect(document.querySelector("[data-place='undrawn-dept:o-rings'] svg")).toBeNull();
  });
});
