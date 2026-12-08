/**
 * The article system (lib/content/article.ts, components/article): every
 * registered article has copy, a route, unique anchors and contents that match
 * its sections, and the footer, sitemap and "More from makhzan" list them all.
 */
import { render, screen, within } from "@testing-library/react";
import { existsSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { ArticleLayout } from "@/components/article/article-layout";
import { SiteFooter } from "@/components/site-footer";
import { agentsArticle } from "@/lib/content/agents";
import { aiArticle } from "@/lib/content/ai";
import { type Article, articleContents, articleIds } from "@/lib/content/article";
import { ARTICLES } from "@/lib/content/articles";
import { crawlArticle } from "@/lib/content/crawling";

/** Every article's copy. A new article joins this list and the registry. */
const ALL: Article[] = [crawlArticle, aiArticle, agentsArticle];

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
      expect(existsSync(join(__dirname, "..", "app/(site)", href, "page.tsx")), href).toBe(true);
    }
  });

  it("lists every article in the footer, under its group", () => {
    render(<SiteFooter />);
    for (const article of ARTICLES) {
      const list = screen.getByRole("list", { name: article.footer });
      expect(within(list).getByRole("link", { name: article.title })).toHaveAttribute(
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

  it("links every other article at its foot, and not itself", () => {
    render(<ArticleLayout article={article} />);
    const more = screen.getByRole("navigation", { name: "More from makhzan" });
    expect(
      within(more)
        .getAllByRole("link")
        .map((a) => a.getAttribute("href")),
    ).toEqual(ARTICLES.filter((a) => a.href !== article.href).map((a) => a.href));
  });
});
