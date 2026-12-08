import { HeaderSearchField } from "@/components/header-search-field";
import type { RawParams } from "@/lib/results-query";
import { carriedParams, searchScope } from "@/lib/search-scope";

import { categoryName, one, shopName } from "../_scope";

/**
 * /search: the query in the field to edit rather than retype, and whatever the
 * results are narrowed to as the scope — a category picked in the rail or the
 * top categories included, which a new search once dropped.
 */
export default async function Search({ searchParams }: { searchParams: Promise<RawParams> }) {
  const raw = await searchParams;
  const shop = one(raw.shop) ?? null;
  const category = one(raw.category) ?? null;
  const [name, categoryLabel] = await Promise.all([shopName(shop), categoryName(category)]);
  const scope = searchScope({
    shop,
    shopName: name,
    domain: one(raw.domain),
    category,
    categoryName: categoryLabel,
  });
  return (
    <HeaderSearchField
      key={`${one(raw.q) ?? ""}|${JSON.stringify(scope?.params ?? {})}`}
      scope={scope}
      carry={carriedParams(raw)}
      q={one(raw.q) ?? ""}
    />
  );
}

export const dynamic = "force-dynamic";
