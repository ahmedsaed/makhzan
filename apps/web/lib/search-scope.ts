/**
 * What a page is narrowed to — the shop, department and category — named for
 * the header field's placeholder ("Search in Resistors at Shop A"). A search
 * from the Resistors page once searched all of Electronics: the category was
 * never sent.
 *
 * What a new search keeps is the filters panel's to say, not this module's:
 * every level here is a ticked checkbox in its "Searching in", and the
 * standing filters (In stock, Checked recently, 2+ shops) and the sort are
 * its other controls, all belonging to the header's form (lib/filters.ts).
 * The price range and the page belonged to the last results: the page is
 * never carried, and the price only by Show results (components/header-search-field.tsx).
 *
 * Parameter names are lib/results-query.ts's URL contract.
 */
import { departmentLabel } from "@/lib/departments";

export type SearchScope = {
  /** `shop`, `domain`, `category`: what the page is narrowed to. */
  params: Record<string, string>;
  /** The placeholder's subject: "Resistors at Shop A". */
  label: string;
};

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
