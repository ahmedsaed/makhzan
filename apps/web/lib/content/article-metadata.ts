import type { Metadata } from "next";

import type { Article } from "@/lib/content/article";
import { pageMetadata } from "@/lib/metadata";

/** An article's <title>, description and canonical URL, from its registry entry. */
export function articleMetadata(article: Article): Metadata {
  return pageMetadata({
    title: article.title,
    description: article.description,
    path: article.href,
  });
}
