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
 * only: the words beside it name the departments, and that is what a screen
 * reader gets; each segment's title names it on hover.
 */
export function DepartmentBar({
  shares,
  className,
}: {
  shares: DepartmentShare[];
  className?: string;
}) {
  return (
    <div
      aria-hidden="true"
      className={cn("flex h-2 gap-[2px] overflow-hidden rounded-full", className)}
    >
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

export function Swatch({ domain }: { domain: string | null }) {
  return (
    <span
      aria-hidden="true"
      className={cn("size-2 shrink-0 rounded-full", departmentColorClass(domain))}
    />
  );
}
