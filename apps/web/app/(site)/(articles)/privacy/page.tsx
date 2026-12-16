import type { Metadata } from "next";

import { ArticleLayout } from "@/components/article/article-layout";
import { articleMetadata } from "@/lib/content/article-metadata";
import { privacyArticle } from "@/lib/content/privacy";

/** What makhzan keeps about visitors (Egypt's PDPL). Its copy is lib/content/privacy.ts. */
export const metadata: Metadata = articleMetadata(privacyArticle);

export default function PrivacyPage() {
  return <ArticleLayout article={privacyArticle} />;
}
