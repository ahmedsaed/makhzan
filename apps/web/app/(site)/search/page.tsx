import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { FiltersPanel, type PanelContext } from "@/components/filters-panel";
import { Link } from "@/components/link";
import { NotAnswering, Results } from "@/components/results";
import { Container } from "@/components/section";
import { categoryNameOf, fetchCategories, fetchSupplier, type Category } from "@/lib/api";
import { formatCount } from "@/lib/format";
import { pageMetadata } from "@/lib/metadata";
import { isStale } from "@/lib/shops";
import { routes } from "@/lib/routes";
import {
  PLACE,
  fetchResults,
  fromPlace,
  parseResultsQuery,
  resultsLinks,
  topCategories,
  type RawParams,
  type ResultsQuery,
} from "@/lib/results-query";
import { departmentLabel, departmentsFrom } from "@/lib/departments";
import { searchScope } from "@/lib/search-scope";

const PATHNAME = "/search";

export async function generateMetadata({
  searchParams,
}: {
  searchParams: Promise<RawParams>;
}): Promise<Metadata> {
  const { q } = parseResultsQuery(await searchParams);
  // A filtered result set is not a page worth indexing on its own; the
  // canonical browse surfaces are the department and category pages. No canonical
  // either: a query is not a page.
  return pageMetadata({ title: q || "Search", noindex: true });
}

/**
 * Results: top categories for the query, a toolbar (count, the hidden
 * out-of-stock and out-of-date counts, sort, list/grid), the results and
 * paging. Every filter, the category among them, is in the panel the header's
 * funnel opens (components/filters-panel.tsx).
 *
 * The URL is the only state (lib/results-query.ts has the contract), and
 * every control is a link or a GET form, so all of it works without
 * JavaScript.
 */
export default async function SearchPage({ searchParams }: { searchParams: Promise<RawParams> }) {
  const raw = await searchParams;
  // The panel's category picker, submitted without JavaScript: its address
  // becomes the contract's, so every link on the page works on it.
  if (raw[PLACE] !== undefined) redirect(withoutPlace(raw));
  const parsed = parseResultsQuery(raw);

  if (!parsed.q && !parsed.category && !parsed.domain && !parsed.shop && !parsed.all) {
    return <Landing />;
  }

  // Searching within one shop follows that shop's page: a stale shop's
  // products are shown by default rather than all hidden (C2b).
  const shop = parsed.shop ? await fetchSupplier(parsed.shop).catch(() => null) : null;
  const query =
    shop && isStale(shop.last_verified_at)
      ? parseResultsQuery(raw, { freshByDefault: false })
      : parsed;
  const [data, categories] = await Promise.all([
    fetchResults(query),
    fetchCategories().catch((): Category[] => []),
  ]);
  const { result } = data;

  const shopName = query.shop ? (shop?.name ?? query.shop) : undefined;
  const names = new Map(categories.map((c) => [c.ref, categoryNameOf(c)]));
  const scope = searchScope({
    shop: query.shop,
    shopName,
    domain: query.domain,
    category: query.category,
    categoryName: query.category ? names.get(query.category) : null,
  });
  const heading = <Heading query={query} raw={raw} scope={scope?.label} />;
  const panel: PanelContext = {
    taxonomy: categories.length ? categories : null,
    shopName,
    pill: scope?.label ?? (query.q ? `“${query.q}”` : "All products"),
  };

  if (!result) {
    // The panel still opens from the header, so a new search keeps the filters.
    return (
      <Container className="py-5">
        {heading}
        <NotAnswering className="mt-4" />
        <FiltersPanel query={query} context={panel} wide={data.wide} />
      </Container>
    );
  }

  const links = resultsLinks(PATHNAME, raw, query);
  const top = query.q && !query.category ? topCategories(result.facets?.category_ref) : [];

  return (
    <Container className="py-4 lg:py-5">
      {heading}

      {/* Says why the ordering changed, instead of leaving it mysterious. */}
      {result.identifier_query && (
        <p className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 rounded-control border border-line bg-surface px-3 py-2 text-[13px] text-ink-2">
          <span data-identifier className="font-mono font-medium text-ink">
            {result.query}
          </span>
          Looks like a part number — ranked by identifier match first.
        </p>
      )}

      <Results
        className="mt-3"
        pathname={PATHNAME}
        raw={raw}
        query={query}
        data={{ ...data, result }}
        panel={panel}
        shopName={shopName}
        top={
          top.length > 0 && (
            <section aria-labelledby="top-categories" className="flex flex-col gap-2">
              <h2 id="top-categories" className="font-sans text-[13px] font-semibold text-ink-2">
                Top categories for “{query.q}”
              </h2>
              <ul className="-mx-4 flex [scrollbar-width:none] gap-2 overflow-x-auto px-4 md:mx-0 md:flex-wrap md:px-0">
                {top.map(({ ref, count }) => (
                  <li key={ref} className="shrink-0">
                    <Link
                      href={links.category(ref)}
                      className="flex min-h-11 flex-col gap-0.5 rounded-control border border-line bg-surface px-3 py-2 text-ink hover:border-line-strong"
                    >
                      <span className="text-xs text-ink-3">{departmentLabel(ref.split(":")[0])} ›</span>
                      <span className="text-sm font-semibold">
                        {names.get(ref) ?? ref}{" "}
                        <span className="font-normal text-ink-3 tabular">{formatCount(count)}</span>
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          )
        }
      />
    </Container>
  );
}

/**
 * "Results for “esp32” in Resistors at Shop A"; with no query, "Everything in
 * Shop A", "Everything in Tools" or "Everything in Relays": the scope is the
 * header's (lib/search-scope.ts), the place picked and the shop. The shop is
 * removable.
 */
function Heading({
  query,
  raw,
  scope,
}: {
  query: ResultsQuery;
  raw: RawParams;
  scope?: string;
}) {
  const subject = query.q ? (
    <>Results for “{query.q}”</>
  ) : scope ? (
    <>Everything</>
  ) : query.all ? (
    <>All products</>
  ) : (
    <>Results</>
  );
  return (
    <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
      <h1 className="text-lg text-ink lg:text-xl">
        {subject}
        {scope && <> in {scope}</>}
      </h1>
      {query.shop && (
        <Link
          href={resultsLinks(PATHNAME, raw, query).clear("shop")}
          className="inline-flex min-h-11 items-center text-sm text-link underline-offset-2 hover:underline"
        >
          Search all shops
        </Link>
      )}
    </div>
  );
}

/** The search's address with the picker's `place` turned into `domain` or
 *  `category`, everything else as it came (repeats too: the contract reads the
 *  first of each), and `all=1` when nothing narrows it. */
function withoutPlace(raw: RawParams): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(raw)) {
    if (value === undefined || key === PLACE || key === "domain" || key === "category") continue;
    for (const one of Array.isArray(value) ? value : [value]) params.append(key, one);
  }
  const first = Array.isArray(raw[PLACE]) ? raw[PLACE][0] : raw[PLACE];
  const { domain, category } = fromPlace((first ?? "").trim());
  if (domain) params.set("domain", domain);
  if (category) params.set("category", category);
  // Sent from the panel, so not the landing page: with nothing narrowing it,
  // every product, as Show results gives with JavaScript.
  if (!["q", "shop", "domain", "category"].some((key) => params.get(key)?.trim())) {
    params.set("all", "1");
  }
  const query = params.toString();
  return query ? `/search?${query}` : "/search";
}

/** /search with nothing to search: a prompt and the biggest departments. */
async function Landing() {
  const departments = departmentsFrom(await fetchCategories().catch((): Category[] => [])).slice(0, 8);
  return (
    <Container className="py-8">
      <h1 className="text-xl text-ink">Search the catalogue</h1>
      <p className="mt-1 text-sm text-ink-2">
        Type a part number or a name in the search field above, or start from a department.
      </p>
      {departments.length > 0 && (
        <ul className="mt-5 flex flex-wrap gap-2">
          {departments.map((department) => (
            <li key={department.domain}>
              <Link
                href={routes.department(department.domain)}
                className="inline-flex h-11 items-center gap-1.5 rounded-control border border-line bg-surface px-3 text-sm text-ink hover:border-line-strong"
              >
                {department.label}
                <span className="text-ink-3 tabular">{formatCount(department.count)}</span>
              </Link>
            </li>
          ))}
          <li>
            <Link
              href={routes.departments()}
              className="inline-flex h-11 items-center px-3 text-sm text-link underline-offset-2 hover:underline"
            >
              All departments
            </Link>
          </li>
        </ul>
      )}
    </Container>
  );
}

/**
 * Rendered per request, not at build time. The catalogue lives in an API this
 * build has no access to. SSR still gives crawlers complete HTML.
 */
export const dynamic = "force-dynamic";
