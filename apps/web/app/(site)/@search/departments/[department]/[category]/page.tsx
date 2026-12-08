import { HeaderSearchField } from "@/components/header-search-field";
import { categoryNameOf } from "@/lib/api";
import { narrowedCategory } from "@/lib/departments";
import { filtersInForce } from "@/lib/filters";
import { joinRef } from "@/lib/routes";
import { parseResultsQuery, type RawParams } from "@/lib/results-query";
import { searchScope } from "@/lib/search-scope";

import { departmentCategories } from "../../../_scope";

/**
 * A group's or a category's page: scoped to it (or to a category inside it a
 * `?category=` narrows it to), and so to its department. The page's own place
 * is not counted on the badge; the words it lists are in the field.
 */
export default async function Search({
  params,
  searchParams,
}: {
  params: Promise<{ department: string; category: string }>;
  searchParams: Promise<RawParams>;
}) {
  const { department, category: slug } = await params;
  const own = joinRef(department, slug);
  const categories = await departmentCategories(department);
  const parsed = parseResultsQuery(await searchParams);
  const category = categories ? narrowedCategory(categories, own, parsed.category) : own;
  const found = categories?.find((c) => c.ref === category);
  const query = { ...parsed, domain: department, shop: undefined, category };
  const scope = searchScope({
    domain: department,
    category,
    categoryName: found ? categoryNameOf(found) : null,
  });
  return (
    <HeaderSearchField
      key={`${parsed.q}|${category}`}
      scopeLabel={scope?.label}
      filters={filtersInForce(query, { place: own })}
      q={parsed.q}
    />
  );
}

export const dynamic = "force-dynamic";
