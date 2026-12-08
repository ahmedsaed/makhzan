import { categoryNameOf, fetchCategories, fetchSupplier, type Category } from "@/lib/api";
import { isStale } from "@/lib/shops";

/**
 * What the header's field needs from the page's data — the names for its
 * placeholder, and whether a shop's page shows stale products by default, for
 * the filters badge — from the same cached requests the page itself makes, so
 * the slot costs no extra call. Anything that cannot be fetched is null: the
 * placeholder then falls back to the slug (lib/search-scope.ts) rather than
 * the header failing with the page.
 */
export async function departmentCategories(department: string): Promise<Category[] | null> {
  return fetchCategories(department).catch(() => null);
}

export async function categoryName(ref: string | null | undefined): Promise<string | null> {
  if (!ref?.includes(":")) return null;
  const categories = await departmentCategories(ref.split(":")[0]);
  const found = categories?.find((c) => c.ref === ref);
  return found ? categoryNameOf(found) : null;
}

/** A shop's name, and whether its own data is stale (its page then shows stale
 *  products by default: lib/results-query.ts, `freshByDefault`). */
export async function shopFacts(
  slug: string | null | undefined,
): Promise<{ name: string | null; freshByDefault: boolean }> {
  if (!slug) return { name: null, freshByDefault: true };
  const supplier = await fetchSupplier(slug).catch(() => null);
  return {
    name: supplier?.name ?? null,
    freshByDefault: !(supplier && isStale(supplier.last_verified_at)),
  };
}

export function one(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}
