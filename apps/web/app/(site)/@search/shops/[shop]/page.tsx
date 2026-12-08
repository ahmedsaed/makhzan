import { HeaderSearchField } from "@/components/header-search-field";
import { filtersInForce } from "@/lib/filters";
import { parseResultsQuery, type RawParams } from "@/lib/results-query";
import { searchScope } from "@/lib/search-scope";

import { categoryName, shopFacts } from "../../_scope";

/** A shop's page: scoped to the shop, and to the category it is narrowed to. */
export default async function Search({
  params,
  searchParams,
}: {
  params: Promise<{ shop: string }>;
  searchParams: Promise<RawParams>;
}) {
  const { shop: encoded } = await params;
  const shop = decodeURIComponent(encoded);
  const raw = await searchParams;
  const [facts, categoryLabel] = await Promise.all([
    shopFacts(shop),
    categoryName(parseResultsQuery(raw).category),
  ]);
  // As the page reads it: the path decides the shop.
  const query = { ...parseResultsQuery(raw, { freshByDefault: facts.freshByDefault }), shop };
  const scope = searchScope({
    shop,
    shopName: facts.name,
    domain: query.domain,
    category: query.category,
    categoryName: categoryLabel,
  });
  return <HeaderSearchField scopeLabel={scope?.label} filters={filtersInForce(query)} />;
}

export const dynamic = "force-dynamic";
