import type { Category } from "@/lib/api";
import { leavesOf, departmentsFrom, type Department } from "@/lib/departments";

/**
 * What the home page shows a visitor who has not searched yet, worked out from
 * the API's own payloads so it is tested rather than read off markup.
 */

/**
 * Example searches under the home field: one per kind of buyer, spread across
 * the big departments so the row itself says what is in the catalogue.
 *
 * Hand-picked, not "popular": makhzan records no searches, so it has no
 * popularity to report. Each was checked against the live catalogue
 * (November 2026, in-stock results): ESP32 109, Arduino 427, relay module 340,
 * multimeter 180, digital caliper 489, drill bit 532, O-ring 3,056, oil seal
 * 1,065, contactor 1,010, PLA filament 87. Swap one out when it stops
 * returning a page of results.
 */
export const EXAMPLE_SEARCHES = [
  "ESP32",
  "Arduino",
  "relay module",
  "multimeter",
  "digital caliper",
  "drill bit",
  "O-ring",
  "oil seal",
  "contactor",
  "PLA filament",
] as const;

/** `/search?q=…` for an example: the same URL the field would submit. */
export function exampleHref(query: string): string {
  return `/search?${new URLSearchParams({ q: query })}`;
}

export type CategoryLink = { ref: string; name: string; count: number };

/** A department on the home page: its size and its biggest categories as links. */
export type DepartmentCard = Department & { categories: CategoryLink[] };

/**
 * Departments largest first, each with its biggest leaf categories. Leaves, because
 * they hold the products and name concrete things ("O-Rings", not "Seals &
 * Gaskets"); "Other …" buckets are skipped, as they are on every department list,
 * because they are the one thing a name cannot describe.
 */
export function departmentCards(categories: Category[], perDepartment = 4): DepartmentCard[] {
  return departmentsFrom(categories)
    .filter((department) => department.count > 0)
    .map((department) => ({
      ...department,
      categories: leavesOf(categories.filter((category) => category.domain === department.domain))
        .filter((category) => category.count > 0 && !/^other\b/i.test(category.name_en))
        .sort((a, b) => b.count - a.count)
        .slice(0, perDepartment)
        .map((category) => ({
          ref: category.ref,
          name: category.name_en,
          count: category.count,
        })),
    }));
}

/** Cards in a homepage product row: one row of six on desktop. */
export const ROW_SIZE = 6;
/** A row with fewer cards than this is left out rather than shown half empty. */
export const ROW_MIN = 4;

/**
 * Each row's cards, top to bottom, so that no product appears twice on the
 * page: a row skips what the rows above it show, then takes the first
 * `ROW_SIZE`. A row left with fewer than `ROW_MIN` comes back empty (the page
 * leaves it out) and claims nothing, so the rows below may use its products.
 * Rows marked `always` are kept however few they hold ("Sold by several
 * shops", as before these rows existed). The API has already capped each
 * row at two products per shop; dropping products keeps that true.
 */
export function pageRows<T extends { id: string }>(rows: { hits: T[]; always?: boolean }[]): T[][] {
  const shown = new Set<string>();
  return rows.map(({ hits, always }) => {
    const row = hits.filter((hit) => !shown.has(hit.id)).slice(0, ROW_SIZE);
    if (row.length < (always ? 1 : ROW_MIN)) return [];
    for (const hit of row) shown.add(hit.id);
    return row;
  });
}
