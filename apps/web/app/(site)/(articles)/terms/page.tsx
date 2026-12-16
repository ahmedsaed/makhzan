import type { Metadata } from "next";

import { ArticleLayout } from "@/components/article/article-layout";
import { articleMetadata } from "@/lib/content/article-metadata";
import { termsArticle } from "@/lib/content/terms";

/** The terms of use. Their copy is lib/content/terms.ts. */
export const metadata: Metadata = articleMetadata(termsArticle);

export default function TermsPage() {
  return <ArticleLayout article={termsArticle} />;
}
