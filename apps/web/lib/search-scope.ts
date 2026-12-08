/**
 * What a new search from the header keeps of the page it starts on.
 *
 * **The scope** — the shop, department and category the visitor narrowed to —
 * is kept, shown as a chip naming it ("Resistors", "Resistors at Shop A"),
 * and dropped only when they remove the chip. A search from the Resistors page
 * once searched all of Electronics instead: the category was never sent.
 *
 * **The standing filters** — In stock, Checked recently, 2+ shops and the sort —
 * are kept too: they say how the visitor likes to search, not what they last
 * searched for, so they survive the chip's removal as well.
 *
 * **What belonged to the last results** — the price range and the page — is
 * not: a range picked for one query would quietly hide the next one's results.
 *
 * Parameter names are lib/results-query.ts's URL contract.
 */
import { departmentLabel } from "@/lib/departments";
import type { RawParams } from "@/lib/results-query";

/** Kept from the page's URL into the new search, when the page sets them. */
export const CARRIED = ["in_stock", "stale", "min_suppliers", "sort"] as const;

export type SearchScope = {
  /** Submitted with the query while the chip stands: `shop`, `domain`, `category`. */
  params: Record<string, string>;
  /** The chip's text and the placeholder's subject: "Resistors at Shop A". */
  label: string;
};

/** The standing filters the page's URL sets, to submit with the next search. */
export function carriedParams(raw: RawParams): Record<string, string> {
  const kept: Record<string, string> = {};
  for (const name of CARRIED) {
    const value = one(raw[name]);
    if (value) kept[name] = value;
  }
  return kept;
}

/**
 * The scope of a page, from what it is narrowed to and the names it already
 * has. Null when it is narrowed to nothing. A category's department is sent
 * with it, as the department pages' own results do, so /search heads the
 * results with it.
 */
export function searchScope({
  shop,
  shopName,
  domain,
  category,
  categoryName,
}: {
  shop?: string | null;
  shopName?: string | null;
  domain?: string | null;
  category?: string | null;
  categoryName?: string | null;
}): SearchScope | null {
  const department = domain || (category?.includes(":") ? category.split(":")[0] : null);
  const params: Record<string, string> = {};
  if (shop) params.shop = shop;
  if (department) params.domain = department;
  if (category) params.category = category;

  const shopLabel = shop ? shopName || shop : null;
  const place = category
    ? categoryName || category.split(":").pop()!
    : department
      ? departmentLabel(department)
      : null;
  const label = place && shopLabel ? `${place} at ${shopLabel}` : (place ?? shopLabel);
  return label ? { params, label } : null;
}

function one(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}
