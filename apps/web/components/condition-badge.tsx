import { conditionBadge } from "@/lib/condition";
import type { Condition } from "@/lib/api";
import { cn } from "@/lib/utils";

/**
 * "Used", "Refurbished" or "Open box" on a result, a product's title and an
 * offer's row: never on new, which goes unsaid. A neutral pill (the "Fits"
 * and AI pills' `line-strong` outline on `surface`, never the `badge`
 * colours, which mean "N shops"), in `ink` so it reads before the price.
 */
export function ConditionBadge({
  item,
  className,
}: {
  item: { condition?: Condition | null };
  className?: string;
}) {
  const label = conditionBadge(item);
  if (!label) return null;
  return (
    <span
      data-condition={item.condition}
      className={cn(
        "inline-flex h-5 shrink-0 items-center self-start rounded-full border border-line-strong bg-surface px-2 text-[11px] leading-none font-semibold text-ink",
        className,
      )}
    >
      {label}
    </span>
  );
}
