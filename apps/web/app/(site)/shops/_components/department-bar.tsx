import { departmentColorClass } from "@/lib/department-colors";
import type { DepartmentShare } from "@/lib/shops";
import { cn } from "@/lib/utils";

// Every class departmentColorClass returns, written out here so Tailwind's
// scanner generates them: bg-dept-tools bg-dept-electronics
// bg-dept-computer-hardware bg-dept-electrical bg-dept-security bg-dept-safety
// bg-dept-chemicals bg-dept-other

/**
 * A shop's catalogue by department as one thin bar, each department in its own
 * colour (lib/department-colors.ts) with a 2px gap between segments. Decoration
 * only: `DepartmentLegend` or the words beside it name every segment, and that
 * is what a screen reader gets.
 */
export function DepartmentBar({ shares, className }: { shares: DepartmentShare[]; className?: string }) {
  return (
    <div aria-hidden="true" className={cn("flex h-2 gap-[2px] overflow-hidden rounded-full", className)}>
      {shares.map((share) => (
        <span
          key={share.domain ?? "other"}
          title={share.label}
          className={cn("min-w-1", departmentColorClass(share.domain))}
          style={{ width: `${share.percent}%` }}
        />
      ))}
    </div>
  );
}

/** The bar's key: a swatch and a name per segment, in the bar's order. */
export function DepartmentLegend({
  shares,
  className,
}: {
  shares: { domain: string | null; name: string }[];
  className?: string;
}) {
  return (
    <ul className={cn("flex flex-wrap gap-x-3 gap-y-1 text-[13px] text-ink-2", className)}>
      {shares.map((share) => (
        <li key={share.domain ?? "other"} className="flex items-center gap-1.5 whitespace-nowrap">
          <Swatch domain={share.domain} />
          {share.name}
        </li>
      ))}
    </ul>
  );
}

export function Swatch({ domain }: { domain: string | null }) {
  return (
    <span
      aria-hidden="true"
      className={cn("size-2 shrink-0 rounded-full", departmentColorClass(domain))}
    />
  );
}
