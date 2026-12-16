/**
 * A product's condition (makhzan_schemas/condition.py): new, used,
 * refurbished or open box. A product's offers share one, since the regroup
 * never puts two conditions in one product, so a used price never reads as a
 * new product's lowest (docs/decisions/0007-listing-condition.md).
 *
 * Results show every condition unless the URL names some (`condition`,
 * lib/results-query.ts; the owner's decision, 2026-12-16); anything not new carries a badge wherever it is
 * shown (components/condition-badge.tsx). English only, as the interface is
 * (docs/DESIGN.md, C4).
 */
import type { Condition } from "@/lib/api";

export const CONDITIONS: readonly Condition[] = ["new", "used", "refurbished", "open_box"];

/** What the API's `condition` is for every one of them. */
export const ALL_CONDITIONS = "all";

export const CONDITION_LABELS: Record<Condition, string> = {
  new: "New",
  used: "Used",
  refurbished: "Refurbished",
  open_box: "Open box",
};

/** A shape's condition, an API older than the field meaning new. */
export function conditionOf(item: { condition?: Condition | null }): Condition {
  return item.condition ?? "new";
}

/** The badge's text, or null for new, which goes unsaid. */
export function conditionBadge(item: { condition?: Condition | null }): string | null {
  const condition = conditionOf(item);
  return condition === "new" ? null : CONDITION_LABELS[condition];
}

/**
 * A URL's `condition`, read: the ones it names, in CONDITIONS' order, or every
 * one when it names none. `new,used` is the address the site writes; repeated
 * values (`condition=new&condition=used`) are what the filters panel's boxes
 * send without JavaScript.
 */
export function parseConditions(value: string | string[] | undefined): readonly Condition[] {
  const named = new Set([value ?? []].flat().flatMap((one) => one.trim().toLowerCase().split(",")));
  const picked = named.has(ALL_CONDITIONS) ? [] : CONDITIONS.filter((c) => named.has(c));
  return picked.length > 0 ? picked : CONDITIONS;
}

/** Whether nothing is left out: the default, which a URL leaves unsaid. */
export function everyCondition(conditions: readonly Condition[]): boolean {
  return conditions.length === CONDITIONS.length;
}

/** `condition` as the API and a URL write it: "new,used", or "all". */
export function conditionParam(conditions: readonly Condition[]): string {
  return everyCondition(conditions) ? ALL_CONDITIONS : conditions.join(",");
}
