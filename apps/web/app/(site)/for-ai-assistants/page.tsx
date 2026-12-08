import type { Metadata } from "next";

import { ArticleLayout } from "@/components/article/article-layout";
import { agentsArticle, SITE } from "@/lib/content/agents";
import { articleMetadata } from "@/lib/content/article-metadata";
import { siteUrl } from "@/lib/site";

/**
 * makhzan's MCP server, for people connecting an assistant and for developers:
 * an article (components/article), its copy in lib/content/agents.ts. A
 * browser that opens /mcp itself is sent here (next.config.ts).
 */
export const metadata: Metadata = articleMetadata(agentsArticle);

export default function ForAiAssistantsPage() {
  // The copy names the endpoint as `{site}/mcp`; filled from SITE_URL so one image serves any host.
  const origin = siteUrl().origin;
  return <ArticleLayout article={agentsArticle} fill={(text) => text.replaceAll(SITE, origin)} />;
}

/** Per request, so the endpoint and canonical link use the runtime SITE_URL (as /how-we-crawl). */
export const dynamic = "force-dynamic";
