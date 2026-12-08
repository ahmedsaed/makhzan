import { HeaderSearchField } from "@/components/header-search-field";
import { joinRef } from "@/lib/routes";
import type { RawParams } from "@/lib/results-query";
import { carriedParams, searchScope } from "@/lib/search-scope";

import { categoryName } from "../../../_scope";

/** A group's or a category's page: scoped to it, and so to its department. */
export default async function Search({
  params,
  searchParams,
}: {
  params: Promise<{ department: string; category: string }>;
  searchParams: Promise<RawParams>;
}) {
  const { department, category: slug } = await params;
  const category = joinRef(department, slug);
  const scope = searchScope({
    domain: department,
    category,
    categoryName: await categoryName(category),
  });
  return <HeaderSearchField scope={scope} carry={carriedParams(await searchParams)} />;
}

export const dynamic = "force-dynamic";
