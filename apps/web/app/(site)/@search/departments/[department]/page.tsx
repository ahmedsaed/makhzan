import { HeaderSearchField } from "@/components/header-search-field";
import type { RawParams } from "@/lib/results-query";
import { carriedParams, searchScope } from "@/lib/search-scope";

import { categoryName, one } from "../../_scope";

/**
 * A department's page: scoped to the department, or to the category a
 * `?category=` narrows it to, as the page's own results are (only one inside
 * the department counts there, so only one counts here).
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
  const narrowed = one(raw.category);
  const category = narrowed?.startsWith(`${department}:`) ? narrowed : null;
  const scope = searchScope({
    domain: department,
    category,
    categoryName: await categoryName(category),
  });
  return <HeaderSearchField scope={scope} carry={carriedParams(raw)} />;
}

export const dynamic = "force-dynamic";
