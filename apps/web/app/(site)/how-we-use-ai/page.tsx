import type { Metadata } from "next";

import { ArticleLayout } from "@/components/article/article-layout";
import { aiArticle } from "@/lib/content/ai";
import { articleMetadata } from "@/lib/content/article-metadata";

/** How makhzan uses AI: an article (components/article), its copy in lib/content/ai.ts. */
export const metadata: Metadata = articleMetadata(aiArticle);

export default function HowWeUseAiPage() {
  return <ArticleLayout article={aiArticle} />;
}

/** Per request, so its canonical link uses the runtime SITE_URL (as /terms). */
export const dynamic = "force-dynamic";
