import { X } from "lucide-react";

import { CategoryIcon, hasCategoryIcons } from "@/components/category-icons";
import { DepartmentIcon } from "@/components/department-icon";
import { FiltersPopover } from "@/components/filters-popover";
import { TREE_CHILDREN, TREE_LABEL } from "@/components/tree-rows";
import { departmentLabel } from "@/lib/departments";
import { FILTERS_ID, IN_STOCK_ON, SEARCH_FORM_ID, type ScopeLevel } from "@/lib/filters";
import { formatCount } from "@/lib/format";
import { STALE_AFTER_DAYS } from "@/lib/freshness";
import { HIDE_STALE, SHOW_ALL_STOCK, SHOW_STALE, type ResultsQuery } from "@/lib/results-query";
import { cn } from "@/lib/utils";

export type CategoryGroup = {
  domain: string;
  categories: { ref: string; count: number }[];
};

/** The Category list: search's and a shop's, from the results' facets. */
export type CategoryChoice = {
  groups: CategoryGroup[];
  /** The category in force, if any. */
  picked?: string;
  /** The count beside "Any category". */
  anyCount: number;
  /** `ref` → display name, from GET /categories. */
  names: Map<string, string>;
};

const TITLE_ID = "filters-title";

/**
 * Every filter in one panel (the owner's decision, December 2026), opened by
 * the funnel button at the end of the header's search field: "Searching in"
 * (a checkbox per level the page is narrowed to, unticking widens),
 * Availability (In stock, Checked recently), Shops (2+ shops), Price, and on
 * search and a shop's page the Category list the results' facets offer. One
 * "Show results" applies all of it.
 *
 * Rendered by the page, which has the data (names, facet counts, its own
 * defaults); the button lives in the header. Two native features join them,
 * so all of it works with JavaScript off: the panel is a popover the button
 * opens (`popovertarget`), and every control here belongs to the header's
 * form (`form="site-search"`), so Show results, or Enter in the field, submits
 * the search words and the filters together as one GET to /search. The same
 * controls in their current state are what a new search keeps.
 *
 * Default-on toggles submit both ways: a ticked checkbox sends its value
 * before an always-present hidden "everything" value of the same name, and
 * the URL contract reads the first, so an unticked box (which sends nothing)
 * still says "everything". With JavaScript the header rewrites the URL to its
 * shortest form (lib/filters.ts, `normalizeSearch`).
 */
export function FiltersPanel({
  query,
  levels,
  categories,
}: {
  query: ResultsQuery;
  levels: ScopeLevel[];
  categories?: CategoryChoice | null;
}) {
  return (
    <FiltersPopover
      // A new page's state, never the last one's: after a navigation inside
      // the app React would otherwise keep the boxes as the visitor left them.
      key={JSON.stringify([query, levels.map((l) => l.value), categories?.picked])}
      labelledBy={TITLE_ID}
      freshByDefault={query.freshByDefault}
    >
      <div className="flex items-center justify-between border-b border-line px-4 pt-2 md:pt-0">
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
        className={cn(
          "min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 py-3",
          categories && "md:grid md:grid-cols-2 md:gap-x-6",
        )}
      >
        <div className="flex flex-col gap-4">
          {levels.length > 0 && (
            <Section legend="Searching in" data-filter-section="scope">
              {levels.map((level) => (
                <CheckRow
                  key={level.name}
                  name={level.name}
                  value={level.value}
                  checked
                  hint={level.kind}
                  data-scope-level={level.name}
                >
                  {level.label}
                </CheckRow>
              ))}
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

        {categories && <CategoryList {...categories} />}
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

/**
 * The Category list the search rail used to hold: "Any category", then each
 * department as a small heading with its categories under it, each with its
 * icon and the count of results it would give. A radio group, so one is
 * picked and Show results applies it with the rest.
 */
function CategoryList({ groups, picked, anyCount, names }: CategoryChoice) {
  const radio = (ref: string, label: React.ReactNode, count: number, icon?: React.ReactNode) => (
    <label className={ROW} data-filter-category={ref}>
      <input
        type="radio"
        form={SEARCH_FORM_ID}
        name="category"
        value={ref}
        defaultChecked={(picked ?? "") === ref}
        className={BOX}
      />
      {icon}
      <span className="min-w-0 flex-1 leading-snug">{label}</span>
      <span className={cn(HINT, "tabular")}>{formatCount(count)}</span>
    </label>
  );
  return (
    <div className="mt-4 md:mt-0">
      <Section legend="Category" data-filter-section="category">
        {radio("", "Any category", anyCount)}
        <ul role="list" className="flex flex-col gap-0.5">
          {groups.map((group) => {
            const drawn = hasCategoryIcons(group.domain);
            return (
              <li key={group.domain}>
                <p className="flex items-center gap-2.5 px-2 pt-2.5 pb-1 text-[13px] font-semibold text-ink-2 md:text-xs">
                  <DepartmentIcon domain={group.domain} className="size-4 shrink-0 text-ink-3" />
                  {departmentLabel(group.domain)}
                </p>
                <ul role="list" className={TREE_CHILDREN}>
                  {group.categories.map((category) => (
                    <li key={category.ref}>
                      {radio(
                        category.ref,
                        names.get(category.ref) ?? category.ref,
                        category.count,
                        drawn ? (
                          <CategoryIcon
                            iconRef={category.ref}
                            className="size-4 shrink-0 text-ink-2"
                          />
                        ) : undefined,
                      )}
                    </li>
                  ))}
                </ul>
              </li>
            );
          })}
        </ul>
      </Section>
    </div>
  );
}
