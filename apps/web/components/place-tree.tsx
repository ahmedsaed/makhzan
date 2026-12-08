import { createElement } from "react";

import { TreeGroup } from "@/components/browse-tree-group";
import { CategoryIcon, hasCategoryIcons, tileIcon } from "@/components/category-icons";
import { DepartmentIcon } from "@/components/department-icon";
import { TREE_LABEL } from "@/components/tree-rows";
import { SEARCH_FORM_ID } from "@/lib/filters";
import { formatCount } from "@/lib/format";
import { inTree, type PlaceNode } from "@/lib/place-tree";
import { PLACE } from "@/lib/results-query";
import { cn } from "@/lib/utils";

const LABEL_ID = "filters-place";

/**
 * The category picker, the same on every page that lists products (the
 * owner's decision, December 2026): "All departments", then each department,
 * its groups and their categories, as the department pages' browse tree draws
 * them (components/tree-rows.ts, components/browse-tree-group.tsx): icons,
 * counts, groups that fold, the choice outlined in `chip-on`. Each row is a
 * radio of one group (`place`), so a whole department, a group or a category
 * is one choice, and choosing does not navigate: it is applied with the rest
 * of the panel, by Show results or by closing the panel.
 *
 * A radio group to assistive technology, named "Category": Tab reaches the
 * checked row, the arrow keys move between the rows in view (a folded
 * branch's rows are `inert`), and each fold is its own button, named
 * "Subcategories of {name}" and saying open or closed by `aria-expanded`.
 * Below `md` the rows are the sheet's 44px tinted buttons (S4); from `md` the
 * sidebar's plain 36px rows.
 */
export function PlaceTree({
  nodes,
  picked,
  total,
}: {
  nodes: PlaceNode[];
  /** The place in force: a department's slug, a ref, or "" for every department. */
  picked: string;
  /** Results in every department, beside "All departments". */
  total: number | null;
}) {
  return (
    <div role="radiogroup" aria-labelledby={LABEL_ID} data-filter-section="place">
      <p id={LABEL_ID} className={cn(TREE_LABEL, "px-0.5 pt-1")}>
        Category
      </p>
      <ul role="list" className="flex flex-col gap-0.5">
        <li>
          <Row value="" picked={picked} name="All departments" count={total} />
        </li>
        {/* A place the tree cannot draw (a bare slug from an old link) is
            still the one in force, so it is listed, ticked, on its own. */}
        {picked && !inTree(nodes, picked) && (
          <li>
            <Row value={picked} picked={picked} name={picked.split(":").pop()!} count={null} />
          </li>
        )}
        {nodes.map((node) => (
          <Node key={node.value} node={node} picked={picked} />
        ))}
      </ul>
    </div>
  );
}

function Node({ node, picked }: { node: PlaceNode; picked: string }) {
  const row = (
    <Row
      value={node.value}
      picked={picked}
      name={node.name}
      count={node.count}
      icon={<NodeIcon node={node} />}
    />
  );
  if (node.children.length === 0) {
    return (
      <li>
        <div className="flex items-center gap-1.5 md:gap-0.5">
          <div className="min-w-0 flex-1">{row}</div>
          {/* A department or group with nothing under it keeps the others'
              shape, so the names line up; categories have no fold at all. */}
          {node.kind !== "category" && (
            <span aria-hidden="true" className="size-11 shrink-0 md:size-9" />
          )}
        </div>
      </li>
    );
  }
  return (
    <TreeGroup
      groupRef={node.value}
      name={node.name}
      defaultOpen={node.open}
      density="panel"
      head={row}
    >
      {node.children.map((child) => (
        <Node key={child.value} node={child} picked={picked} />
      ))}
    </TreeGroup>
  );
}

function NodeIcon({ node }: { node: PlaceNode }) {
  if (node.kind === "department") {
    return <DepartmentIcon domain={node.domain} className="size-[18px] shrink-0 text-ink-2" />;
  }
  if (node.kind === "group") {
    return createElement(tileIcon(node.value, node.domain), {
      strokeWidth: 1.5,
      className: "size-[18px] shrink-0 text-ink-2",
    });
  }
  return hasCategoryIcons(node.domain) ? (
    <CategoryIcon iconRef={node.value} className="size-4 shrink-0 text-ink-2" />
  ) : null;
}

/**
 * One choice: the whole row is the radio's label. The checked row is
 * outlined and bold, never filled, as the browse tree marks the place you are
 * (`TREE_CURRENT`); the radio itself carries the keyboard's focus ring.
 */
function Row({
  value,
  picked,
  name,
  count,
  icon,
}: {
  value: string;
  picked: string;
  name: string;
  count: number | null;
  icon?: React.ReactNode;
}) {
  return (
    <label
      data-place={value}
      className="flex min-h-11 w-full cursor-pointer items-center gap-2.5 rounded-md bg-tint px-2.5 text-[15px] text-ink transition-colors duration-150 hover:bg-line has-checked:font-semibold has-checked:outline-2 has-checked:-outline-offset-2 has-checked:outline-chip-on md:min-h-9 md:bg-transparent md:py-1 md:text-sm md:hover:bg-ground"
    >
      <input
        type="radio"
        form={SEARCH_FORM_ID}
        name={PLACE}
        value={value}
        defaultChecked={picked === value}
        className="size-[18px] shrink-0 accent-chip-on focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-link"
      />
      {icon}
      <span className="min-w-0 flex-1 leading-snug">{name}</span>
      {count !== null && (
        <span className="ms-auto shrink-0 ps-2 text-[13px] font-normal text-ink-2 tabular md:text-xs md:text-ink-3">
          {formatCount(count)}
        </span>
      )}
    </label>
  );
}
