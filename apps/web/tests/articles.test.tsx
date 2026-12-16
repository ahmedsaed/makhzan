/**
 * The article system (lib/content/article.ts, components/article): every
 * registered article has copy, a route, unique anchors and contents that match
 * its sections, and the footer, sitemap and "More from makhzan" list them.
 *
 * And the rule that every static page is one (docs/DESIGN.md, "Articles"): a
 * static page anywhere else, or one that lays itself out, fails here.
 */
import { render, screen, within } from "@testing-library/react";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { ArticleLayout } from "@/components/article/article-layout";
import { SiteFooter } from "@/components/site-footer";
import { aboutArticle } from "@/lib/content/about";
import { agentsArticle } from "@/lib/content/agents";
import { aiArticle } from "@/lib/content/ai";
import { type Article, articleContents, articleIds } from "@/lib/content/article";
import { ARTICLES, articleLabel } from "@/lib/content/articles";
import { contactArticle } from "@/lib/content/contact";
import { crawlArticle } from "@/lib/content/crawling";
import { faqArticle } from "@/lib/content/faq";
import { privacyArticle } from "@/lib/content/privacy";
import { suppliersArticle } from "@/lib/content/supplier-requests";
import { termsArticle } from "@/lib/content/terms";

/** Every article's copy. A new article joins this list and the registry. */
const ALL: Article[] = [
  aboutArticle,
  aiArticle,
  agentsArticle,
  faqArticle,
  contactArticle,
  suppliersArticle,
  crawlArticle,
  privacyArticle,
  termsArticle,
];

const SITE = join(__dirname, "..", "app/(site)");
const GROUP = join(SITE, "(articles)");
/** The pages of `app/(site)` that are the catalogue, not static: a new folder
 *  beside them is either one of these or belongs in `(articles)`. */
const CATALOGUE = ["departments", "products", "search", "shops"];

const folders = (path: string) =>
  readdirSync(path, { withFileTypes: true })
    .filter((entry) => entry.isDirectory())
    .map((entry) => entry.name)
    .sort();

describe("every static page is an article", () => {
  it("lives in the (articles) group, with an entry in the registry", () => {
    expect(folders(SITE).filter((name) => !/^[(@]/.test(name))).toEqual(CATALOGUE);
    expect(folders(SITE).filter((name) => name.startsWith("("))).toEqual(["(articles)"]);
    expect(folders(GROUP)).toEqual(ARTICLES.map((a) => a.href.slice(1)).sort());
  });

  it.each(folders(GROUP))("%s is drawn by ArticleLayout, with no layout of its own", (name) => {
    const page = readFileSync(join(GROUP, name, "page.tsx"), "utf8");
    expect(page).toContain("<ArticleLayout");
    expect(page).toContain("articleMetadata(");
    expect(page).not.toMatch(/components\/section|<h1|<main/);
  });
});

describe("the article registry", () => {
  it("has copy for every registered article, and an entry for every article's copy", () => {
    expect(ALL.map((a) => a.href)).toEqual(ARTICLES.map((a) => a.href));
    for (const article of ALL) {
      const meta = ARTICLES.find((a) => a.href === article.href)!;
      expect(article.title).toBe(meta.title);
      expect(article.description).toBe(meta.description);
    }
  });

  it("gives every article a route of its own", () => {
    for (const { href } of ARTICLES) {
      expect(existsSync(join(GROUP, href, "page.tsx")), href).toBe(true);
    }
  });

  it("lists every article in the footer, under its group", () => {
    render(<SiteFooter />);
    for (const article of ARTICLES) {
      const list = screen.getByRole("list", { name: article.footer });
      expect(within(list).getByRole("link", { name: articleLabel(article) })).toHaveAttribute(
        "href",
        article.href,
      );
    }
  });
});

describe.each(ALL.map((a) => [a.href, a] as const))("the article %s", (_, article) => {
  it("has unique, linkable anchors", () => {
    const ids = articleIds(article);
    expect(new Set(ids).size).toBe(ids.length);
    for (const id of ids) expect(id).toMatch(/^[a-z][a-z-]*[a-z]$/);
    expect(ids).not.toContain("top");
  });

  it("says when it was last updated", () => {
    expect(article.updated).toMatch(/^\d{1,2} [A-Z][a-z]+ \d{4}$/);
  });

  it("lists its sections in its contents, in order, and every link lands", async () => {
    render(<ArticleLayout article={article} />);
    const nav = screen.getByRole("navigation", { name: "On this page" });
    const links = within(nav).getAllByRole("link");
    expect(links.map((a) => [a.textContent, a.getAttribute("href")])).toEqual(
      articleContents(article).map((c) => [c.label, c.href]),
    );
    expect(articleContents(article).map((c) => c.href)).toEqual(
      article.sections.map((s) => `#${s.id}`),
    );
  });

  it("has one h1, its heading", () => {
    render(<ArticleLayout article={article} />);
    expect(screen.getAllByRole("heading", { level: 1 }).map((h) => h.textContent)).toEqual([
      article.heading ?? article.title,
    ]);
  });

  it("links the rest of its group at its foot, and not itself", () => {
    render(<ArticleLayout article={article} />);
    const more = screen.getByRole("navigation", { name: "More from makhzan" });
    expect(
      within(more)
        .getAllByRole("link")
        .map((a) => a.getAttribute("href")),
    ).toEqual(
      ARTICLES.filter((a) => a.footer === article.footer && a.href !== article.href).map(
        (a) => a.href,
      ),
    );
  });
});
