/**
 * The filters panel's logic: one place for every filter, opened by the funnel
 * button inside the header's search field (components/header-search-field.tsx)
 * and drawn by the page that lists results (components/filters-panel.tsx).
 *
 * Every control in the panel belongs to the header's form through the HTML
 * `form` attribute, so "Show results" submits the search words and the filters
 * together, as one plain GET to /search, with JavaScript off too. What a page is
 * narrowed to and its standing filters are the panel's controls in their
 * current state, so a new search typed in the field keeps them unless the
 * visitor changes them in the panel.
 *
 * Parameter names are lib/results-query.ts's URL contract.
 */
import { departmentLabel } from "@/lib/departments";
import { HIDE_STALE, SHOW_ALL_STOCK, SHOW_STALE, type ResultsQuery } from "@/lib/results-query";

/** The header form's id, which every control in the panel names in `form=`. */
export const SEARCH_FORM_ID = "site-search";
/** The panel's id, which the header's funnel button names in `popovertarget=`. */
export const FILTERS_ID = "filters";
/** The field's anchor, which the panel hangs under from `md`. */
export const SEARCH_FIELD_ANCHOR = "--search-field";

/**
 * What an ticked "In stock" submits. It comes before an always-present
 * `in_stock=all` in the form, and the URL contract reads the first value, so
 * ticked means in stock only and unticked means everything: a checkbox alone
 * submits nothing when unticked, which would read as the default.
 */
export const IN_STOCK_ON = "true";

/** One level of what the page is narrowed to: a checkbox in "Searching in". */
export type ScopeLevel = {
  name: "shop" | "domain" | "category";
  value: string;
  label: string;
  /** What kind of level it is, beside its name: "Shop", "Department", "Category". */
  kind: string;
};

const KINDS = { shop: "Shop", domain: "Department", category: "Category" } as const;

/**
 * The levels a results page is narrowed to, broadest first: the shop, the
 * department, the category. `categoryLevel` is false where the category is
 * chosen in the panel's own Category list instead (search, a shop's page);
 * a department page's category is where the visitor is, so it is a level.
 */
export function scopeLevels(
  query: Pick<ResultsQuery, "shop" | "domain" | "category">,
  {
    shopName,
    names,
    categoryLevel,
  }: { shopName?: string | null; names?: Map<string, string>; categoryLevel: boolean },
): ScopeLevel[] {
  const levels: ScopeLevel[] = [];
  const add = (name: ScopeLevel["name"], value: string, label: string) =>
    levels.push({ name, value, label, kind: KINDS[name] });
  if (query.shop) add("shop", query.shop, shopName || query.shop);
  if (query.domain) add("domain", query.domain, departmentLabel(query.domain));
  if (categoryLevel && query.category) {
    add("category", query.category, names?.get(query.category) ?? query.category.split(":").pop()!);
  }
  return levels;
}

/**
 * The badge on the funnel: how many things narrow the results or depart from
 * the defaults, which is what the panel lets the visitor untick or reset —
 * each level the page is narrowed to, 2+ shops, a price range (one, however
 * many ends it has), and In stock or Checked recently set against the page's
 * own default.
 */
export function filtersInForce(query: ResultsQuery): number {
  return [
    query.shop,
    query.domain,
    query.category,
    query.minSuppliers,
    query.minPrice !== undefined || query.maxPrice !== undefined ? true : undefined,
    query.inStockOnly ? undefined : true,
    query.freshOnly === query.freshByDefault ? undefined : true,
  ].filter((value) => value !== undefined).length;
}

/** The order a submitted search's parameters are written in. */
const ORDER = [
  "q",
  "shop",
  "domain",
  "category",
  "in_stock",
  "stale",
  "min_suppliers",
  "min_price",
  "max_price",
  "sort",
  "all",
];

/**
 * A submitted search, as the shortest URL that means the same: what the form
 * sends with JavaScript off works as it is (the contract reads the first of a
 * repeated parameter), and with JavaScript the header rewrites it with this
 * before navigating.
 *
 * - The first value of each parameter wins; empty values go.
 * - `in_stock` is kept only when it asks for everything.
 * - `stale` is kept only against the default of the page it lands on: a stale
 *   shop's (`freshByDefaultWithShop`, false) when the search keeps that shop,
 *   else recently checked only.
 * - `listAll`: a search with no words and nothing narrowing it would be the
 *   search landing page; from the panel's Show results it means every product.
 */
export function normalizeSearch(
  entries: Iterable<[string, string]>,
  {
    freshByDefaultWithShop = true,
    listAll = false,
  }: { freshByDefaultWithShop?: boolean; listAll?: boolean } = {},
): URLSearchParams {
  const first = new Map<string, string>();
  for (const [key, raw] of entries) {
    const value = raw.trim();
    if (!first.has(key)) first.set(key, value);
  }
  for (const [key, value] of first) if (!value) first.delete(key);

  const stock = first.get("in_stock")?.toLowerCase();
  if (stock === SHOW_ALL_STOCK || stock === "false") first.set("in_stock", SHOW_ALL_STOCK);
  else first.delete("in_stock");

  const stale = first.get("stale")?.toLowerCase();
  const freshByDefault = first.has("shop") ? freshByDefaultWithShop : true;
  const fresh = stale === SHOW_STALE ? false : stale === HIDE_STALE ? true : freshByDefault;
  if (fresh === freshByDefault) first.delete("stale");
  else first.set("stale", fresh ? HIDE_STALE : SHOW_STALE);

  const narrowed = ["q", "shop", "domain", "category"].some((key) => first.has(key));
  if (narrowed) first.delete("all");
  else if (listAll) first.set("all", "1");

  const out = new URLSearchParams();
  const keys = [
    ...ORDER.filter((key) => first.has(key)),
    ...[...first.keys()].filter((key) => !ORDER.includes(key)),
  ];
  for (const key of keys) out.set(key, first.get(key)!);
  return out;
}
