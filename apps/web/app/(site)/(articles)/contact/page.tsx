import type { Metadata } from "next";

import { ArticleLayout } from "@/components/article/article-layout";
import { articleMetadata } from "@/lib/content/article-metadata";
import { contactArticle } from "@/lib/content/contact";

/** Which way reaches us for what: no form and no endpoint. Its copy is lib/content/contact.ts. */
export const metadata: Metadata = articleMetadata(contactArticle);

export default function ContactPage() {
  return <ArticleLayout article={contactArticle} />;
}
