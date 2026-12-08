/**
 * Every article on makhzan (lib/content/article.ts), in the order they are
 * listed. The footer, sitemap 0 and each article's "More from makhzan" read
 * this list, so a new article is one entry here, its copy in
 * lib/content/<name>.ts and a route file (docs/DESIGN.md, "Articles").
 *
 * Metadata only, no copy: the footer renders on every page and must not pull
 * in every article's text.
 */
import { routes } from "@/lib/routes";

export type ArticleMeta = {
  /** The article's URL; built in lib/routes.ts. */
  href: string;
  /** The h1, the <title>, and its name in the footer and in "More from makhzan". */
  title: string;
  /** For search engines and link previews, and under its link in "More from makhzan". */
  description: string;
  /** The footer group it is listed in, after that group's own pages. */
  footer: "makhzan" | "For shops";
};

export const HOW_WE_CRAWL: ArticleMeta = {
  href: routes.howWeCrawl(),
  title: "How we crawl",
  description:
    "How makhzan’s crawler, makhzanbot, reads Egyptian shops’ public websites: what it reads, how to recognise and verify it, how slowly it goes, what we keep, and how to change any of it.",
  footer: "For shops",
};

export const HOW_WE_USE_AI: ArticleMeta = {
  href: routes.howWeUseAi(),
  title: "How we use AI",
  description:
    "makhzan uses small AI models, run on its own machines, for one job: deciding whether two shops’ listings are the same product. What they see, what they decide, and what overrules them.",
  footer: "makhzan",
};

export const FOR_AI_ASSISTANTS: ArticleMeta = {
  href: routes.forAiAssistants(),
  title: "makhzan for AI assistants",
  description:
    "Connect Claude, ChatGPT or another AI assistant to makhzan through its free MCP server, and ask it to find parts, compare shops’ prices and stock, and look up a shop’s contact details.",
  footer: "makhzan",
};

export const ARTICLES: readonly ArticleMeta[] = [HOW_WE_CRAWL, HOW_WE_USE_AI, FOR_AI_ASSISTANTS];
