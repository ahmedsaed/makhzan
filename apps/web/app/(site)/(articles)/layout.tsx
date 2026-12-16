/**
 * Every static page of the site, and nothing else, lives in this route group
 * (the group's name is not in their URLs). Each renders ArticleLayout
 * (components/article) from its copy in lib/content and adds nothing to the
 * layout: docs/DESIGN.md, "Articles". tests/articles.test.tsx holds the rule.
 *
 * Rendered per request, not at build time, so canonical links and anything
 * else built from SITE_URL use the runtime's, not the build machine's.
 */
export const dynamic = "force-dynamic";

export default function ArticlesLayout({ children }: { children: React.ReactNode }) {
  return children;
}
