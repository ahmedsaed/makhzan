/**
 * The rows of the department pages' browse tree (components/browse-tree.tsx),
 * whose label and indents the filters panel's category tree shares
 * (components/place-tree.tsx), in one place so they cannot drift apart
 * (docs/DESIGN.md, layout B): plain 36px rows for a pointer, inside a bordered
 * panel. The panel's tree draws the same rows from `md`, and below it the
 * phone sheet's 44px tinted buttons (S4).
 */
export const TREE_ROW =
  "flex w-full items-center gap-2.5 px-2.5 text-ink min-h-9 rounded-md py-1 text-sm hover:bg-ground";

/**
 * The place you are, or the filter in force: a 2px outline, never a fill. Its
 * outline would hide the keyboard's focus ring (the same property), so under
 * focus it becomes the site's ring instead: the link colour, 2px out.
 */
export const TREE_CURRENT =
  "font-semibold outline-2 -outline-offset-2 outline-chip-on focus-visible:outline-link focus-visible:outline-offset-2";

export const TREE_COUNT = "ms-auto shrink-0 ps-2 text-[13px] font-normal tabular text-ink-3";

/** The bordered panel the sidebar's rows sit in. */
export const TREE_PANEL = "rounded-card border border-line bg-surface p-1.5";

/** The small capitals label above a panel ("Browse Electronics", "Category"). */
export const TREE_LABEL =
  "px-2.5 pt-2 pb-2 text-xs font-semibold tracking-[0.06em] text-ink-2 uppercase";

/** A group's children, indented under it with a hairline on their start side. */
export const TREE_CHILDREN = "ms-[17px] flex flex-col gap-0.5 border-s border-line ps-2";
