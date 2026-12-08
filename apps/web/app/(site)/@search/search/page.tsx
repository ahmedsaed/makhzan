import { HeaderSearchField } from "@/components/header-search-field";
import { filtersInForce } from "@/lib/filters";
import { parseResultsQuery, type RawParams } from "@/lib/results-query";
import { searchScope } from "@/lib/search-scope";

import { categoryName, shopFacts } from "../_scope";

/**
 * /search: the query in the field to edit rather than retype, the placeholder
 * naming whatever the results are narrowed to (a category picked in the panel
 * or the top categories included), and the funnel with its count. The search
 * landing page lists nothing, so it has no filters panel and no funnel.
 */
export default async function Search({ searchParams }: { searchParams: Promise<RawParams> }) {
  const raw = await searchParams;
  const parsed = parseResultsQuery(raw);
  const landing =
    !parsed.q && !parsed.category && !parsed.domain && !parsed.shop && !parsed.all;
  const [shop, categoryLabel] = await Promise.all([
    shopFacts(parsed.shop),
    categoryName(parsed.category),
  ]);
  // As the page reads it: a stale shop's search shows stale products by default.
  const query = parseResultsQuery(raw, { freshByDefault: shop.freshByDefault });
  const scope = searchScope({
    shop: query.shop,
    shopName: shop.name,
    domain: query.domain,
    category: query.category,
    categoryName: categoryLabel,
  });
  return (
    <HeaderSearchField
      key={`${query.q}|${JSON.stringify(scope?.params ?? {})}`}
      scopeLabel={scope?.label}
      filters={landing ? null : filtersInForce(query)}
      q={query.q}
    />
  );
}

export const dynamic = "force-dynamic";
