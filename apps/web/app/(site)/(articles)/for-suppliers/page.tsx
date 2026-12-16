import type { Metadata } from "next";

import { ArticleLayout } from "@/components/article/article-layout";
import { articleMetadata } from "@/lib/content/article-metadata";
import { suppliersArticle } from "@/lib/content/supplier-requests";

/** What a shop owner can ask of us. Its copy is lib/content/supplier-requests.ts. */
export const metadata: Metadata = articleMetadata(suppliersArticle);

export default function ForSuppliersPage() {
  return <ArticleLayout article={suppliersArticle} />;
}
