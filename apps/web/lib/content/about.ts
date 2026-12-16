/**
 * The about page's copy (/about): what makhzan is, how it works, who pays and
 * who runs it.
 *
 * Every claim here is held true elsewhere, and must change with it: the
 * weekly pass and one request at a time (lib/content/crawling.ts, the
 * worker's pacing); keeping uncertain matches apart and most products having
 * one shop (CLAUDE.md grouping, docs/DESIGN.md's 98.6%); no cart, payment or
 * delivery (docs/PLAN.md); free, no ads, nobody pays to appear or rank
 * (/for-suppliers); results ordered by relevance or the visitor's sort, never
 * by payment (the search API, the owner's promise of November 2026); AI
 * matching, linked from step 2 (lib/content/ai.ts, /how-we-use-ai).
 *
 * The one live line is the catalogue's size (`catalogueLine`), from the API's
 * totals; without them it falls back to words, never to a zero.
 */
import type { Stats } from "@/lib/api";
import type { Article, ArticleBlock, ArticleSection } from "@/lib/content/article";
import { ABOUT } from "@/lib/content/articles";
import { HELLO_EMAIL } from "@/lib/content/contact";
import type { Rich } from "@/lib/content/prose";
import { plural } from "@/lib/format";
import { routes } from "@/lib/routes";

const p = (...text: Rich): ArticleBlock => ({ kind: "p", text });

/** What the about page says of the catalogue's size when the API cannot say. */
export const CATALOGUE_FALLBACK = "It lists products from shops across Egypt.";

/**
 * "Today: 57,207 products from 8 shops in 16 departments." from the API's
 * totals and the number of departments with products in them. A department
 * count it could not get is left out; totals it could not get, or that read
 * zero (an empty or broken index, not an empty Egypt), give the fallback.
 */
export function catalogueLine(stats: Stats | null, departments: number | null): string {
  if (!stats || !(stats.products > 0) || !(stats.suppliers > 0)) return CATALOGUE_FALLBACK;
  const where = departments && departments > 0 ? ` in ${plural(departments, "department")}` : "";
  return `Today: ${plural(stats.products, "product")} from ${plural(stats.suppliers, "shop")}${where}.`;
}

/** The lead's live line, filled by the page with `catalogueLine`. */
export const CATALOGUE_SLOT = "catalogue";

const sections: ArticleSection[] = [
  {
    id: "why",
    title: "Why it exists",
    blocks: [
      p(
        "Parts and materials in Egypt are spread across many shops, each with its own website and its own search. Finding one sensor, fitting or breaker can mean opening shop after shop. makhzan puts their public catalogues into one search, so you can see who has it, then buy it from them.",
      ),
    ],
  },
  {
    id: "how",
    title: "How it works",
    blocks: [
      {
        kind: "steps",
        items: [
          {
            title: "We read shops’ public catalogues",
            text: [
              "Our crawler reads the same public pages any visitor sees, obeys each shop’s robots.txt, and sends one request at a time. A full pass over every shop takes about a week. ",
              { link: "How we crawl", href: routes.howWeCrawl() },
            ],
          },
          {
            title: "We match the same product across shops",
            text: [
              "When several shops sell the same part, one page shows all their offers side by side. When we are not sure two listings are the same thing, we keep them apart: fewer shops on a page is better than a price range that is not real. Most products are sold by one listed shop. ",
              { link: "How we use AI", href: routes.howWeUseAi() },
            ],
          },
          {
            title: "You go to the shop",
            text: [
              "Every offer links to the shop’s own page. makhzan has no cart, takes no payment and delivers nothing: you buy from the shop and deal with them directly.",
            ],
          },
        ],
      },
      p(
        "Prices and stock come from the shops’ sites and can change after we read them. Every offer says when it was checked; confirm on the shop’s site before you buy.",
      ),
    ],
  },
  {
    id: "money",
    title: "Who pays",
    blocks: [
      {
        kind: "callout",
        text: "makhzan is free, shows no ads, and no shop pays to be listed or to rank higher.",
      },
      p(
        "Results are ordered by how well they match what you searched, or by the sort you choose, never by payment.",
      ),
    ],
  },
  {
    id: "who",
    title: "Who runs it",
    blocks: [
      p(
        "makhzan is made and run by ",
        { link: "Merope", href: "https://merope.dev" },
        ". To get in touch, see ",
        { link: "Contact", href: routes.contact() },
        ", or write to ",
        { email: HELLO_EMAIL },
        ".",
      ),
    ],
  },
  {
    id: "shops",
    title: "If you run a shop",
    blocks: [
      p(
        "You decide whether your shop is on makhzan. You can ask to be removed, added or corrected, and see exactly how we read your site.",
      ),
      {
        kind: "links",
        items: [
          { label: "For suppliers", href: routes.forSuppliers() },
          { label: "How we crawl", href: routes.howWeCrawl() },
        ],
      },
    ],
  },
];

export const aboutArticle: Article = {
  ...ABOUT,
  updated: "8 December 2026",
  lead: [
    [
      "makhzan is a directory of Egyptian hardware and electronics shops. Search once, and see what shops across Egypt list on their own websites: the price, whether it is in stock, and when we last checked.",
    ],
    { slot: CATALOGUE_SLOT },
  ],
  sections,
};
