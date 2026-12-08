"use client";

import { useEffect, useRef } from "react";

import { FILTERS_ID } from "@/lib/filters";

/**
 * The filters panel's box: a native popover (`popover="auto"`), opened by the
 * funnel button in the header's field through `popovertarget`, so it opens,
 * closes on Escape or a click outside, and returns focus, all without
 * JavaScript. It is not modal: nothing outside it is made inert, and Tab moves
 * from the funnel into it and on out of it. Its look and placement are in
 * globals.css (`[data-filters-panel]`): a bottom sheet on a phone, a panel
 * hanging under the field from `md`.
 *
 * The one thing it adds with JavaScript: unticking a department in "Searching
 * in" unticks the category inside it too (or puts the Category list back on
 * "Any category"), and picking a category ticks its department back, since a
 * category is inside its department. Without JavaScript what is ticked is
 * what is sent, and a category still ticked keeps its department's results.
 * It also tells the funnel whether the panel is open (`aria-expanded`), which
 * browsers do not all say for a popover's invoker.
 */
export function FiltersPopover({
  labelledBy,
  freshByDefault,
  className,
  children,
}: {
  labelledBy: string;
  /** The page's own default for Checked recently (lib/results-query.ts):
   *  the header's submit reads it to write the shortest URL. */
  freshByDefault: boolean;
  className?: string;
  children: React.ReactNode;
}) {
  const panel = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const element = panel.current;
    const button = () => document.querySelector(`[popovertarget="${FILTERS_ID}"][aria-haspopup]`);
    button()?.setAttribute("aria-expanded", "false");
    const onToggle = (event: Event) => {
      const open = (event as ToggleEvent).newState === "open";
      button()?.setAttribute("aria-expanded", String(open));
    };
    element?.addEventListener("toggle", onToggle);
    return () => {
      element?.removeEventListener("toggle", onToggle);
      button()?.removeAttribute("aria-expanded");
    };
  }, []);
  return (
    <div
      ref={panel}
      id={FILTERS_ID}
      popover="auto"
      role="dialog"
      aria-labelledby={labelledBy}
      data-filters-panel
      data-fresh-by-default={String(freshByDefault)}
      onChange={(event) => cascade(event.currentTarget, event.target)}
      className={className}
    >
      {children}
    </div>
  );
}

function cascade(panel: HTMLElement, target: EventTarget) {
  if (!(target instanceof HTMLInputElement)) return;
  const categories = panel.querySelectorAll<HTMLInputElement>("input[name=category]");
  if (target.name === "domain" && !target.checked) {
    const inside = `${target.value}:`;
    for (const category of categories) {
      if (!category.checked || !category.value.startsWith(inside)) continue;
      if (category.type === "checkbox") category.checked = false;
      else {
        const any = [...categories].find((c) => c.type === "radio" && c.value === "");
        if (any) any.checked = true;
      }
    }
  }
  if (target.name === "category" && target.checked && target.value.includes(":")) {
    const department = target.value.split(":")[0];
    for (const domain of panel.querySelectorAll<HTMLInputElement>("input[name=domain]")) {
      if (domain.value === department) domain.checked = true;
    }
  }
}
