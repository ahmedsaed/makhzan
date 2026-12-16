/**
 * Every static page on makhzan, in the order the footer lists them. Each is an
 * article (lib/content/article.ts): the footer, sitemap 0 and "More from
 * makhzan" read this list, so a new page is one entry here, its copy in
 * lib/content/<name>.ts and a route file in app/(site)/(articles)/
 * (docs/DESIGN.md, "Articles"). tests/articles.test.tsx fails a static page
 * that is not here, or that lays itself out.
 *
 * Metadata only, no copy: the footer renders on every page and must not pull
 * in every article's text.
 */
import { routes } from "@/lib/routes";

/** The footer's groups, in order. */
export const ARTICLE_GROUPS = ["makhzan", "For shops", "Legal"] as const;

export type ArticleMeta = {
  /** The article's URL; built in lib/routes.ts. */
  href: string;
  /** The <title>, and the h1 unless `heading` says otherwise. */
  title: string;
  /** The h1, when it says more than the title ("About makhzan"). */
  heading?: string;
  /** Its name in the footer and in "More from makhzan", when shorter than the title. */
  label?: string;
  /** For search engines and link previews, and under its link in "More from makhzan". */
  description: string;
  /** The footer group it is listed in. "More from makhzan" links the rest of the group. */
  footer: (typeof ARTICLE_GROUPS)[number];
  /** How the sitemap describes it; monthly at 0.3 when not said. */
  sitemap?: { changeFrequency: "monthly" | "yearly"; priority: number };
};

export const ABOUT: ArticleMeta = {
  href: routes.about(),
  title: "About",
  heading: "About makhzan",
  description:
    "makhzan is a free directory of Egyptian hardware and electronics shops: one search across their public catalogues, then you buy from the shop. No ads, and no shop pays to appear.",
  footer: "makhzan",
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

export const FAQ: ArticleMeta = {
  href: routes.faq(),
  title: "FAQ",
  heading: "Questions",
  description:
    "Short answers: buying from the shop, why a price differs, how often prices are checked, listing or removing a shop, and what makhzan keeps.",
  footer: "makhzan",
};

export const CONTACT: ArticleMeta = {
  href: routes.contact(),
  title: "Contact",
  description:
    "How to reach makhzan: report a wrong price or product, ask about your shop, ask about your personal data, or write to us about anything else.",
  footer: "makhzan",
  sitemap: { changeFrequency: "yearly", priority: 0.2 },
};

export const FOR_SUPPLIERS: ArticleMeta = {
  href: routes.forSuppliers(),
  title: "For suppliers",
  description:
    "Remove your shop from makhzan, add it, or correct its details. Removal takes at most 7 days, no questions asked.",
  footer: "For shops",
};

export const HOW_WE_CRAWL: ArticleMeta = {
  href: routes.howWeCrawl(),
  title: "How we crawl",
  description:
    "How makhzan’s crawler, makhzanbot, reads Egyptian shops’ public websites: what it reads, how to recognise and verify it, how slowly it goes, what we keep, and how to change any of it.",
  footer: "For shops",
};

export const PRIVACY: ArticleMeta = {
  href: routes.privacy(),
  title: "Privacy",
  description:
    "What makhzan keeps about you, why, and for how long. No account, no cookies of ours; a report's email is deleted 90 days after it is sent.",
  footer: "Legal",
  sitemap: { changeFrequency: "yearly", priority: 0.1 },
};

export const TERMS: ArticleMeta = {
  href: routes.terms(),
  title: "Terms of use",
  label: "Terms",
  description:
    "The terms for using makhzan: what it is, that its information can be out of date, that buying is between you and the shop, and how to use it fairly.",
  footer: "Legal",
  sitemap: { changeFrequency: "yearly", priority: 0.1 },
};

export const ARTICLES: readonly ArticleMeta[] = [
  ABOUT,
  HOW_WE_USE_AI,
  FOR_AI_ASSISTANTS,
  FAQ,
  CONTACT,
  FOR_SUPPLIERS,
  HOW_WE_CRAWL,
  PRIVACY,
  TERMS,
];

/** An article's name where articles are listed. */
export const articleLabel = (article: ArticleMeta): string => article.label ?? article.title;
