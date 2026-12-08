import { Fragment, type ReactNode } from "react";

import { Link } from "@/components/link";
import { Prose } from "@/components/prose";
import { Container } from "@/components/section";
import {
  type Article,
  type ArticleBlock,
  type ArticleSection as Section,
  articleContents,
} from "@/lib/content/article";
import { ARTICLES } from "@/lib/content/articles";
import type { Rich } from "@/lib/content/prose";
import { cn } from "@/lib/utils";

import { Contents } from "./contents";
import { Snippet } from "./snippet";

/** What a page gives an article that its copy cannot hold. */
export type ArticleExtras = {
  /** Live parts, by the name a `slot` block or section names. */
  slots?: Record<string, ReactNode>;
  /** Applied to every string of the copy and every snippet (the runtime origin for `{site}`). */
  fill?: (text: string) => string;
};

const BODY = "text-[15px] leading-relaxed text-ink-2";
/** Clear of the sticky contents row on a phone; a little air above from `lg`. */
export const ARTICLE_ANCHOR = "scroll-mt-[72px] lg:scroll-mt-6";
const same = (text: string) => text;

/**
 * An article (lib/content/article.ts): the contents rail beside one 48 rem
 * reading column holding the h1, when it was last updated, the lead, the
 * sections in order, and links to the other articles. Server-rendered and
 * whole without JavaScript; only the rail's marking and the copy buttons need it.
 */
export function ArticleLayout({
  article,
  slots = {},
  fill = same,
}: { article: Article } & ArticleExtras) {
  return (
    <Container className="py-7 pb-16">
      <div
        id="top"
        className="grid grid-cols-[minmax(0,1fr)] gap-6 lg:grid-cols-[13rem_minmax(0,48rem)] lg:justify-center lg:gap-12"
      >
        <Contents items={articleContents(article)} />
        <article className="min-w-0">
          <h1 className="text-[clamp(28px,5vw,36px)] leading-tight">{article.title}</h1>
          <p className="mt-1.5 text-sm text-ink-2">Last updated {article.updated}</p>
          {article.lead.map((parts, i) => (
            <p key={i} className="mt-3 max-w-[40rem] text-[17px] leading-relaxed text-ink">
              <Prose parts={filled(parts, fill)} />
            </p>
          ))}
          {article.sections.map((section) =>
            section.slot ? (
              <Fragment key={section.id}>{slots[section.slot] ?? null}</Fragment>
            ) : (
              <ArticleSection key={section.id} section={section} slots={slots} fill={fill} />
            ),
          )}
          <MoreArticles current={article.href} />
        </article>
      </div>
    </Container>
  );
}

export function ArticleSection({
  section,
  slots = {},
  fill = same,
}: { section: Section } & ArticleExtras) {
  return (
    <section
      id={section.id}
      aria-labelledby={`${section.id}-heading`}
      className={cn("pt-9", ARTICLE_ANCHOR)}
    >
      <h2 id={`${section.id}-heading`} className="text-[22px] text-ink">
        {section.title}
      </h2>
      <ArticleBlocks blocks={section.blocks} slots={slots} fill={fill} />
    </section>
  );
}

export function ArticleBlocks({
  blocks,
  slots = {},
  fill = same,
}: { blocks: ArticleBlock[] } & ArticleExtras) {
  return (
    <>
      {blocks.map((block, i) => (
        <Block key={i} block={block} slots={slots} fill={fill} />
      ))}
    </>
  );
}

/** `fill` applied wherever a paragraph's text can carry it. */
function filled(parts: Rich, fill: (text: string) => string): Rich {
  return parts.map((part) => {
    if (typeof part === "string") return fill(part);
    if ("mono" in part) return { mono: fill(part.mono) };
    return part;
  });
}

function Block({
  block,
  slots,
  fill,
}: {
  block: ArticleBlock;
  slots: Record<string, ReactNode>;
  fill: (text: string) => string;
}) {
  switch (block.kind) {
    case "p":
      return (
        <p id={block.id} className={cn("mt-3", BODY, block.id && ARTICLE_ANCHOR)}>
          <Prose parts={filled(block.text, fill)} />
        </p>
      );
    case "ul":
    case "ol": {
      const List = block.kind;
      return (
        <List
          className={cn(
            "mt-3 flex flex-col gap-1.5 ps-5",
            block.kind === "ul" ? "list-disc" : "list-decimal",
            BODY,
          )}
        >
          {block.items.map((item, i) => (
            <li key={i}>
              <Prose parts={filled(item, fill)} />
            </li>
          ))}
        </List>
      );
    }
    case "quote":
      return (
        <blockquote className={cn("mt-3 border-s-2 border-line ps-4", BODY)}>
          <Prose parts={filled(block.text, fill)} />
        </blockquote>
      );
    case "h3":
      return (
        <h3 id={block.id} className={cn("mt-6 text-base text-ink", ARTICLE_ANCHOR)}>
          {block.title}
        </h3>
      );
    case "snippet":
      return <Snippet text={fill(block.snippet)} name={block.name} />;
    case "slot":
      return <>{slots[block.name] ?? null}</>;
  }
}

/** The other articles, at the foot of each: title and description. */
export function MoreArticles({ current }: { current: string }) {
  const others = ARTICLES.filter((a) => a.href !== current);
  if (others.length === 0) return null;
  return (
    <nav aria-labelledby="more-articles" className="mt-12 border-t border-line pt-6">
      <h2 id="more-articles" className="text-lg text-ink">
        More from makhzan
      </h2>
      <ul className="mt-3 flex flex-col gap-3">
        {others.map((a) => (
          <li key={a.href}>
            <Link
              href={a.href}
              className="block rounded-card border border-line bg-surface p-4 hover:border-line-strong"
            >
              <span className="block font-semibold text-link">{a.title}</span>
              <span className="mt-1 block text-sm leading-relaxed text-ink-2">{a.description}</span>
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}
