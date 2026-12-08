import { HeaderSearchField } from "@/components/header-search-field";
import { categoryNameOf } from "@/lib/api";
import { narrowedCategory } from "@/lib/departments";
import { filtersInForce } from "@/lib/filters";
import { parseResultsQuery, type RawParams } from "@/lib/results-query";
import { searchScope } from "@/lib/search-scope";

import { departmentCategories } from "../../_scope";

/**
 * A department's page: scoped to the department, or to the category a
 * `?category=` narrows it to, by the page's own rule (lib/departments.ts,
 * `narrowedCategory`), so the placeholder and the badge say what the results do.
 * The department itself is where the visitor is, so the badge does not count
 * it (lib/filters.ts, `filtersInForce`); the words the page lists are in the
 * field, to edit.
 */
export default async function Search({
  params,
  searchParams,
}: {
  params: Promise<{ department: string }>;
  searchParams: Promise<RawParams>;
}) {
  const { department } = await params;
  const raw = await searchParams;
  const categories = await departmentCategories(department);
  const parsed = parseResultsQuery(raw);
  const category = categories ? narrowedCategory(categories, null, parsed.category) : undefined;
  const found = categories?.find((c) => c.ref === category);
  const query = { ...parsed, domain: department, shop: undefined, category };
  const scope = searchScope({
    domain: department,
    category,
    categoryName: found ? categoryNameOf(found) : null,
  });
  return (
    <HeaderSearchField
      key={`${parsed.q}|${category ?? department}`}
      scopeLabel={scope?.label}
      filters={filtersInForce(query, { place: department })}
      q={parsed.q}
    />
  );
}

export const dynamic = "force-dynamic";
