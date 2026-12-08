/**
 * The shape of an article: a long, living policy page written as prose
 * (/how-we-crawl, /how-we-use-ai), as opposed to the short reading pages
 * (/about, /faq, /contact, /terms, /privacy), which stay on ContentPage.
 *
 * An article is its registry entry (lib/content/articles.ts: where it lives,
 * its title and description) plus a lead and sections of blocks, kept as data
 * in lib/content/<name>.ts. components/article/ draws it: one reading column,
 * a contents rail built from the sections, and links to the other articles.
 * docs/DESIGN.md, "Articles", says how to add one.
 */
import type { ArticleMeta } from "@/lib/content/articles";
import type { Rich } from "@/lib/content/prose";

/**
 * One piece of a section. Prose is `Rich`; the rest are the few things that
 * are not: a subheading with its own anchor, text to copy as it is, and a
 * `slot` the page fills with something live (a list fetched from the API, an
 * example drawn from the runtime origin).
 */
export type ArticleBlock =
  /** A paragraph; `id` makes it an anchor of its own (`#prices`). */
  | { kind: "p"; text: Rich; id?: string }
  | { kind: "ul"; items: Rich[] }
  | { kind: "ol"; items: Rich[] }
  | { kind: "quote"; text: Rich }
  | { kind: "h3"; id: string; title: string }
  /** Text to copy as it is, with a "Copy <name>" button once JavaScript runs. */
  | { kind: "snippet"; snippet: string; name: string }
  /** Filled by the page from its `slots` by `name`; nothing when it gives none. */
  | { kind: "slot"; name: string };

export type ArticleSection = {
  id: string;
  title: string;
  /** Its name in the contents, when shorter than the title. */
  nav?: string;
  blocks: ArticleBlock[];
  /**
   * The whole section is drawn by the page from its `slots` (it renders its
   * own `<section id>` and heading), as /how-we-crawl's live Crawler activity.
   * It still has its place in the contents.
   */
  slot?: string;
};

export type Article = ArticleMeta & {
  /** When the copy last changed, as written ("8 December 2026"). */
  updated: string;
  lead: Rich[];
  sections: ArticleSection[];
};

/** Every anchor an article has: its sections and its subheadings and paragraphs with ids. */
export function articleIds(article: Article): string[] {
  return article.sections.flatMap((section) => [
    section.id,
    ...section.blocks.flatMap((block) =>
      (block.kind === "h3" || block.kind === "p") && block.id ? [block.id] : [],
    ),
  ]);
}

/** The contents: one entry per section, in order. */
export function articleContents(article: Article): { href: string; label: string }[] {
  return article.sections.map((section) => ({
    href: `#${section.id}`,
    label: section.nav ?? section.title,
  }));
}
