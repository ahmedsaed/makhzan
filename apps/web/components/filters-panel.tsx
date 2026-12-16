import { X } from "lucide-react";

import { FiltersPill } from "@/components/filters-pill";
import { FiltersPopover } from "@/components/filters-popover";
import { PlaceTree } from "@/components/place-tree";
import { TREE_LABEL } from "@/components/tree-rows";
import type { Category, SearchResponse } from "@/lib/api";
import {
  FILTERS_ID,
  IN_STOCK_ON,
  SEARCH_FORM_ID,
  filtersInForce,
  placeOf,
  type OwnPlace,
} from "@/lib/filters";
import {
  ALL_CONDITIONS,
  CONDITIONS,
  CONDITION_LABELS,
  type ConditionFilter,
} from "@/lib/condition";
import { formatCount } from "@/lib/format";
import { STALE_AFTER_DAYS } from "@/lib/freshness";
import { placeTree } from "@/lib/place-tree";
import {
  HIDE_STALE,
  PLACE,
  SHOW_ALL_STOCK,
  SHOW_STALE,
  facetTotal,
  type ResultsQuery,
} from "@/lib/results-query";
import { cn } from "@/lib/utils";

/** What the page knows that the panel draws from, beside the query. */
export type PanelContext = {
  /** The whole taxonomy, for the category tree; null when it could not be
   *  fetched (the place in force is then kept as it is, unpickable). */
  taxonomy: Category[] | null;
  /** What the page is by its own path, which the badge does not count. */
  own?: OwnPlace;
  /** The shop's name, when the search is narrowed to one. */
  shopName?: string;
  /** Where the page is, on the phone's pill: "Resistors", "Shop A". */
  pill: string;
};

const TITLE_ID = "filters-title";

/**
 * Every filter in one panel (the owner's decision, December 2026), opened by
 * the funnel button at the end of the header's search field and, on a phone,
 * by the floating "{place} · Filters" pill: "Searching in" (the shop, when
 * the search is narrowed to one; unticking widens), Availability (In stock,
 * Checked recently), Condition (all of them, or one), Shops (2+ shops), Price,
 * and the category tree (components/place-tree.tsx), the same on every page that lists products.
 * Nothing applies until Show results, or until the panel is closed with
 * something changed (components/filters-popover.tsx).
 *
 * Rendered by the page, which has the data (names, facet counts, its own
 * defaults); the button lives in the header. Two native features join them,
 * so all of it works with JavaScript off: the panel is a popover the button
 * opens (`popovertarget`), and every control here belongs to the header's
 * form (`form="site-search"`), so Show results, or Enter in the field, submits
 * the search words and the filters together as one GET to /search. With
 * JavaScript the header goes to the page the visitor is on when it can show
 * the result (lib/filters.ts, `searchTarget`). The same controls in their
 * current state are what a new search keeps.
 *
 * Default-on toggles submit both ways: a ticked checkbox sends its value
 * before an always-present hidden "everything" value of the same name, and
 * the URL contract reads the first, so an unticked box (which sends nothing)
 * still says "everything". With JavaScript the header rewrites the URL to its
 * shortest form (lib/filters.ts, `normalizeSearch`).
 *
 * `wide` is the page's search run in every department: its facets are the
 * tree's counts (lib/place-tree.ts). `conditions` is how many products each
 * condition would list (lib/results-query.ts, `conditionCounts`).
 */
export function FiltersPanel({
  query,
  context,
  wide,
  conditions,
}: {
  query: ResultsQuery;
  context: PanelContext;
  wide?: SearchResponse | null;
  conditions?: Record<ConditionFilter, number> | null;
}) {
  const { taxonomy, own = {}, shopName, pill } = context;
  const picked = placeOf(query);
  const nodes = taxonomy ? placeTree(taxonomy, wide?.facets, picked) : null;
  const count = filtersInForce(query, own);
  return (
    <>
      <FiltersPill place={pill} count={count} />
      <FiltersPopover
        // A new page's state, never the last one's: after a navigation inside
        // the app React would otherwise keep the boxes as the visitor left them.
        key={JSON.stringify([query, own])}
        labelledBy={TITLE_ID}
        freshByDefault={query.freshByDefault}
      >
        <div
          data-sheet-handle
          className="flex touch-none items-center justify-between border-b border-line px-4 pt-2 select-none md:touch-auto md:pt-0 md:select-auto"
        >
          <span
            aria-hidden="true"
            className="absolute top-2 left-1/2 block h-1 w-10 -translate-x-1/2 rounded-full bg-line-strong md:hidden"
          />
          <h2 id={TITLE_ID} className="pt-2 font-display text-base font-bold md:pt-0">
            Filters
          </h2>
          <button
            type="button"
            popoverTarget={FILTERS_ID}
            popoverTargetAction="hide"
            aria-label="Close filters"
            className="-me-2 grid size-11 place-items-center text-ink-2 hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-link"
          >
            <X aria-hidden="true" className="size-5" />
          </button>
        </div>

        <div
          data-filters-body
          className={cn(
            "min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 py-3",
            nodes && "md:grid md:grid-cols-2 md:gap-x-6",
          )}
        >
          <div className="flex flex-col gap-4">
            {query.shop && (
              <Section legend="Searching in" data-filter-section="scope">
                <CheckRow
                  name="shop"
                  value={query.shop}
                  checked
                  hint="Shop"
                  data-scope-level="shop"
                >
                  {shopName || query.shop}
                </CheckRow>
              </Section>
            )}

            <Section legend="Availability" data-filter-section="availability">
              <CheckRow name="in_stock" value={IN_STOCK_ON} checked={query.inStockOnly}>
                In stock
              </CheckRow>
              <input type="hidden" form={SEARCH_FORM_ID} name="in_stock" value={SHOW_ALL_STOCK} />
              <CheckRow
                name="stale"
                value={HIDE_STALE}
                checked={query.freshOnly}
                hint={`last ${STALE_AFTER_DAYS} days`}
              >
                Checked recently
              </CheckRow>
              <input type="hidden" form={SEARCH_FORM_ID} name="stale" value={SHOW_STALE} />
            </Section>

            <Section legend="Condition" data-filter-section="condition">
              {([ALL_CONDITIONS, ...CONDITIONS] as const).map((condition) => (
                <RadioRow
                  key={condition}
                  name="condition"
                  value={condition}
                  checked={query.condition === condition}
                  count={conditions?.[condition]}
                >
                  {condition === ALL_CONDITIONS ? "Any condition" : CONDITION_LABELS[condition]}
                </RadioRow>
              ))}
            </Section>

            <Section legend="Shops" data-filter-section="shops">
              <CheckRow name="min_suppliers" value="2" checked={Boolean(query.minSuppliers)}>
                Sold by 2+ shops
              </CheckRow>
            </Section>

            <Section legend="Price, EGP" data-filter-section="price">
              <div className="flex gap-2.5 px-0.5">
                <PriceField label="Min" name="min_price" placeholder="0" value={query.minPrice} />
                <PriceField label="Max" name="max_price" placeholder="Any" value={query.maxPrice} />
              </div>
            </Section>
          </div>

          {nodes ? (
            <div className="mt-4 md:mt-0">
              <PlaceTree nodes={nodes} picked={picked} total={wide ? facetTotal(wide) : null} />
            </div>
          ) : (
            // No taxonomy to draw the tree from: the place stays as it is.
            picked && <input type="hidden" form={SEARCH_FORM_ID} name={PLACE} value={picked} />
          )}
        </div>

        {query.sort && <input type="hidden" form={SEARCH_FORM_ID} name="sort" value={query.sort} />}
        {query.all && <input type="hidden" form={SEARCH_FORM_ID} name="all" value="1" />}

        <div className="border-t border-line px-4 pt-3 pb-[calc(0.75rem+env(safe-area-inset-bottom))] md:pb-3">
          <button
            type="submit"
            form={SEARCH_FORM_ID}
            data-filters-apply
            className="h-12 w-full rounded-control bg-action text-[15px] font-semibold text-action-ink hover:brightness-110 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-link md:h-11 md:text-sm"
          >
            Show results
          </button>
        </div>
      </FiltersPopover>
    </>
  );
}

function Section({
  legend,
  children,
  ...rest
}: {
  legend: string;
  children: React.ReactNode;
} & Record<`data-${string}`, string>) {
  return (
    <fieldset className="m-0 min-w-0 border-0 p-0" {...rest}>
      <legend className={cn(TREE_LABEL, "px-0.5 pt-1")}>{legend}</legend>
      <div className="flex flex-col gap-0.5">{children}</div>
    </fieldset>
  );
}

/**
 * One row: the whole row is the label, 44px on a phone (S4) as the browse
 * sheet's tinted buttons are, plain 36px rows from `md`.
 */
const ROW =
  "flex min-h-11 w-full cursor-pointer items-center gap-3 rounded-md bg-tint px-3 text-[15px] text-ink transition-colors duration-150 hover:bg-line md:min-h-9 md:bg-transparent md:px-2 md:text-sm md:hover:bg-ground";
const BOX =
  "size-[18px] shrink-0 accent-chip-on focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-link";
const HINT = "ms-auto shrink-0 ps-2 text-[13px] font-normal text-ink-2 md:text-xs md:text-ink-3";

function CheckRow({
  name,
  value,
  checked,
  hint,
  children,
  ...rest
}: {
  name: string;
  value: string;
  checked: boolean;
  hint?: string;
  children: React.ReactNode;
} & Record<`data-${string}`, string>) {
  return (
    <label className={ROW} {...rest}>
      <input
        type="checkbox"
        form={SEARCH_FORM_ID}
        name={name}
        value={value}
        defaultChecked={checked}
        className={BOX}
      />
      <span className="min-w-0 flex-1 leading-snug">{children}</span>
      {hint && <span className={HINT}>{hint}</span>}
    </label>
  );
}

/** One choice of a group where exactly one is picked, with how many products
 *  picking it would list. */
function RadioRow({
  name,
  value,
  checked,
  count,
  children,
}: {
  name: string;
  value: string;
  checked: boolean;
  count?: number;
  children: React.ReactNode;
}) {
  return (
    <label className={ROW}>
      <input
        type="radio"
        form={SEARCH_FORM_ID}
        name={name}
        value={value}
        defaultChecked={checked}
        className={BOX}
      />
      <span className="min-w-0 flex-1 leading-snug">{children}</span>
      {count !== undefined && <span className={cn(HINT, "tabular")}>{formatCount(count)}</span>}
    </label>
  );
}

function PriceField({
  label,
  name,
  placeholder,
  value,
}: {
  label: string;
  name: string;
  placeholder: string;
  value: number | undefined;
}) {
  return (
    <label className="flex min-w-0 flex-1 flex-col gap-1 text-[13px] text-ink-2 md:text-xs">
      {label}
      <input
        type="number"
        form={SEARCH_FORM_ID}
        name={name}
        min={0}
        step="any"
        inputMode="decimal"
        placeholder={placeholder}
        defaultValue={value}
        data-price
        // 16px on a phone keeps iOS from zooming in on focus.
        className="h-11 w-full min-w-0 rounded-md border border-line-strong bg-surface px-3 text-base text-ink placeholder:text-ink-3 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-link md:h-9 md:text-sm"
      />
    </label>
  );
}
