import type { Category } from "@/lib/api";

/**
 * Departments are what the backend calls domains. The API has no /domains endpoint —
 * a department exists because categories belong to it — so names are derived from
 * the slug and sizes from the categories' counts.
 */

export type Department = { domain: string; label: string; count: number };

/**
 * Departments whose slug is one name rather than two joined by "&", so the rule
 * below would misread it ("computer-hardware" is not "Computer & Hardware").
 * Each matches its profile's `name_en`.
 */
const LABELS: Readonly<Record<string, string>> = {
  "computer-hardware": "Computer Hardware",
};

/** "seals-bearings" → "Seals & Bearings". */
export function departmentLabel(domain: string): string {
  if (Object.hasOwn(LABELS, domain)) return LABELS[domain];
  return domain
    .split("-")
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" & ");
}

/** Roll the flat category payload up into departments, largest first. */
export function departmentsFrom(categories: Category[]): Department[] {
  const totals = new Map<string, number>();
  for (const category of categories) {
    totals.set(category.domain, (totals.get(category.domain) ?? 0) + category.count);
  }
  return [...totals.entries()]
    .map(([domain, count]) => ({ domain, label: departmentLabel(domain), count }))
    .sort((a, b) => b.count - a.count);
}

// --------------------------------------------------------------------------- //
// What is inside a department, and how its tree is browsed
// --------------------------------------------------------------------------- //

/** A department as the home and all-departments pages list it: its name, its size, and
 *  what is inside it, in words. */
export type DepartmentSummary = Department & { inside: string[] };

/** Leaves hold the products; parents are browse groups. */
export function leavesOf(categories: Category[]): Category[] {
  const parents = new Set(categories.map((category) => category.parent));
  return categories.filter((category) => !parents.has(category.ref));
}

/**
 * Counts are per category, not per subtree: a group's own count is what is
 * filed on it directly, usually nothing. This is the subtree's total.
 */
export function totalOf(ref: string, categories: Category[]): number {
  const own = categories.find((category) => category.ref === ref)?.count ?? 0;
  return categories
    .filter((category) => category.parent === ref)
    .reduce((sum, child) => sum + totalOf(child.ref, categories), own);
}

/**
 * "Resistors, batteries & chargers, connectors, ICs": the names read as one
 * phrase, so only its first word keeps its capital. The rest of the first name
 * is lowered like any other, or the list reads in two styles ("Batteries &
 * Chargers, power supplies"). A word is lowered only when it is plainly an
 * ordinary capitalised word; "PLCs", "3D", "O-Rings" and "PTFE" keep theirs.
 */
export function asPhrase(names: string[]): string {
  return names
    .map((name, index) =>
      name
        .split(" ")
        .map((word, at) =>
          (index > 0 || at > 0) && /^[A-Z][a-z]+$/.test(word) ? word.toLowerCase() : word,
        )
        .join(" "),
    )
    .join(", ");
}

/**
 * A department's biggest categories, which say what is inside far better than its
 * name does ("Seals & Bearings": O-rings, bearings, oil seals). "Other …"
 * buckets are skipped: they are the one thing a name cannot describe.
 */
export function insideOf(domain: string, categories: Category[], limit = 4): string[] {
  return leavesOf(categories.filter((category) => category.domain === domain))
    .filter((category) => category.count > 0 && !/^other\b/i.test(category.name_en))
    .sort((a, b) => b.count - a.count)
    .slice(0, limit)
    .map((category) => category.name_en);
}

/** Every department that has products, with what is inside, largest first. */
export function departmentSummaries(categories: Category[], limit = 4): DepartmentSummary[] {
  return departmentsFrom(categories)
    .filter((department) => department.count > 0)
    .map((department) => ({
      ...department,
      inside: insideOf(department.domain, categories, limit),
    }));
}

export type DepartmentNode = Category & { total: number };

/**
 * One department's tree as its browse tree shows it (components/browse-tree.tsx):
 * the top-level groups by size, and the selected group with its categories.
 * Empty branches are left out: a link that leads to nothing is a dead end.
 *
 * `selected` is the category the page is narrowed to; its group is the
 * top-level category above it, or itself when it is top level.
 */
export function departmentTree(categories: Category[], selected: string | null = null) {
  const withTotals = (list: Category[]): DepartmentNode[] =>
    list
      .map((category) => ({
        ...category,
        total: totalOf(category.ref, categories),
      }))
      .filter((node) => node.total > 0)
      .sort((a, b) => b.total - a.total);

  const byRef = new Map(categories.map((category) => [category.ref, category]));
  let root = selected ? byRef.get(selected) : undefined;
  while (root?.parent && byRef.has(root.parent)) root = byRef.get(root.parent);

  const groups = withTotals(categories.filter((category) => !category.parent));
  const group = root ? (groups.find((node) => node.ref === root.ref) ?? null) : null;
  const children = group ? withTotals(categories.filter((c) => c.parent === group.ref)) : [];
  return { groups, group, children };
}

/**
 * The category a department page is narrowed to: a `?category=` (`asked`) only
 * when it is in this department's taxonomy and inside the page's own category
 * (`selected`, on a group's or a category's page), else the page's own. One
 * rule for the page's results and the header's scope and badge, so the two
 * never disagree about where the visitor is.
 */
export function narrowedCategory(
  categories: Category[],
  selected: string | null,
  asked: string | undefined,
): string | undefined {
  const parents = new Map(categories.map((c) => [c.ref, c.parent]));
  const within = (ref: string, ancestor: string) => {
    for (let at: string | null | undefined = ref; at; at = parents.get(at)) {
      if (at === ancestor) return true;
    }
    return false;
  };
  return asked && parents.has(asked) && (!selected || within(asked, selected))
    ? asked
    : (selected ?? undefined);
}
