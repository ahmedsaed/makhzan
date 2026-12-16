import type { Article } from "@/lib/content/article";
import type { Rich } from "@/lib/content/prose";

/** Every paragraph's worth of an article's copy, whatever block holds it. */
export function proseOf(article: Article): Rich[] {
  return [
    ...article.lead.flatMap((part) => ("slot" in part ? [] : [part])),
    ...article.sections.flatMap((section) =>
      section.blocks.flatMap((block): Rich[] => {
        switch (block.kind) {
          case "p":
          case "quote":
            return [block.text];
          case "ul":
          case "ol":
            return block.items;
          case "steps":
            return block.items.map((step) => step.text);
          case "callout":
            return [[block.text]];
          case "table":
            return block.rows.map((row) => [row.text]);
          case "questions":
            return block.items.flatMap((item) => item.answer);
          case "action":
          case "links": {
            const links = block.kind === "action" ? [block] : block.items;
            return links.map(({ label, href }) => [{ link: label, href }]);
          }
          default:
            return [];
        }
      }),
    ),
  ];
}
