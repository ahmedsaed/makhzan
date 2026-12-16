/**
 * A product's condition (lib/condition.ts): every one shown unless the URL asks for one,
 * picked in the filters panel, and a badge on anything not new.
 */
import "@testing-library/jest-dom/vitest";
import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ConditionBadge } from "@/components/condition-badge";
import { FiltersPanel } from "@/components/filters-panel";
import { ResultCard, ResultRow } from "@/components/result";
import type { SearchHit, SearchResponse } from "@/lib/api";
import { conditionBadge, parseCondition } from "@/lib/condition";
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

describe("the URL's condition", () => {
  it("is every one unless it names one", () => {
    expect(parseCondition(undefined)).toBe("all");
    expect(parseCondition("new")).toBe("new");
    expect(parseCondition("USED")).toBe("used");
    expect(parseCondition("all")).toBe("all");
    expect(parseCondition("open_box")).toBe("open_box");
    expect(parseCondition("second-hand")).toBe("all");
  });

  it("is always sent to the API", () => {
    expect(apiParams(parseResultsQuery({ q: "rtx" })).condition).toBe("all");
    expect(apiParams(parseResultsQuery({ q: "rtx", condition: "new" })).condition).toBe("new");
  });

  it("counts as a filter in force when one is picked", () => {
    expect(filtersInForce(parseResultsQuery({ q: "rtx" }))).toBe(0);
    expect(filtersInForce(parseResultsQuery({ q: "rtx", condition: "all" }))).toBe(0);
    expect(filtersInForce(parseResultsQuery({ q: "rtx", condition: "new" }))).toBe(1);
    expect(filtersInForce(parseResultsQuery({ q: "rtx", condition: "used" }))).toBe(1);
  });

  it("is written only when one is picked", () => {
    const tidy = (condition: string) =>
      normalizeSearch([
        ["q", "rtx"],
        ["condition", condition],
      ]).toString();
    expect(tidy("all")).toBe("q=rtx");
    expect(tidy("new")).toBe("q=rtx&condition=new");
    expect(tidy("used")).toBe("q=rtx&condition=used");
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
      all: 16,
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
        conditions={{ all: 16, new: 12, used: 3, refurbished: 0, open_box: 1 }}
      />,
    );
    const section = container.querySelector("[data-filter-section=condition]")!;
    return {
      text: [...section.querySelectorAll("label")].map((row) => row.textContent),
      picked: section.querySelector<HTMLInputElement>("input:checked")?.value,
    };
  };

  it("lists every condition, all of them picked by default", () => {
    expect(rows({ q: "rtx" })).toEqual({
      text: ["Any condition16", "New12", "Used3", "Refurbished0", "Open box1"],
      picked: "all",
    });
  });

  it("picks the one the URL asks for", () => {
    expect(rows({ q: "rtx", condition: "used" }).picked).toBe("used");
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
