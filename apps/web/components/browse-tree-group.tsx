"use client";

import { ChevronDown } from "lucide-react";
import { useId, useState, useSyncExternalStore } from "react";

import { TREE_CHILDREN } from "@/components/tree-rows";
import { cn } from "@/lib/utils";

/**
 * One group in a tree: its row (rendered by the server, `head`), a control
 * that expands or collapses its children in place, and the children. The
 * control's name is fixed, "Subcategories of {group}"; `aria-expanded` alone
 * says whether they are showing.
 *
 * `sidebar` is the department pages' browse tree from `md`: the row is a link,
 * and the control a chevron that shows or hides the categories outright. The
 * page's own group starts open. With JavaScript off the control does nothing,
 * but the link still leads to the group's page, where it is open.
 *
 * `panel` is the filters panel's category tree (components/place-tree.tsx),
 * one element for every width: below `md` the phone sheet's look (the owner's
 * sheet-motion mockup, option A), the row and the control two tinted buttons,
 * 44px each, 8px corners and 6px apart, the control a chevron that fills
 * solid in `chip-on` while open (150ms); from `md` the sidebar's plain rows and
 * chevron. A chevron, not a funnel: the funnel is the search field's filters
 * button, and this control only shows the categories under a row. Every
 * level's control sits in one column: the fold's list gives back on its end
 * side the padding it keeps for the focus ring. The children open by grid rows,
 * 0fr to 1fr over 250ms, nothing measured; folded, they stay in the page but
 * `inert`. Its rows are radios, not links, so a folded branch would be out of
 * reach without JavaScript: the server draws every branch open, and the fold
 * closes all but the picked place's once the page is hydrated, while the
 * panel is still shut.
 */
export function TreeGroup({
  groupRef,
  name,
  defaultOpen,
  density,
  head,
  children,
}: {
  groupRef: string;
  name: string;
  defaultOpen: boolean;
  density: "sidebar" | "panel";
  head: React.ReactNode;
  children: React.ReactNode;
}) {
  const panel = density === "panel";
  const [toggled, setToggled] = useState<boolean | null>(null);
  // False in the server's HTML and while hydrating, true after: the panel's
  // branches are all open until then (see above).
  const hydrated = useSyncExternalStore(
    noop,
    () => true,
    () => false,
  );
  const open = panel && !hydrated ? true : (toggled ?? defaultOpen);
  const id = useId();
  const control = {
    type: "button" as const,
    "aria-expanded": open,
    "aria-controls": id,
    "aria-label": `Subcategories of ${name}`,
    onClick: () => setToggled(!open),
  };

  if (panel) {
    return (
      <li data-tree-node={groupRef} data-open={open || undefined}>
        <div className="flex items-center gap-1.5 md:gap-0.5">
          <div className="min-w-0 flex-1">{head}</div>
          <button
            {...control}
            data-fold-toggle
            className={cn(
              "grid size-11 shrink-0 place-items-center rounded-md transition-colors duration-150 md:size-9",
              open
                ? "bg-chip-on text-chip-on-ink md:bg-transparent md:text-ink-3"
                : "bg-tint text-ink-2 hover:bg-line hover:text-ink md:bg-transparent md:text-ink-3",
              "md:hover:bg-ground md:hover:text-ink",
            )}
          >
            <ChevronDown
              aria-hidden="true"
              className={cn(
                "size-[18px] transition-transform md:size-4",
                open ? "rotate-0" : "-rotate-90",
              )}
            />
          </button>
        </div>
        <Fold id={id} open={open}>
          {children}
        </Fold>
      </li>
    );
  }

  return (
    <li data-tree-node={groupRef} data-open={open || undefined}>
      <div className="flex items-center gap-0.5">
        <div className="min-w-0 flex-1">{head}</div>
        <button
          {...control}
          className="grid size-9 shrink-0 place-items-center rounded-md text-ink-3 hover:bg-ground hover:text-ink"
        >
          <ChevronDown
            aria-hidden="true"
            className={cn("size-4 transition-transform", open ? "rotate-0" : "-rotate-90")}
          />
        </button>
      </div>
      <ul id={id} role="list" hidden={!open} className={cn(TREE_CHILDREN, "mt-0.5")}>
        {children}
      </ul>
    </li>
  );
}

const noop = () => () => {};

/** A group's categories, opening by grid rows; folded, in the page but `inert`. */
function Fold({ id, open, children }: { id: string; open: boolean; children: React.ReactNode }) {
  return (
    <div
      id={id}
      data-fold
      className={cn(
        "grid transition-[grid-template-rows] duration-250 ease-[cubic-bezier(0.2,0.8,0.2,1)]",
        open ? "grid-rows-[1fr]" : "grid-rows-[0fr]",
      )}
    >
      {/* `-me-1` gives back the list's `pe-1`: the clip still leaves a
          category's focus ring room, and the rows end where their parent's
          do, so every level's fold control lines up in one column. */}
      <div inert={!open} className="-me-1 min-h-0 overflow-hidden">
        <div
          className={cn(
            "transition-opacity",
            open ? "opacity-100 delay-50 duration-200 ease-out" : "opacity-0 duration-150 ease-in",
          )}
        >
          {/* Padded on every side the fold clips, so a category's focus ring
              (2px, 2px out) is never cut. */}
          <ul
            role="list"
            className="ms-[17px] flex flex-col gap-0.5 border-s border-line py-1 ps-2 pe-1"
          >
            {children}
          </ul>
        </div>
      </div>
    </div>
  );
}
