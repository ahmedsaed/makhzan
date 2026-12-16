/**
 * A product's condition (lib/condition.ts): every one shown unless the URL names some,
 * ticked in the filters panel, and a badge on anything not new.
 */
import "@testing-library/jest-dom/vitest";
import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ConditionBadge } from "@/components/condition-badge";
import { FiltersPanel } from "@/components/filters-panel";
import { ResultCard, ResultRow } from "@/components/result";
import type { SearchHit, SearchResponse } from "@/lib/api";
import { conditionBadge, parseConditions } from "@/lib/condition";
import { filtersInForce, normalizeSearch } from "@/lib/filters";
import { apiParams, conditionCounts, parseResultsQuery } from "@/lib/results-query";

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

const EVERY = ["new", "used", "refurbished", "open_box"];

describe("the URL's condition", () => {
  it("is every one unless it names some", () => {
    expect(parseConditions(undefined)).toEqual(EVERY);
    expect(parseConditions("all")).toEqual(EVERY);
    expect(parseConditions("second-hand")).toEqual(EVERY);
    expect(parseConditions("new")).toEqual(["new"]);
    expect(parseConditions("USED,new")).toEqual(["new", "used"]);
    // The panel's boxes without JavaScript: one value each.
    expect(parseConditions(["open_box", "used"])).toEqual(["used", "open_box"]);
  });

  it("is always sent to the API", () => {
    expect(apiParams(parseResultsQuery({ q: "rtx" })).condition).toBe("all");
    expect(apiParams(parseResultsQuery({ q: "rtx", condition: "new,used" })).condition).toBe(
      "new,used",
    );
  });

  it("counts as one filter in force when any is left out", () => {
    expect(filtersInForce(parseResultsQuery({ q: "rtx" }))).toBe(0);
    expect(filtersInForce(parseResultsQuery({ q: "rtx", condition: "all" }))).toBe(0);
    expect(filtersInForce(parseResultsQuery({ q: "rtx", condition: "new,used" }))).toBe(1);
    expect(filtersInForce(parseResultsQuery({ q: "rtx", condition: "used" }))).toBe(1);
  });

  it("is written as one list, only when a box is unticked", () => {
    const tidy = (...ticked: string[]) =>
      normalizeSearch([
        ["q", "rtx"],
        ...ticked.map((value): [string, string] => ["condition", value]),
      ]).get("condition");
    expect(tidy(...EVERY)).toBeNull();
    expect(tidy()).toBeNull();
    expect(tidy("all")).toBeNull();
    expect(tidy("used")).toBe("used");
    expect(tidy("new", "open_box")).toBe("new,open_box");
  });
});

describe("how many each condition would list", () => {
  it("is the condition facet, with new as the rest of the total", () => {
    // 2 of the 16 were indexed before conditions existed: no value, so new.
    const allConditions = response({
      in_stock: { true: 16 },
      condition: { new: 10, used: 3, open_box: 1 },
    });
    expect(conditionCounts({ allConditions })).toEqual({
      new: 12,
      used: 3,
      refurbished: 0,
      open_box: 1,
    });
  });

  it("is unknown when it could not be counted", () => {
    expect(conditionCounts({ allConditions: null })).toBeNull();
  });
});

describe("the panel's Condition rows", () => {
  const rows = (raw: Record<string, string>) => {
    const { container } = render(
      <FiltersPanel
        query={parseResultsQuery(raw)}
        context={{ taxonomy: null, pill: "Search" }}
        conditions={{ new: 12, used: 3, refurbished: 0, open_box: 1 }}
      />,
    );
    const section = container.querySelector("[data-filter-section=condition]")!;
    return {
      text: [...section.querySelectorAll("label")].map((row) => row.textContent),
      ticked: [...section.querySelectorAll<HTMLInputElement>("input:checked")].map((i) => i.value),
    };
  };

  it("lists every condition with its count, all ticked by default", () => {
    expect(rows({ q: "rtx" })).toEqual({
      text: ["New12", "Used3", "Refurbished0", "Open box1"],
      ticked: EVERY,
    });
  });

  it("ticks only the ones the URL names", () => {
    expect(rows({ q: "rtx", condition: "used,open_box" }).ticked).toEqual(["used", "open_box"]);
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
