"use client";

import { Funnel, Search } from "lucide-react";
import { usePathname, useRouter } from "next/navigation";
import { useRef } from "react";

import { FILTERS_ID, SEARCH_FORM_ID, normalizeSearch, searchTarget } from "@/lib/filters";
import { cn } from "@/lib/utils";

const ANYWHERE = "Part number or name";

/**
 * The header's search field: a plain GET form to /search, rendered on the
 * server by the `@search` slot (app/(site)/@search) with what the page knows.
 *
 * On a page that lists results, a funnel button at the field's end opens the
 * filters panel the page draws (components/filters-panel.tsx), a badge on it
 * counting the filters in force. Every control in that panel belongs to this
 * form (`form="site-search"`), so the search words and the filters go
 * together: "Show results" there (or closing it with something changed), or
 * Enter here. The panel's controls in their current state are what a new
 * search keeps — the shop, the place picked in its category tree, In stock,
 * Checked recently, 2+ shops, the sort — unless the visitor changes them in
 * the panel. All of it works with JavaScript off: the button opens the panel
 * through `popovertarget`, and the form submits natively, to /search.
 *
 * With JavaScript, the submit is rewritten to the shortest URL that means the
 * same (lib/filters.ts, `normalizeSearch`) and followed inside the app, to the
 * page the visitor is on when that page can show it (`searchTarget`: a
 * department, group or category page, or a shop's page), else /search. And
 * one rule is added: a price range belonged to the last results, so when the
 * visitor types new words and presses Enter in the field, a price they did
 * not just set in the panel is left behind. Show results applies it as it
 * stands.
 *
 * The placeholder says where the search will look: "Search in Resistors".
 */
export function HeaderSearchField({
  scopeLabel,
  filters,
  q = "",
  className,
}: {
  /** What the page is narrowed to, for the placeholder: "Resistors at Shop A". */
  scopeLabel?: string | null;
  /** The badge's count; the funnel is drawn only on a page with a panel. */
  filters?: number | null;
  q?: string;
  className?: string;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const field = useRef<HTMLInputElement>(null);

  const submit = (event: React.FormEvent<HTMLFormElement>) => {
    const form = event.currentTarget;
    const submitter = (event.nativeEvent as SubmitEvent).submitter;
    let data: FormData;
    try {
      data = new FormData(form, submitter ?? undefined);
    } catch {
      return; // an old browser: let the form submit itself
    }
    const typed = document.activeElement === field.current;
    const words = (field.current?.value ?? "").trim();
    if (typed && words !== q.trim()) {
      for (const name of ["min_price", "max_price"]) {
        const input = form.elements.namedItem(name);
        if (input instanceof HTMLInputElement && input.value === input.defaultValue) {
          data.delete(name);
        }
      }
    }
    const panel = document.getElementById(FILTERS_ID);
    const params = normalizeSearch(data.entries() as Iterable<[string, string]>, {
      freshByDefaultWithShop: panel?.dataset.freshByDefault !== "false",
      listAll: !typed,
    });
    event.preventDefault();
    if (panel?.matches(":popover-open")) panel.hidePopover();
    router.push(searchTarget(params, pathname));
  };

  return (
    <form
      id={SEARCH_FORM_ID}
      action="/search"
      method="get"
      role="search"
      onSubmit={submit}
      className={cn("flex items-center", className)}
    >
      <div
        data-search-field
        className="flex h-11 min-w-0 flex-1 items-center rounded-control border border-line-strong bg-ground focus-within:border-ink-3"
      >
        <label className="flex h-full min-w-0 flex-1 items-center gap-2 ps-3 pe-1">
          <Search aria-hidden="true" className="size-[18px] shrink-0 text-ink-2" />
          <span className="sr-only">{scopeLabel ? `Search in ${scopeLabel}` : "Search"}</span>
          <input
            type="search"
            name="q"
            // `auto`: an Arabic query (they still work) types right to left.
            dir="auto"
            ref={field}
            defaultValue={q}
            placeholder={scopeLabel ? `Search in ${scopeLabel}` : ANYWHERE}
            // 16px keeps iOS from zooming the page when the field takes focus;
            // `truncate` ends a long scope's placeholder in an ellipsis.
            className="h-full min-w-0 flex-1 truncate bg-transparent text-base text-ink outline-none placeholder:text-ink-3"
          />
        </label>
        {typeof filters === "number" && (
          <button
            type="button"
            popoverTarget={FILTERS_ID}
            aria-haspopup="dialog"
            aria-label={filters > 0 ? `Filters, ${filters} in use` : "Filters"}
            data-filters-button
            // The field's full height, square, inside its border; the ::after
            // takes the border in too, so the tap area is the field's 44px (S4).
            className="relative grid after:absolute after:-inset-px after:content-[''] size-[42px] shrink-0 place-items-center rounded-e-control border-s border-line-strong text-ink-2 hover:bg-surface hover:text-ink focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-link"
          >
            <Funnel aria-hidden="true" className="size-[18px]" />
            {filters > 0 && (
              <span
                aria-hidden="true"
                data-filters-count
                className="absolute top-0.5 right-0.5 grid h-4 min-w-4 place-items-center rounded-full bg-chip-on px-1 text-[11px] leading-none font-semibold text-chip-on-ink tabular"
              >
                {filters}
              </span>
            )}
          </button>
        )}
      </div>
      <button type="submit" className="sr-only">
        Search
      </button>
    </form>
  );
}
