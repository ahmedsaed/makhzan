"use client";

import { Funnel } from "lucide-react";
import { useEffect, useState } from "react";

import { FILTERS_ID } from "@/lib/filters";
import { cn } from "@/lib/utils";

/**
 * The phone's way to the filters on every page that lists products (the
 * owner's decision, December 2026): a floating "{place} · Filters" pill at
 * the bottom centre, clear of the home bar, that opens the filters panel
 * (components/filters-panel.tsx) as the header's funnel does, by
 * `popovertarget`, so it works without JavaScript. The header does not stick,
 * so once it has scrolled away this is the only control on screen. Hidden
 * from `md`, where the header's funnel is always near and department pages
 * have their sidebar. A badge counts the filters in force, as the funnel's
 * does (lib/filters.ts, `filtersInForce`).
 *
 * It slides away while the page scrolls down and comes back on any scroll up;
 * with reduced motion it simply shows and hides (globals.css stops every
 * transition). Keyboard focus always brings it back. The results end with room
 * for it, so it never covers the last card.
 */
export function FiltersPill({ place, count }: { place: string; count: number }) {
  const [shown, setShown] = useState(true);

  // Hide on scroll down, show on scroll up, one measurement a frame.
  useEffect(() => {
    let last = window.scrollY;
    let frame = 0;
    const onScroll = () => {
      if (frame) return;
      frame = requestAnimationFrame(() => {
        frame = 0;
        const y = window.scrollY;
        if (y > last + 6 && y > 80) setShown(false);
        else if (y < last - 6 || y <= 80) setShown(true);
        last = y;
      });
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("scroll", onScroll);
    };
  }, []);

  return (
    <button
      type="button"
      popoverTarget={FILTERS_ID}
      aria-haspopup="dialog"
      aria-label={count > 0 ? `${place}: filters, ${count} in use` : `${place}: filters`}
      onFocus={() => setShown(true)}
      data-filters-pill
      data-shown={shown || undefined}
      className={cn(
        "fixed bottom-[calc(1rem+env(safe-area-inset-bottom))] left-1/2 z-30 flex h-11 max-w-[calc(100vw-2rem)] -translate-x-1/2 items-center gap-2 rounded-full border border-line-strong bg-surface px-4 text-sm text-ink transition-[translate,opacity] duration-200 after:absolute after:-inset-1 after:content-[''] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-link md:hidden",
        !shown && "pointer-events-none translate-y-[calc(100%+2rem)] opacity-0",
      )}
    >
      <Funnel aria-hidden="true" className="size-4 shrink-0 text-ink-2" />
      <span className="min-w-0 truncate font-semibold">{place}</span>
      <span className="shrink-0 text-ink-3">· Filters</span>
      {count > 0 && (
        <span
          aria-hidden="true"
          data-pill-count
          className="grid h-5 min-w-5 shrink-0 place-items-center rounded-full bg-chip-on px-1.5 text-xs leading-none font-semibold text-chip-on-ink tabular"
        >
          {count}
        </span>
      )}
    </button>
  );
}
