"use client";

import { Check, Search } from "lucide-react";
import { useState } from "react";

import { cn } from "@/lib/utils";

/** A scope the header's search starts in, and the visitor can drop. */
export type SearchScope = {
  /** The parameter it submits: `shop` or `domain`. */
  name: string;
  value: string;
  /** The chip's text: "This shop". */
  chip: string;
  /** The chip below 360px, where "This department" would leave the field
   *  "Search i…": "Shop". */
  chipShort: string;
  /** The checkbox's accessible name, the whole statement: "This shop only". */
  label: string;
  /** The field while the scope holds: "Search Shop A". */
  placeholder: string;
};

const ANYWHERE = "Part number or name";

/**
 * The header's field on a shop's or a department's pages: a plain GET form
 * like SearchField, with the scope as a toggle chip inside the field's own
 * border, at its end, rather than a checkbox beside it. Beside it, it took
 * half the row on a phone and cut the placeholder off.
 *
 * The chip is the chip bar's (components/chips.tsx): `chip-on` with a check
 * while the scope holds, outlined once dropped. It is a real checkbox under
 * the chip, so the scope is submitted, and drawn, with JavaScript or without;
 * unticked, the parameter is not submitted and the search is everywhere.
 *
 * The placeholder says where the search will look: "Search in Tools" while
 * the chip is on, "Part number or name" once it is off. That change is the one
 * part that needs JavaScript; without it the placeholder stays scoped.
 *
 * The checkbox covers the chip's width and the field's full height, border
 * included, so the tap target is 44px even though the chip is drawn at 32.
 */
export function ScopedSearchField({
  scope,
  defaultValue = "",
  className,
}: {
  scope: SearchScope;
  defaultValue?: string;
  className?: string;
}) {
  const [scoped, setScoped] = useState(true);
  return (
    <form action="/search" method="get" role="search" className={cn("flex", className)}>
      <div className="flex h-11 min-w-0 flex-1 items-center gap-2 rounded-control border border-line-strong bg-ground ps-3 pe-1.5 focus-within:border-ink-3">
        <label className="flex h-full min-w-0 flex-1 items-center gap-2">
          <Search aria-hidden="true" className="size-[18px] shrink-0 text-ink-2" />
          <span className="sr-only">{scoped ? scope.placeholder : "Search"}</span>
          <input
            type="search"
            name="q"
            dir="auto"
            defaultValue={defaultValue}
            placeholder={scoped ? scope.placeholder : ANYWHERE}
            // 16px keeps iOS from zooming the page when the field takes focus.
            // `truncate`: a long scope ("Search in Computer Hardware") ends in an
            // ellipsis on a phone, where the chip takes a third of the row.
            className="h-full min-w-0 flex-1 truncate bg-transparent text-base text-ink outline-none placeholder:text-ink-3"
          />
        </label>
        <label className="relative flex h-full shrink-0 cursor-pointer items-center">
          <input
            type="checkbox"
            name={scope.name}
            value={scope.value}
            defaultChecked
            onChange={(event) => setScoped(event.currentTarget.checked)}
            aria-label={scope.label}
            // Out over the field's 1px border, so the tap target is the full 44px.
            className="peer absolute inset-x-0 -inset-y-px m-0 cursor-pointer opacity-0"
          />
          <span
            aria-hidden="true"
            className={cn(
              "inline-flex h-8 items-center gap-1 rounded-full border px-2.5 text-[13px] font-medium whitespace-nowrap",
              "border-line-strong bg-surface text-ink-2",
              // Hover restyles the chip only while it is off: on, `text-ink` is the fill's own colour.
              "peer-[:hover:not(:checked)]:border-ink-3 peer-[:hover:not(:checked)]:text-ink",
              "peer-checked:border-chip-on peer-checked:bg-chip-on peer-checked:text-chip-on-ink",
              "peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-link",
              // The check shows only while ticked, with JavaScript or without.
              "[&>svg]:hidden peer-checked:[&>svg]:block",
            )}
          >
            <Check strokeWidth={2.5} className="size-3.5" />
            <span className="min-[360px]:hidden">{scope.chipShort}</span>
            <span className="hidden min-[360px]:inline">{scope.chip}</span>
          </span>
        </label>
      </div>
      <button type="submit" className="sr-only">
        Search
      </button>
    </form>
  );
}
