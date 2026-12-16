/**
 * The shape of an article, which every static page of the site is: the long
 * policy pages (/how-we-crawl, /how-we-use-ai) and the short ones (/about,
 * /contact, /terms) alike (the owner's rule, 2026-12-16).
 *
 * An article is its registry entry (lib/content/articles.ts: where it lives,
 * its title and description) plus a lead and sections of blocks, kept as data
 * in lib/content/<name>.ts. components/article/ draws it: one reading column,
 * a contents rail built from the sections, and links to the rest of its group.
 * A page that needs something no block draws gets a new block here, or a
 * `slot` when it is live, never a layout of its own.
 * docs/DESIGN.md, "Articles", says how to add one.
 */
import type { ArticleMeta } from "@/lib/content/articles";
import type { Rich } from "@/lib/content/prose";

/** A question of the FAQ; `id` is its anchor. */
export type ArticleQuestion = { id: string; question: string; answer: Rich[] };

/**
 * One piece of a section. Prose is `Rich`; the rest are the few things that
 * are not. A `slot` is what the page fills with something live (a list fetched
 * from the API, an example drawn from the runtime origin).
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
  /** Numbered steps on one card, each a title and a few sentences (/about). */
  | { kind: "steps"; items: { title: string; text: Rich }[] }
  /** One sentence set apart on a card (/about, who pays). */
  | { kind: "callout"; text: string }
  /** What is kept and how long: a table, each row a block on a phone (/privacy). */
  | { kind: "table"; rows: { what: string; text: string }[] }
  /** A button: a page of ours or a `mailto:`. `name` is its accessible name,
   *  when its label alone does not say enough ("Email"). */
  | { kind: "action"; label: string; href: string; name?: string; primary?: boolean }
  /** Links set apart at the end of a section. */
  | { kind: "links"; items: { label: string; href: string }[] }
  /** Questions that open and close, each with an anchor (/faq). */
  | { kind: "questions"; items: ArticleQuestion[] }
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
  /** Opening paragraphs; a `slot` is a live line among them (/about's counts). */
  lead: (Rich | { slot: string })[];
  sections: ArticleSection[];
};

/** Every anchor an article has: its sections, and the subheadings, paragraphs
 *  and questions with ids. */
export function articleIds(article: Article): string[] {
  return article.sections.flatMap((section) => [
    section.id,
    ...section.blocks.flatMap((block) => {
      if (block.kind === "questions") return block.items.map((item) => item.id);
      return (block.kind === "h3" || block.kind === "p") && block.id ? [block.id] : [];
    }),
  ]);
}

/** The contents: one entry per section, in order. */
export function articleContents(article: Article): { href: string; label: string }[] {
  return article.sections.map((section) => ({
    href: `#${section.id}`,
    label: section.nav ?? section.title,
  }));
}
