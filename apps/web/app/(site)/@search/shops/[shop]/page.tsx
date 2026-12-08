import { HeaderSearchField } from "@/components/header-search-field";
import type { RawParams } from "@/lib/results-query";
import { carriedParams, searchScope } from "@/lib/search-scope";

import { categoryName, one, shopName } from "../../_scope";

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
  const category = one(raw.category) ?? null;
  const [name, categoryLabel] = await Promise.all([shopName(shop), categoryName(category)]);
  const scope = searchScope({
    shop,
    shopName: name,
    domain: one(raw.domain),
    category,
    categoryName: categoryLabel,
  });
  return <HeaderSearchField scope={scope} carry={carriedParams(raw)} />;
}

export const dynamic = "force-dynamic";
