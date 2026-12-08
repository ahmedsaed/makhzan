import { ChevronLeft } from "lucide-react";

import { Breadcrumb, type Crumb } from "@/components/breadcrumb";
import { BrowseTree } from "@/components/browse-tree";
import { FiltersPanel, type PanelContext } from "@/components/filters-panel";
import { Link } from "@/components/link";
import { NotAnswering, Results } from "@/components/results";
import { TREE_LABEL, TREE_PANEL } from "@/components/tree-rows";
import { Container } from "@/components/section";
import { categoryNameOf, fetchCategories, type Category } from "@/lib/api";
import { formatCount } from "@/lib/format";
import { breadcrumbJsonLd } from "@/lib/metadata";
import { facetCounter } from "@/lib/place-tree";
import { jsonLdText } from "@/lib/product";
import { routes } from "@/lib/routes";
import {
  fetchResults,
  flatParams,
  parseResultsQuery,
  type RawParams,
  type ResultsQuery,
} from "@/lib/results-query";
import { departmentLabel, departmentTree, narrowedCategory, totalOf } from "@/lib/departments";

export type { RawParams };

/**
 * A department, one of its groups, or one of its categories: one template,
 * narrowed (layout B, the owner's choice of 18 November 2026).
 *
 * From `md` the department's tree is a sticky sidebar on the left
 * (components/browse-tree.tsx) and the main column holds the way back (or the
 * breadcrumb), the name with its count, and the products straight away, so no
 * page here is a dead-end list of links. Search is the header's, scoped to the
 * department (components/header-search-field.tsx), and so are the filters,
 * with the category tree every listing page has (components/place-tree.tsx).
 * On a phone there is no category row and no sidebar: the floating
 * "{place} · Filters" pill opens the filters panel, tree and all
 * (components/filters-pill.tsx).
 *
 * The results are the search page's (components/results.tsx), on the same
 * URL contract (lib/results-query.ts), with the department, and on a group or
 * category page the category, fixed by the path; the words (`q`) and every
 * filter are read as on /search, and the sidebar's links carry them. `?category=`
 * may narrow further, but only to something inside the page's own category;
 * anything else is ignored rather than allowed to show another department's
 * products under this one's name.
 *
 * Every count here (the heading's, the sidebar's, the panel's) is a facet of
 * the page's own search run in every department, so they agree with each other
 * and with the toolbar: what the place lists with the filters in force.
 *
 * `categories` is null when the taxonomy could not be fetched: the page then
 * says so instead of failing.
 */
export async function DepartmentBrowse({
  department,
  categories,
  selected = null,
  params,
}: {
  department: string;
  /** The department's whole slice of the taxonomy, or null if it is unavailable. */
  categories: Category[] | null;
  /** The category the page is narrowed to; null on the department's own page. */
  selected?: Category | null;
  params: RawParams;
}) {
  const label = departmentLabel(department);
  // Every department, for the panel's tree; this department's slice will do.
  const taxonomy = await fetchCategories()
    .catch(() => null)
    .then((all) => (all?.length ? all : categories));
  if (!categories) {
    const query = {
      ...parseResultsQuery(params),
      domain: department,
      shop: undefined,
      category: selected?.ref,
    };
    const place = selected?.ref ?? department;
    return (
      <Container className="py-3.5">
        <PageHeading heading={label} />
        <NotAnswering title="The catalogue is not answering" className="mt-3" />
        {/* The header's funnel still opens it, so a new search keeps the department. */}
        <FiltersPanel
          query={query}
          context={{ taxonomy, own: { place }, pill: label }}
        />
      </Container>
    );
  }

  const tree = departmentTree(categories, selected?.ref ?? null);
  const pathname = selected ? routes.category(selected.ref) : routes.department(department);
  const query = scopedQuery(params, department, categories, selected);
  const data = await fetchResults(query);
  const counts = data.wide ? facetCounter(data.wide.facets, categories) : undefined;

  const heading = selected ? categoryNameOf(selected) : label;
  // What the place lists with the filters in force: the sidebar's and the
  // panel's count for it, and the toolbar's. The taxonomy's total (in and out
  // of stock) only when the search failed.
  const count =
    (selected ? counts?.ref(selected.ref) : counts?.department(department)) ??
    (selected
      ? totalOf(selected.ref, categories)
      : categories.reduce((sum, category) => sum + category.count, 0));
  const crumbs: Crumb[] = [
    { label: "Departments", href: routes.departments() },
    { label, href: routes.department(department) },
  ];
  if (tree.group && tree.group.ref !== selected?.ref) {
    crumbs.push({ label: categoryNameOf(tree.group), href: routes.category(tree.group.ref) });
  }
  if (selected) crumbs.push({ label: categoryNameOf(selected) });
  // The words and filters in force, which the sidebar's links carry; not the
  // place (each link is one) or the page.
  const keep = flatParams(params, ["category", "domain", "shop", "place", "offset", "all"]);
  const panel: PanelContext = {
    taxonomy,
    own: { place: selected?.ref ?? department },
    pill: heading,
  };

  return (
    <>
      {/* Departments › department › group › category, for search results. */}
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: jsonLdText(breadcrumbJsonLd(crumbs)) }}
      />
      <Container className="pt-1 pb-3.5 md:grid md:grid-cols-[15rem_minmax(0,1fr)] md:gap-x-6 md:pt-4 lg:grid-cols-[17.5rem_minmax(0,1fr)] lg:gap-x-8">
        {/* The sidebar, from `md`. On a phone the pill opens the filters
            panel, whose tree is the same choice. */}
        <aside className="hidden md:block">
          <div className="md:sticky md:top-4 md:max-h-[calc(100svh-2rem)] md:overflow-y-auto md:overscroll-contain md:pb-4">
            <p className={TREE_LABEL}>Browse {label}</p>
            <div className={TREE_PANEL}>
              <BrowseTree
                department={department}
                categories={categories}
                selected={selected?.ref ?? null}
                counts={counts}
                keep={keep}
              />
            </div>
          </div>
        </aside>

        <div data-browse-main className="min-w-0">
          <PageHeading
            heading={heading}
            count={count}
            q={query.q}
            crumbs={selected ? crumbs : undefined}
          />
          {data.result ? (
            <Results
              pathname={pathname}
              raw={params}
              query={query}
              data={{ ...data, result: data.result }}
              panel={panel}
              locked={
                selected && query.category === selected.ref ? ["domain", "category"] : ["domain"]
              }
              className="mt-3"
            />
          ) : (
            <>
              <NotAnswering className="mt-3" />
              <FiltersPanel query={query} context={panel} />
            </>
          )}
        </div>
      </Container>
    </>
  );
}

/**
 * The search page's query, with the department fixed and the category held inside
 * the page's own. A `?category=` from another department, or from outside this
 * category, is dropped; so are `domain` and `shop`, which the page decides.
 */
function scopedQuery(
  params: RawParams,
  department: string,
  categories: Category[],
  selected: Category | null,
): ResultsQuery {
  const query = parseResultsQuery(params);
  const category = narrowedCategory(categories, selected?.ref ?? null, query.category);
  return { ...query, domain: department, shop: undefined, category };
}

/** Back link or breadcrumb, the name and its count (with the words searched
 *  for, when there are some: "12 products matching “relay”"). */
function PageHeading({
  heading,
  count,
  q,
  crumbs,
}: {
  heading: string;
  count?: number;
  q?: string;
  crumbs?: Crumb[];
}) {
  return (
    <header className="flex flex-col gap-2.5">
      {crumbs ? (
        <Breadcrumb items={crumbs} className="flex min-h-11 items-center" />
      ) : (
        <Link
          href={routes.departments()}
          className="inline-flex h-11 items-center gap-1 self-start text-sm text-ink-2 hover:text-ink"
        >
          <ChevronLeft aria-hidden="true" className="size-4" />
          All departments
        </Link>
      )}
      <div className="flex min-w-0 items-baseline justify-between gap-3 lg:justify-start">
        <h1 className="text-[26px] leading-tight">{heading}</h1>
        {count !== undefined && (
          <span data-catalogue-count className="min-w-0 text-[13px] text-ink-3 tabular">
            {formatCount(count)} {count === 1 ? "product" : "products"}
            {q && <> matching “{q}”</>}
          </span>
        )}
      </div>
    </header>
  );
}
