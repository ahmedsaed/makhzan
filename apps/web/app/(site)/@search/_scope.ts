import { categoryNameOf, fetchCategories, fetchSupplier } from "@/lib/api";

/**
 * The names a scope chip needs, from the same cached requests the page itself
 * makes, so the slot costs no extra call. A name that cannot be fetched is
 * null: the chip then falls back to the slug (lib/search-scope.ts) rather
 * than the header failing with the page.
 */
export async function categoryName(ref: string | null | undefined): Promise<string | null> {
  if (!ref?.includes(":")) return null;
  const categories = await fetchCategories(ref.split(":")[0]).catch(() => null);
  const found = categories?.find((c) => c.ref === ref);
  return found ? categoryNameOf(found) : null;
}

export async function shopName(slug: string | null | undefined): Promise<string | null> {
  if (!slug) return null;
  const supplier = await fetchSupplier(slug).catch(() => null);
  return supplier?.name ?? null;
}

export function one(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}
