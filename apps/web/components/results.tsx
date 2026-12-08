import { FiltersPanel, type CategoryChoice } from "@/components/filters-panel";
import { Link } from "@/components/link";
import { ResultList, ViewToggle } from "@/components/result-list";
import { SortSelect } from "@/components/sort-select";
import type { SearchResponse } from "@/lib/api";
import { scopeLevels } from "@/lib/filters";
import { formatCount, plural } from "@/lib/format";
import {
  PAGE_SIZE,
  SORTS,
  countText,
  flatParams,
  groupCategoryFacet,
  hiddenCounts,
  resultsLinks,
  type HiddenCounts,
  type RawParams,
  type ResultsData,
  type ResultsQuery,
} from "@/lib/results-query";
import { STALE_AFTER_DAYS } from "@/lib/freshness";
import { cn } from "@/lib/utils";

type Links = ReturnType<typeof resultsLinks>;

/** Parameters a page fixes itself (a department page's department), which the visitor
 *  therefore cannot remove from the results by a link on this page. */
export type Locked = ("domain" | "category" | "shop")[];

/**
 * The results half of every results page — search, department, category, a shop's
 * search: the toolbar, the results or why there are none, paging, and the
 * filters panel the header's funnel opens (components/filters-panel.tsx). One
 * component, so the pages cannot drift apart in wording or layout.
 *
 * Every filter is in that panel; nothing filters from the page itself any more
 * (the chip bar, the "Category, price" rail and its sheet are gone). The
 * toolbar keeps the count, the "N more out of stock / out of date"
 * shortcuts, the sort and list/grid.
 *
 * `top` is an optional block above the results (search's "Top categories").
 *
 * `variant="browse"` is the department, group and category pages' (layout B):
 * the page's own tree navigates, so its category is a level of "Searching in"
 * rather than a Category list to choose from.
 */
export function Results({
  pathname,
  raw,
  query,
  data,
  names,
  locked = [],
  shopName,
  hideShop,
  top,
  variant = "search",
  className,
}: {
  pathname: string;
  raw: RawParams;
  query: ResultsQuery;
  data: ResultsData & { result: SearchResponse };
  /** `ref` → display name, from GET /categories. */
  names: Map<string, string>;
  locked?: Locked;
  shopName?: string;
  /** One shop's own page: results leave its name out (see ResultRow). */
  hideShop?: boolean;
  top?: React.ReactNode;
  /** `browse`: the department pages', whose category is where the visitor is. */
  variant?: "search" | "browse";
  className?: string;
}) {
  const { result } = data;
  const links = resultsLinks(pathname, raw, query);
  const total = result.total ?? 0;
  const hidden = hiddenCounts(query, data);
  const now = new Date();
  const removable = (key: Locked[number]) => !locked.includes(key);

  const list =
    total === 0 ? (
      <NoResults
        query={query}
        links={links}
        hidden={hidden}
        shopName={shopName}
        removable={removable}
      />
    ) : (
      <>
        <ResultList
          hits={result.hits}
          now={now}
          hideShop={hideShop}
          className="-mx-4 mt-3 md:mx-0 lg:data-[view=list]:overflow-hidden lg:data-[view=list]:rounded-card lg:data-[view=list]:border-x"
        />
        <Pagination offset={query.offset} total={total} links={links} />
      </>
    );

  return (
    <div className={cn("flex flex-col gap-3 lg:gap-4", className)}>
      {top}
      <div className="min-w-0">
        <ResultsToolbar
          pathname={pathname}
          raw={raw}
          query={query}
          total={total}
          hidden={hidden}
          links={links}
        />
        {list}
      </div>
      <FiltersPanel
        query={query}
        levels={scopeLevels(query, { shopName, names, categoryLevel: variant === "browse" })}
        categories={variant === "search" ? categoryChoice(query, data, names) : null}
      />
    </div>
  );
}

/**
 * The Category list for search and a shop's page: the facet of the same search
 * without the picked category (`wide`), so every category stays pickable once
 * one is picked, with the count it would give.
 */
export function categoryChoice(
  query: ResultsQuery,
  data: ResultsData,
  names: Map<string, string>,
): CategoryChoice {
  const wide = data.wide ?? data.result;
  const groups = groupCategoryFacet(wide?.facets?.category_ref);
  const picked = query.category;
  if (picked && !groups.some((g) => g.categories.some((c) => c.ref === picked))) {
    // The picked category must stay visible (and checked) even at zero, and a
    // group (whose products sit on its children) is never in the leaf facet.
    groups.push({
      domain: picked.split(":")[0],
      count: 0,
      categories: [{ ref: picked, count: 0 }],
    });
  }
  return { groups, picked, anyCount: wide?.total ?? 0, names };
}

/**
 * The count, "N more out of stock" (one click shows them, rule C2), "N more
 * out of date" (likewise, C2b), the sort and the list/grid toggle. Each count
 * is exactly what its own click adds; results both out of stock and out of
 * date are in neither (see `hiddenCounts`). A phone has no room for all of it on one line:
 * the count gets its own, sort and the view toggle share the next.
 */
export function ResultsToolbar({
  pathname,
  raw,
  query,
  total,
  hidden,
  links,
}: {
  pathname: string;
  raw: RawParams;
  query: ResultsQuery;
  total: number;
  hidden: HiddenCounts;
  links: Links;
}) {
  const more = [
    { count: hidden.outOfStock, href: links.showOutOfStock, label: "out of stock", key: "stock" },
    { count: hidden.stale, href: links.showStale, label: "out of date", key: "stale" },
  ].filter((item) => item.count > 0);
  return (
    <div className="flex flex-wrap items-center gap-x-2 gap-y-1 sm:gap-y-2">
      <p
        data-count
        className="basis-full text-[13px] text-ink-2 sm:me-auto sm:basis-auto lg:text-sm"
      >
        <span className="tabular">{countText(total, query.inStockOnly)}</span>
        {more.map((item) => (
          <span key={item.key}>
            {" · "}
            <Link
              href={item.href}
              data-show-hidden={item.key}
              title={
                item.key === "stale"
                  ? `Not checked in the last ${STALE_AFTER_DAYS} days: prices may be out of date`
                  : undefined
              }
              // 44px to tap on a phone (S4); the toolbar's own height from `sm`.
              className="inline-flex min-h-11 items-center text-link underline-offset-2 hover:underline sm:min-h-0"
            >
              {formatCount(item.count)} more {item.label}
            </Link>
          </span>
        ))}
      </p>
      {total > 0 && (
        <>
          <SortSelect
            pathname={pathname}
            params={flatParams(raw)}
            options={SORTS}
            current={query.sort ?? ""}
            className="me-auto sm:me-0"
          />
          <ViewToggle />
        </>
      )}
    </div>
  );
}

/** Previous · "31–60 of 120" · Next, as links: every page is a URL. */
export function Pagination({
  offset,
  total,
  links,
}: {
  offset: number;
  total: number;
  links: Links;
}) {
  if (total <= PAGE_SIZE && offset === 0) return null;
  const button =
    "flex h-11 items-center rounded-control border border-line-strong bg-surface px-4 text-ink hover:border-ink-3";
  return (
    <nav aria-label="Pages" className="mt-5 flex items-center justify-between gap-3 text-sm">
      {offset > 0 ? (
        <Link href={links.page(Math.max(0, offset - PAGE_SIZE))} rel="prev" className={button}>
          Previous
        </Link>
      ) : (
        <span />
      )}
      {offset < total && (
        <span className="text-[13px] text-ink-3 tabular">
          {formatCount(offset + 1)}–{formatCount(Math.min(offset + PAGE_SIZE, total))} of{" "}
          {formatCount(total)}
        </span>
      )}
      {offset + PAGE_SIZE < total ? (
        <Link href={links.page(offset + PAGE_SIZE)} rel="next" className={button}>
          Next
        </Link>
      ) : (
        <span />
      )}
    </nav>
  );
}

/** The API could not be reached: the page stays up and says so. */
export function NotAnswering({
  title = "Search is not answering",
  className,
}: {
  title?: string;
  className?: string;
}) {
  return (
    <div
      role="alert"
      data-state="not-answering"
      className={cn("rounded-card border border-line bg-surface px-5 py-8", className)}
    >
      <p className="font-display text-base font-bold text-ink">{title}</p>
      <p className="mt-1 text-sm text-ink-2">
        The catalogue could not be reached just now. Try again in a minute.
      </p>
    </div>
  );
}

function NoResults({
  query,
  links,
  hidden,
  shopName,
  removable,
}: {
  query: ResultsQuery;
  links: Links;
  hidden: HiddenCounts;
  shopName?: string;
  removable: (key: Locked[number]) => boolean;
}) {
  // Everything that matched is hidden by a default: say which, one click
  // shows them.
  const { outOfStock, stale, both } = hidden;
  if (outOfStock + stale + both > 0) {
    const button = "inline-flex h-11 items-center rounded-control px-4 text-sm font-semibold";
    const matched = outOfStock + stale + both;
    const state =
      stale + both === 0
        ? "only-out-of-stock"
        : outOfStock + both === 0
          ? "only-stale"
          : "only-hidden";
    return (
      <div data-state={state} className="mt-4 rounded-card border border-line bg-surface px-5 py-8">
        <p className="font-display text-base font-bold text-ink">
          {state === "only-out-of-stock"
            ? "Nothing in stock"
            : state === "only-stale"
              ? "Nothing checked recently"
              : "Nothing in stock and recently checked"}
        </p>
        <p className="mt-1 text-sm text-ink-2">
          {plural(matched, "product")} {matched === 1 ? "matches" : "match"},{" "}
          {state === "only-out-of-stock"
            ? `but no shop has ${matched === 1 ? "it" : "them"} in stock.`
            : state === "only-stale"
              ? `but none was checked in the last ${STALE_AFTER_DAYS} days, so prices may be out of date.`
              : `but each is out of stock, or not checked in the last ${STALE_AFTER_DAYS} days.`}
        </p>
        <div className="mt-4 flex flex-wrap gap-2">
          {outOfStock > 0 && (
            <Link href={links.showOutOfStock} className={cn(button, "bg-action text-action-ink")}>
              Show {formatCount(outOfStock)} out of stock
            </Link>
          )}
          {stale > 0 && (
            <Link
              href={links.showStale}
              className={cn(
                button,
                outOfStock > 0
                  ? "border border-line-strong bg-surface text-ink hover:border-ink-3"
                  : "bg-action text-action-ink",
              )}
            >
              Show {formatCount(stale)} out of date
            </Link>
          )}
          {/* Only out of stock *and* out of date: neither link alone shows
              these, so the way to them is both at once. */}
          {both > 0 && (
            <Link
              href={links.showEverything}
              className={cn(
                button,
                outOfStock + stale > 0
                  ? "border border-line-strong bg-surface text-ink hover:border-ink-3"
                  : "bg-action text-action-ink",
              )}
            >
              Show all {formatCount(matched)}
            </Link>
          )}
        </div>
      </div>
    );
  }

  const removals: { label: string; href: string }[] = [];
  if (query.shop && removable("shop")) {
    removals.push({
      label: `Search all shops, not just ${shopName ?? query.shop}`,
      href: links.clear("shop"),
    });
  }
  if (query.minSuppliers) {
    removals.push({ label: "Remove “2+ shops”", href: links.clear("min_suppliers") });
  }
  if (query.category && removable("category")) {
    removals.push({ label: "Any category", href: links.clear("category") });
  }
  if (query.domain && removable("domain")) {
    removals.push({ label: "Every department", href: links.clear("domain") });
  }
  if (query.minPrice !== undefined || query.maxPrice !== undefined) {
    removals.push({ label: "Any price", href: links.clear("min_price", "max_price") });
  }

  return (
    <div
      data-state="no-results"
      className="mt-4 rounded-card border border-dashed border-line-strong px-5 py-10 text-center"
    >
      <p className="font-display text-base font-bold text-ink">Nothing matched</p>
      <p className="mt-1 text-sm text-ink-2">
        {removals.length > 0
          ? "Try without some of the filters."
          : query.q
            ? "Try the part number on its own, or fewer words."
            : "No products are filed here right now."}
      </p>
      {removals.length > 0 && (
        <ul className="mt-4 flex flex-wrap justify-center gap-2">
          {removals.map((removal) => (
            <li key={removal.href}>
              <Link
                href={removal.href}
                className="inline-flex h-11 items-center rounded-control border border-line-strong bg-surface px-4 text-sm text-ink hover:border-ink-3"
              >
                {removal.label}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
