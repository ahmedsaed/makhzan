import type { Metadata } from "next";

import { ArticleLayout } from "@/components/article/article-layout";
import { articleMetadata } from "@/lib/content/article-metadata";
import { faqArticle, faqGroups, faqJsonLd } from "@/lib/content/faq";
import { jsonLdText } from "@/lib/product";
import { absoluteUrl } from "@/lib/site";

/** Questions people ask, with FAQPage structured data. Its copy is lib/content/faq.ts. */
export const metadata: Metadata = articleMetadata(faqArticle);

export default function FaqPage() {
  return (
    <>
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{
          __html: jsonLdText(faqJsonLd(faqGroups, absoluteUrl(faqArticle.href))),
        }}
      />
      <ArticleLayout article={faqArticle} />
    </>
  );
}
