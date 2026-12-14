/**
 * A product's condition (makhzan_schemas/condition.py): new, used,
 * refurbished or open box. A product's offers share one, since the regroup
 * never puts two conditions in one product, so a used price never reads as a
 * new product's lowest (docs/decisions/0007-listing-condition.md).
 *
 * Results show new products unless the URL asks for others (`condition`,
 * lib/results-query.ts); anything not new carries a badge wherever it is
 * shown (components/condition-badge.tsx). English only, as the interface is
 * (docs/DESIGN.md, C4).
 */
import type { Condition } from "@/lib/api";

export const CONDITIONS: readonly Condition[] = ["new", "used", "refurbished", "open_box"];

/** `condition` set to show every condition. */
export const ALL_CONDITIONS = "all";

/** What a results URL's `condition` can ask for. */
export type ConditionFilter = Condition | typeof ALL_CONDITIONS;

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

/** A URL's `condition`, read: new unless it names another condition or all. */
export function parseCondition(value: string | undefined): ConditionFilter {
  const lowered = value?.toLowerCase();
  if (lowered === ALL_CONDITIONS) return ALL_CONDITIONS;
  return CONDITIONS.find((c) => c === lowered) ?? "new";
}
