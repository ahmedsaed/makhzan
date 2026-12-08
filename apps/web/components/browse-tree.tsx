import { CategoryIcon, hasCategoryIcons, tileIcon } from "@/components/category-icons";
import { TreeGroup } from "@/components/browse-tree-group";
import { Link } from "@/components/link";
import { TREE_CURRENT, TREE_COUNT, TREE_ROW } from "@/components/tree-rows";
import { categoryNameOf, type Category } from "@/lib/api";
import { departmentLabel, departmentTree, totalOf, type DepartmentNode } from "@/lib/departments";
import { formatCount } from "@/lib/format";
import { routes, withParams } from "@/lib/routes";
import { cn } from "@/lib/utils";

/**
 * A department's tree, the navigation of every department, group and category
 * page (layout B, the owner's choice of 18 November 2026): "All of
 * {department}", then its groups by size, each with its object icon and count,
 * expandable to its categories with their symbols and counts.
 *
 * The desktop sidebar (from `md`; on a phone the filters panel's category
 * tree, components/place-tree.tsx, is the same choice). The place you are is
 * outlined and bold, never filled
 * (`aria-current="page"`); its group starts expanded, the others collapsed but
 * expandable in place. A group holding one category links straight to that
 * category, since its own page would show the same products. A department
 * whose icons are not drawn yet shows its categories plain, and its groups
 * keep the department's line icon.
 *
 * The structure is the taxonomy's (a branch with products is listed whatever
 * the filters, so the tree is the same navigation for every visitor and every
 * crawler); its counts are `counts`, the facets of the page's own search
 * (lib/place-tree.ts), so they agree with the filters panel, the heading and
 * the toolbar: a row can read 0 when the filters in force leave it nothing.
 * Without counts (the search failed), the taxonomy's totals. Every link keeps
 * `keep`, the words and filters in force (`?in_stock=all&min_price=10`), so
 * moving through the tree never drops them; such a link is `nofollow`, as the
 * canonical of every one of those pages is the bare path (lib/metadata.ts).
 */
export function BrowseTree({
  department,
  categories,
  selected,
  counts,
  keep = {},
}: {
  department: string;
  categories: Category[];
  /** The ref the page is narrowed to; null on the department's own page. */
  selected: string | null;
  /** Each row's count under the filters in force; the taxonomy's when absent. */
  counts?: { ref: (ref: string) => number | null; department: (domain: string) => number | null };
  /** The query every link carries: the words and filters in force. */
  keep?: Record<string, string>;
}) {
  const { groups, group: currentGroup } = departmentTree(categories, selected);
  const drawn = hasCategoryIcons(department);
  const total =
    counts?.department(department) ?? categories.reduce((sum, category) => sum + category.count, 0);
  const countOf = (node: { ref: string; total: number }) => counts?.ref(node.ref) ?? node.total;
  const href = (path: string) => withParams(path, keep, {});
  const rel = Object.keys(keep).length > 0 ? "nofollow" : undefined;
  const label = departmentLabel(department);
  // Rows, the current-place outline and counts (components/tree-rows.ts).
  const row = TREE_ROW;
  const current = TREE_CURRENT;
  const count = TREE_COUNT;

  const childrenOf = (node: DepartmentNode) =>
    categories
      .filter((c) => c.parent === node.ref)
      .map((c) => ({ ...c, total: totalOf(c.ref, categories) }))
      .filter((c) => c.total > 0)
      .sort((a, b) => b.total - a.total);

  return (
    <nav aria-label={`Browse ${label}`} data-browse-tree="sidebar">
      <ul role="list" className="flex flex-col gap-0.5">
        <li>
          <Link
            href={href(routes.department(department))}
            rel={rel}
            aria-current={selected === null ? "page" : undefined}
            className={cn(row, selected === null && current)}
          >
            <span className="min-w-0 flex-1">All of {label}</span>
            <span className={count}>{formatCount(total)}</span>
          </Link>
        </li>
        {groups.map((node) => {
          const kids = childrenOf(node);
          const Icon = tileIcon(node.ref, department);
          const icon = <Icon strokeWidth={1.5} className="size-[18px] shrink-0 text-ink-2" />;
          // A group of one category goes straight to it; the group's own page
          // would list exactly the same products. Only when the counts agree:
          // products filed on the group itself would make it more than its child.
          const only = kids.length === 1 && kids[0].total === node.total ? kids[0] : null;
          if (kids.length === 0 || only) {
            const target = only ?? node;
            const here = selected === node.ref || (only !== null && selected === only.ref);
            const link = (
              <Link
                href={href(routes.category(target.ref))}
                rel={rel}
                aria-current={here ? "page" : undefined}
                data-tree-group={node.ref}
                className={cn(row, here && current)}
              >
                {icon}
                <span className="min-w-0 flex-1">{categoryNameOf(node)}</span>
                <span className={count}>{formatCount(countOf(node))}</span>
              </Link>
            );
            return <li key={node.ref}>{link}</li>;
          }
          const isCurrent = selected === node.ref;
          return (
            <TreeGroup
              key={node.ref}
              groupRef={node.ref}
              name={categoryNameOf(node)}
              defaultOpen={currentGroup?.ref === node.ref}
              density="sidebar"
              head={
                <Link
                  href={href(routes.category(node.ref))}
                  rel={rel}
                  aria-current={isCurrent ? "page" : undefined}
                  data-tree-group={node.ref}
                  className={cn(row, "pe-1", isCurrent && current)}
                >
                  {icon}
                  <span className="min-w-0 flex-1">{categoryNameOf(node)}</span>
                  <span className={count}>{formatCount(countOf(node))}</span>
                </Link>
              }
            >
              {kids.map((kid) => {
                const here = selected === kid.ref;
                return (
                  <li key={kid.ref}>
                    <Link
                      href={href(routes.category(kid.ref))}
                      rel={rel}
                      aria-current={here ? "page" : undefined}
                      data-tree-category={kid.ref}
                      className={cn(row, here && current)}
                    >
                      {drawn && (
                        <CategoryIcon iconRef={kid.ref} className="size-4 shrink-0 text-ink-2" />
                      )}
                      <span className="min-w-0 flex-1 leading-snug">{categoryNameOf(kid)}</span>
                      <span className={count}>{formatCount(countOf(kid))}</span>
                    </Link>
                  </li>
                );
              })}
            </TreeGroup>
          );
        })}
      </ul>
    </nav>
  );
}
