/**
 * The category picker's tree (components/place-tree.tsx): every department,
 * its groups and their categories, each with the count of results picking it
 * would give, from the facets of the page's own search run in every
 * department (lib/results-query.ts, `wide`). One source of counts for the
 * picker, the department pages' sidebar and their heading, so they agree with
 * each other and with the toolbar (docs/DESIGN.md, "Filters live in one place").
 *
 * The facets: `domain` for a department, `category_refs` for a group or a
 * category (a product counts under its category and every group above it).
 * An API from before `category_refs` was a facet gives only the leaves'
 * `category_ref`; a group is then the sum of its children.
 */
import type { Category, Facets } from "@/lib/api";
import { categoryNameOf } from "@/lib/api";
import { departmentLabel, totalOf } from "@/lib/departments";

export type PlaceNode = {
  /** What picking it submits: a department's slug, or a ref. */
  value: string;
  name: string;
  kind: "department" | "group" | "category";
  domain: string;
  /** Results picking it would give; null when there are no counts. */
  count: number | null;
  children: PlaceNode[];
  /** It is the place picked, or holds it: drawn open. */
  open: boolean;
};

/**
 * A ref's count from the facets: `category_refs`, else (an older API) the
 * leaf facet for a leaf and the sum of the children for a group. Null when
 * there are no facets at all.
 */
export function facetCounter(
  facets: Facets | null | undefined,
  taxonomy: Category[],
): { ref: (ref: string) => number | null; department: (domain: string) => number | null } {
  if (!facets) return { ref: () => null, department: () => null };
  const refs = facets.category_refs;
  const leaves = facets.category_ref ?? {};
  const children = new Map<string, string[]>();
  for (const category of taxonomy) {
    if (!category.parent) continue;
    children.set(category.parent, [...(children.get(category.parent) ?? []), category.ref]);
  }
  const summed = (ref: string): number =>
    (leaves[ref] ?? 0) + (children.get(ref) ?? []).reduce((sum, kid) => sum + summed(kid), 0);
  return {
    ref: (ref) => (refs ? (refs[ref] ?? 0) : summed(ref)),
    department: (domain) => facets.domain?.[domain] ?? 0,
  };
}

/**
 * The tree, largest first at every level. A row with no results is left out,
 * unless it is the place picked or holds it (it must stay visible, and
 * checked, at zero). Without counts (the search failed) the taxonomy's own
 * sizes order it and empty branches go, as on the department pages.
 */
export function placeTree(
  taxonomy: Category[],
  facets: Facets | null | undefined,
  picked: string,
): PlaceNode[] {
  const count = facetCounter(facets, taxonomy);
  const byRef = new Map(taxonomy.map((category) => [category.ref, category]));
  // The picked place and everything above it.
  const holds = new Set<string>();
  for (let at = byRef.get(picked); at; at = at.parent ? byRef.get(at.parent) : undefined) {
    holds.add(at.ref);
  }
  const pickedDomain = picked.includes(":") ? picked.split(":")[0] : picked;
  if (picked && (holds.size > 0 || !picked.includes(":"))) holds.add(pickedDomain);

  const keep = (node: PlaceNode, size: number) =>
    holds.has(node.value) || (node.count === null ? size > 0 : node.count > 0);
  const order = (a: [PlaceNode, number], b: [PlaceNode, number]) =>
    (b[0].count ?? b[1]) - (a[0].count ?? a[1]) || a[0].name.localeCompare(b[0].name);

  const branch = (parent: string | null, domain: string): PlaceNode[] =>
    taxonomy
      .filter((c) => c.domain === domain && (c.parent ?? null) === parent)
      .map((c): [PlaceNode, number] => [
        {
          value: c.ref,
          name: categoryNameOf(c),
          kind: parent ? "category" : "group",
          domain,
          count: count.ref(c.ref),
          children: branch(c.ref, domain),
          open: holds.has(c.ref),
        },
        totalOf(c.ref, taxonomy),
      ])
      .filter(([node, size]) => keep(node, size))
      .sort(order)
      .map(([node]) => node);

  const domains = [...new Set(taxonomy.map((c) => c.domain))];
  if (pickedDomain && !picked.includes(":") && !domains.includes(pickedDomain)) {
    domains.push(pickedDomain);
  }
  return domains
    .map((domain): [PlaceNode, number] => [
      {
        value: domain,
        name: departmentLabel(domain),
        kind: "department",
        domain,
        count: count.department(domain),
        children: branch(null, domain),
        open: holds.has(domain),
      },
      taxonomy.filter((c) => c.domain === domain).reduce((sum, c) => sum + c.count, 0),
    ])
    .filter(([node, size]) => keep(node, size))
    .sort(order)
    .map(([node]) => node);
}

/** Whether a place is in the tree, for a picked value it cannot draw (a bare
 *  category slug from an old link), which the picker then lists on its own. */
export function inTree(nodes: PlaceNode[], value: string): boolean {
  return nodes.some((node) => node.value === value || inTree(node.children, value));
}
