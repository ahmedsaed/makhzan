/**
 * The filters panel's logic: one place for every filter, opened by the funnel
 * button inside the header's search field (components/header-search-field.tsx)
 * and drawn by the page that lists results (components/filters-panel.tsx).
 *
 * Every control in the panel belongs to the header's form through the HTML
 * `form` attribute, so "Show results" submits the search words and the filters
 * together: with JavaScript off as one plain GET to /search, with it to the
 * page the visitor is on when that page can show the result (`searchTarget`).
 * What a page is narrowed to and its standing filters are the panel's
 * controls in their current state, so a new search typed in the field keeps
 * them unless the visitor changes them in the panel.
 *
 * Parameter names are lib/results-query.ts's URL contract.
 */
import {
  HIDE_STALE,
  PLACE,
  SHOW_ALL_STOCK,
  SHOW_STALE,
  fromPlace,
  type RawParams,
  type ResultsQuery,
} from "@/lib/results-query";
import { conditionParam, everyCondition, parseConditions } from "@/lib/condition";
import { currentCategory } from "@/lib/redirects";
import { routes } from "@/lib/routes";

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

/** The place a query is narrowed to: its category, else its department. */
export function placeOf(query: Pick<ResultsQuery, "domain" | "category">): string {
  return query.category ?? query.domain ?? "";
}

/**
 * What a page is by its own path: a department or category page's place, a
 * shop page's shop. Not a filter: it is where the visitor is.
 */
export type OwnPlace = { shop?: string; place?: string };

/**
 * The badge on the funnel and the pill: how many filters are in force beyond
 * what the page itself is. The rule, the same on every page type
 * (docs/DESIGN.md, "Filters live in one place"): the place and shop the page's
 * own path names never count; a place or shop the query adds does, once each
 * (a category counts once, its department with it); then 2+ shops, a price
 * range (one, whatever its ends), In stock or Checked recently set against
 * the page's own default, and any condition left out. So
 * /departments/electronics/relays shows nothing, and /search?category=electronics:relays shows 1: the same results, but only
 * one of them is a page that is Relays.
 */
export function filtersInForce(query: ResultsQuery, own: OwnPlace = {}): number {
  const place = placeOf(query);
  return [
    query.shop && query.shop !== own.shop ? true : undefined,
    place && place !== own.place ? true : undefined,
    query.minSuppliers,
    query.minPrice !== undefined || query.maxPrice !== undefined ? true : undefined,
    query.inStockOnly ? undefined : true,
    query.freshOnly === query.freshByDefault ? undefined : true,
    everyCondition(query.conditions) ? undefined : true,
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
  "condition",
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
 * - The first value of each other parameter wins; empty values go.
 * - `place`, the category picker's, becomes `domain` or `category`.
 * - A retired category (lib/redirects.ts) becomes the one that holds it now.
 * - `in_stock` is kept only when it asks for everything.
 * - `condition`, one value per ticked box, becomes one list, kept only when a
 *   box is unticked.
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
  const condition: string[] = [];
  for (const [key, raw] of entries) {
    const value = raw.trim();
    if (key === "condition") condition.push(value);
    if (!first.has(key)) first.set(key, value);
  }
  // The picker's choice is the place, even an empty one (every department):
  // it replaces any department or category the form also carried.
  if (first.has(PLACE)) {
    const { domain, category } = fromPlace(first.get(PLACE)!);
    first.delete(PLACE);
    first.delete("domain");
    first.delete("category");
    if (domain) first.set("domain", domain);
    if (category) first.set("category", category);
  }
  for (const [key, value] of first) if (!value) first.delete(key);
  if (first.has("category")) first.set("category", currentCategory(first.get("category")!));

  const stock = first.get("in_stock")?.toLowerCase();
  if (stock === SHOW_ALL_STOCK || stock === "false") first.set("in_stock", SHOW_ALL_STOCK);
  else first.delete("in_stock");

  const conditions = parseConditions(condition);
  if (everyCondition(conditions)) first.delete("condition");
  else first.set("condition", conditionParam(conditions));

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

/**
 * Where a submitted search goes with JavaScript: the page the visitor is on
 * when that page can show it, else /search ("Stay where possible", the
 * owner's decision of December 2026). Without JavaScript the form goes to
 * /search, its `action`.
 *
 * - A shop's page, the shop still ticked: the same page, narrowed by the rest
 *   (`/shops/x?category=…`). A shop's page reads `q` and every filter.
 * - A department, group or category page, no shop, and a place inside a
 *   department: that place's own page, with the words and filters as its
 *   query (`/departments/d/c?q=…&min_price=…`). The department pages read `q`
 *   and every filter; another department's page is a page of the same kind.
 * - Anything else, /search: every department, a shop picked from a
 *   department page, a bare category slug from an old link.
 *
 * Every path page keeps its path as its canonical (lib/metadata.ts,
 * `pagedPath`), so none of these is a new page to index.
 */
/**
 * The tidy address of a /search request, or null when it is tidy already.
 *
 * Without JavaScript the filters panel submits every control as it stands:
 * a ticked toggle beside its hidden "all", empty price fields, the picker's
 * `place`. The results read right from that, but the address reads
 * `in_stock=true&in_stock=all&min_price=&max_price=`. The search page
 * redirects such an address to what `normalizeSearch` makes of it, the same
 * address the header navigates to with JavaScript. It compares the values,
 * not their order, so an address the site's own links build is never
 * redirected for the order of its parameters alone.
 */
export function tidySearchAddress(
  raw: RawParams,
  { freshByDefaultWithShop = true }: { freshByDefaultWithShop?: boolean } = {},
): string | null {
  const entries: [string, string][] = [];
  for (const [key, value] of Object.entries(raw)) {
    if (value === undefined) continue;
    for (const one of Array.isArray(value) ? value : [value]) entries.push([key, one]);
  }
  const tidy = normalizeSearch(entries, {
    freshByDefaultWithShop,
    // The picker's submit, or a list of everything, still lists everything
    // when nothing narrows it, rather than falling back to the landing page.
    listAll: raw[PLACE] !== undefined || raw.all !== undefined,
  });
  const key = (pairs: Iterable<[string, string]>) =>
    [...pairs]
      .map(([name, value]) => `${name}=${value}`)
      .sort()
      .join("&");
  if (key(entries) === key(tidy.entries())) return null;
  const query = tidy.toString();
  return query ? `/search?${query}` : "/search";
}

export function searchTarget(params: URLSearchParams, pathname: string): string {
  const out = new URLSearchParams(params);
  const shopPage = /^\/shops\/([^/]+)\/?$/.exec(pathname);
  const shop = out.get("shop");
  if (shopPage && shop && shop === decodeURIComponent(shopPage[1])) {
    out.delete("shop");
    out.delete("all");
    return withQuery(routes.shop(shop), out);
  }
  if (pathname.startsWith("/departments/") && !shop) {
    const domain = out.get("domain");
    const category = out.get("category");
    const department = category?.includes(":") ? category.split(":")[0] : domain;
    if (department && (!domain || domain === department)) {
      out.delete("domain");
      out.delete("category");
      out.delete("all");
      return withQuery(category ? routes.category(category) : routes.department(department), out);
    }
  }
  return withQuery("/search", out);
}

function withQuery(path: string, params: URLSearchParams): string {
  const query = params.toString();
  return query ? `${path}?${query}` : path;
}
