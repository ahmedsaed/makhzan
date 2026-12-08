/**
 * One fixed colour per department, for the bars of what a shop carries.
 *
 * Colour follows the department, never its rank: Tools is the same blue on
 * every shop. Eight hues is the most a reader can tell apart, so the seven
 * departments that most often lead a shop's catalogue get one each, and every
 * other department shares a neutral grey. The bar is never read by colour
 * alone: a legend names each segment.
 *
 * The hues are the validated categorical palette, assigned so that departments
 * which sit side by side in a real shop's bar pass the colour-blindness and
 * normal-vision separation checks in both themes. If the shop mix changes,
 * re-run that check before moving a hue. Values: app/globals.css (--dept-*),
 * exposed as the `bg-dept-*` utilities. Tailwind generates those from the
 * component that draws the bar, which names every one of them.
 */
const CLASS: Record<string, string> = {
  tools: "bg-dept-tools",
  electronics: "bg-dept-electronics",
  "computer-hardware": "bg-dept-computer-hardware",
  electrical: "bg-dept-electrical",
  security: "bg-dept-security",
  safety: "bg-dept-safety",
  chemicals: "bg-dept-chemicals",
};

/** The background class for a department's segment; `null` is the folded remainder. */
export function departmentColorClass(domain: string | null): string {
  return (domain && CLASS[domain]) || "bg-dept-other";
}
