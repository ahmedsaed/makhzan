import type { Metadata } from "next";

import { ContentPage, ContentSection, Paragraph } from "@/components/content-page";
import { Prose } from "@/components/prose";
import { AI_DESCRIPTION, AI_PAGE_TITLE, aiLead, aiSections, type AiBlock } from "@/lib/content/ai";
import { pageMetadata } from "@/lib/metadata";
import { routes } from "@/lib/routes";

export const metadata: Metadata = pageMetadata({
  title: AI_PAGE_TITLE,
  description: AI_DESCRIPTION,
  path: routes.howWeUseAi(),
});

/**
 * How makhzan uses AI: one job, product matching, explained in full. Laid out
 * as /terms; the copy is lib/content/ai.ts. Fetches nothing.
 */
export default function HowWeUseAiPage() {
  return (
    <ContentPage title={AI_PAGE_TITLE}>
      {aiLead.map((parts, i) => (
        <Paragraph key={i} parts={parts} />
      ))}
      {aiSections.map((section) => (
        <ContentSection key={section.id} id={section.id} title={section.title}>
          {section.blocks.map((block, i) => (
            <Block key={i} block={block} />
          ))}
        </ContentSection>
      ))}
    </ContentPage>
  );
}

function Block({ block }: { block: AiBlock }) {
  if (block.kind === "p") return <Paragraph parts={block.text} />;
  if (block.kind === "quote") {
    return (
      <blockquote className="mt-3 border-s-2 border-line ps-4 text-[15px] leading-relaxed text-ink-2">
        <Prose parts={block.text} />
      </blockquote>
    );
  }
  return (
    <ul className="mt-3 flex list-disc flex-col gap-1.5 ps-5 text-[15px] leading-relaxed text-ink-2">
      {block.items.map((item, i) => (
        <li key={i}>
          <Prose parts={item} />
        </li>
      ))}
    </ul>
  );
}

/** Per request, so its canonical link uses the runtime SITE_URL (as /terms). */
export const dynamic = "force-dynamic";
