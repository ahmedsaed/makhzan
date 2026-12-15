/**
 * A product's condition (lib/condition.ts): new unless the URL asks, a badge on
 * anything not new, and the new-only default counted like the other defaults.
 */
import "@testing-library/jest-dom/vitest";
import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ConditionBadge } from "@/components/condition-badge";
import { ResultCard, ResultRow } from "@/components/result";
import type { SearchHit, SearchResponse } from "@/lib/api";
import { conditionBadge, parseCondition } from "@/lib/condition";
import { filtersInForce, normalizeSearch } from "@/lib/filters";
import {
  apiParams,
  hiddenNotNew,
  parseResultsQuery,
  resultsLinks,
  type ResultsData,
} from "@/lib/results-query";

const hit: SearchHit = {
  id: "prod-1",
  domain: "computer-hardware",
  part_number: null,
  title_en: "MSI GeForce RTX 3060 VENTUS 2X 12G",
  title_ar: null,
  brand: null,
  category_slug: "graphics-cards",
  category_ref: "computer-hardware:graphics-cards",
  category_name: "Graphics cards",
  supplier_name: "Shop A",
  supplier_count: 1,
  offer_count: 1,
  min_price: 9500,
  max_price: 9500,
  currency: "EGP",
  in_stock: true,
  image: null,
  last_verified_at: null,
};

function response(facets: Record<string, Record<string, number>>): SearchResponse {
  return { query: "", identifier_query: false, total: 1, limit: 1, offset: 0, hits: [], facets };
}

describe("the URL's condition", () => {
  it("is new unless it names every condition or another one", () => {
    expect(parseCondition(undefined)).toBe("new");
    expect(parseCondition("USED")).toBe("used");
    expect(parseCondition("all")).toBe("all");
    expect(parseCondition("open_box")).toBe("open_box");
    expect(parseCondition("second-hand")).toBe("new");
  });

  it("is sent to the API as asked, so new only is explicit", () => {
    expect(apiParams(parseResultsQuery({ q: "rtx" })).condition).toBe("new");
    expect(apiParams(parseResultsQuery({ q: "rtx", condition: "all" })).condition).toBe("all");
  });

  it("counts as a filter in force only when it widens or narrows new only", () => {
    expect(filtersInForce(parseResultsQuery({ q: "rtx" }))).toBe(0);
    expect(filtersInForce(parseResultsQuery({ q: "rtx", condition: "all" }))).toBe(1);
    expect(filtersInForce(parseResultsQuery({ q: "rtx", condition: "used" }))).toBe(1);
  });

  it("is written only when it is not the default", () => {
    const tidy = (pairs: [string, string][]) => normalizeSearch(pairs).toString();
    // The ticked "New only" before its hidden "all": the default, so dropped.
    expect(
      tidy([
        ["q", "rtx"],
        ["condition", "new"],
        ["condition", "all"],
      ]),
    ).toBe("q=rtx");
    // Unticked: only the hidden "all" is sent.
    expect(
      tidy([
        ["q", "rtx"],
        ["condition", "all"],
      ]),
    ).toBe("q=rtx&condition=all");
  });

  it("toggles between new only and every condition", () => {
    const query = parseResultsQuery({ q: "rtx" });
    expect(resultsLinks("/search", { q: "rtx" }, query).condition).toBe(
      "/search?q=rtx&condition=all",
    );
    const all = parseResultsQuery({ q: "rtx", condition: "all" });
    expect(resultsLinks("/search", { q: "rtx", condition: "all" }, all).condition).toBe(
      "/search?q=rtx",
    );
  });
});

describe("what the new-only default hides", () => {
  const query = parseResultsQuery({ q: "rtx" });
  const data = (facet: Record<string, number>): ResultsData => ({
    result: null,
    unfiltered: null,
    wide: null,
    allConditions: response({ condition: facet }),
  });

  it("is counted off the condition facet of the same search in every condition", () => {
    expect(hiddenNotNew(query, data({ new: 10, used: 4 }))).toEqual({ count: 4, label: "used" });
    expect(hiddenNotNew(query, data({ new: 10, used: 4, refurbished: 1 }))).toEqual({
      count: 5,
      label: "not new",
    });
  });

  it("is nothing once the visitor shows every condition", () => {
    const all = parseResultsQuery({ q: "rtx", condition: "all" });
    expect(hiddenNotNew(all, data({ new: 10, used: 4 })).count).toBe(0);
  });
});

describe("the badge", () => {
  it("is never on new", () => {
    expect(conditionBadge({})).toBeNull();
    expect(conditionBadge({ condition: "new" })).toBeNull();
    const { container } = render(<ConditionBadge item={{ condition: "new" }} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("names anything else", () => {
    expect(conditionBadge({ condition: "open_box" })).toBe("Open box");
    const { getByText } = render(<ConditionBadge item={{ condition: "used" }} />);
    expect(getByText("Used")).toHaveAttribute("data-condition", "used");
  });

  it("is on a used result, list and grid alike (C1: the same facts)", () => {
    for (const Component of [ResultRow, ResultCard]) {
      const { container, unmount } = render(
        <ul>
          <Component hit={{ ...hit, condition: "used" }} />
        </ul>,
      );
      expect(container.querySelector("[data-condition=used]")).toHaveTextContent("Used");
      unmount();
      const plain = render(
        <ul>
          <Component hit={hit} />
        </ul>,
      );
      expect(plain.container.querySelector("[data-condition]")).toBeNull();
      plain.unmount();
    }
  });
});
