import type { Metadata } from "next";

import { ARTICLE_LEAD, ArticleLayout } from "@/components/article/article-layout";
import { fetchCategories, fetchStats } from "@/lib/api";
import { aboutArticle, CATALOGUE_SLOT, catalogueLine } from "@/lib/content/about";
import { articleMetadata } from "@/lib/content/article-metadata";
import { departmentsFrom } from "@/lib/departments";

/** How long About waits for each count before it falls back to words. */
const ABOUT_FETCH_TIMEOUT_MS = 3000;

export const metadata: Metadata = articleMetadata(aboutArticle);

/**
 * What makhzan is, for a visitor who wonders. The copy is lib/content/about.ts.
 *
 * Its one fetch is the catalogue's size, and it fails soft: with the API down
 * the line falls back to words and the rest of the page is unchanged. Both
 * reads go through lib/api.ts's data cache (five minutes, like the home
 * page's totals), so a busy About page asks the API at most once in five
 * minutes, though the page itself renders per request for its canonical link.
 * Each read gives up after ABOUT_FETCH_TIMEOUT_MS, so a hung API with an empty
 * cache costs the page a few seconds and the fixed wording, never the page.
 */
export default async function AboutPage() {
  const [stats, categories] = await Promise.all([
    fetchStats({ timeoutMs: ABOUT_FETCH_TIMEOUT_MS }).catch(() => null),
    fetchCategories(undefined, { timeoutMs: ABOUT_FETCH_TIMEOUT_MS }).catch(() => null),
  ]);
  const departments = categories
    ? departmentsFrom(categories).filter((department) => department.count > 0).length
    : null;

  return (
    <ArticleLayout
      article={aboutArticle}
      slots={{
        [CATALOGUE_SLOT]: (
          <p data-catalogue-size className={ARTICLE_LEAD}>
            {catalogueLine(stats, departments)}
          </p>
        ),
      }}
    />
  );
}
