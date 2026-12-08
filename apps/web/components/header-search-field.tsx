"use client";

import { Search, X } from "lucide-react";
import { useRef, useState, useSyncExternalStore } from "react";

import type { SearchScope } from "@/lib/search-scope";
import { cn } from "@/lib/utils";

const ANYWHERE = "Part number or name";

/**
 * The header's search field: a plain GET form to /search, rendered on the
 * server by the `@search` slot (app/(site)/@search) with what the page knows,
 * so the scope and the standing filters are in the HTML and hold with
 * JavaScript off. lib/search-scope.ts says what is kept and why.
 *
 * `scope` is shown as a chip naming it ("Resistors", "Resistors at Shop A"),
 * in `chip-on` like an active filter chip, outside the field: beside it from
 * `sm`, and on a phone on its own line under it, so the field keeps the full
 * width. Its ✕ drops the scope: the search is then everywhere, with the
 * standing filters still kept, and the chip is gone. There is no way back to
 * the scope short of the page itself, which is what a visitor leaving the
 * scope asked for. The ✕ needs JavaScript, so it is drawn only once it works;
 * without it the chip only names the scope.
 *
 * The placeholder says where the search will look: "Search in Resistors",
 * then "Part number or name" once the scope is dropped.
 */
export function HeaderSearchField({
  scope,
  carry = {},
  q = "",
  className,
}: {
  scope?: SearchScope | null;
  carry?: Record<string, string>;
  q?: string;
  className?: string;
}) {
  const [scoped, setScoped] = useState(Boolean(scope));
  // False in the server's HTML, true once hydrated: the ✕ is drawn only when it works.
  const interactive = useSyncExternalStore(
    noSubscribe,
    () => true,
    () => false,
  );
  const field = useRef<HTMLInputElement>(null);
  const active = scoped && scope ? scope : null;

  return (
    <form
      action="/search"
      method="get"
      role="search"
      className={cn("flex flex-wrap items-center gap-x-2 sm:flex-nowrap", className)}
    >
      {Object.entries({ ...carry, ...active?.params }).map(([name, value]) => (
        <input key={name} type="hidden" name={name} value={value} />
      ))}
      <label
        className={cn(
          "flex h-11 min-w-0 flex-1 items-center gap-2 rounded-control border border-line-strong bg-ground px-3 focus-within:border-ink-3",
          active && "basis-full sm:basis-auto",
        )}
      >
        <Search aria-hidden="true" className="size-[18px] shrink-0 text-ink-2" />
        <span className="sr-only">{active ? `Search in ${active.label}` : "Search"}</span>
        <input
          type="search"
          name="q"
          // `auto`: an Arabic query (they still work) types right to left.
          dir="auto"
          ref={field}
          defaultValue={q}
          placeholder={active ? `Search in ${active.label}` : ANYWHERE}
          // 16px keeps iOS from zooming the page when the field takes focus;
          // `truncate` ends a long scope's placeholder in an ellipsis.
          className="h-full min-w-0 flex-1 truncate bg-transparent text-base text-ink outline-none placeholder:text-ink-3"
        />
      </label>
      {active && (
        <div className="flex h-11 min-w-0 shrink items-center sm:max-w-[16rem]">
          <span
            data-search-scope
            className="inline-flex h-9 min-w-0 items-center gap-1 rounded-full border border-chip-on bg-chip-on ps-3 pe-1 text-sm text-chip-on-ink"
          >
            <span className={cn("truncate", !interactive && "pe-2")}>{active.label}</span>
            {interactive && (
              <button
                type="button"
                // The button goes with the chip, so focus moves to the field.
                onClick={() => {
                  setScoped(false);
                  field.current?.focus();
                }}
                aria-label={`Search everywhere, not only in ${active.label}`}
                // 28px drawn inside the 36px chip; the 44px tap area reaches
                // past it, as the chip bar's chips do.
                className="relative grid size-7 shrink-0 place-items-center rounded-full after:absolute after:-inset-2 after:content-[''] hover:bg-chip-on-ink/15 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-link"
              >
                <X aria-hidden="true" strokeWidth={2.25} className="size-4" />
              </button>
            )}
          </span>
        </div>
      )}
      <button type="submit" className="sr-only">
        Search
      </button>
    </form>
  );
}

const noSubscribe = () => () => {};
