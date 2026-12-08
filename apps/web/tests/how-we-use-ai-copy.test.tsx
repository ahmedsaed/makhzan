/**
 * The /how-we-use-ai copy, read as prose: each fact once, the badge named in
 * its own words, and nothing about where the models run beyond "machines we
 * own".
 */
import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { aiArticle } from "@/lib/content/ai";
import { HELLO_EMAIL } from "@/lib/content/contact";
import { hrefsOf, plainText, type Rich } from "@/lib/content/prose";
import { REASONS } from "@/lib/report";
import { routes } from "@/lib/routes";
import { AI_TITLE } from "@/lib/shop-view";

const { lead: aiLead, sections: aiSections } = aiArticle;
const RICH: Rich[] = [
  ...aiLead,
  ...aiSections.flatMap((s) =>
    s.blocks.flatMap((b) =>
      b.kind === "ul" || b.kind === "ol"
        ? b.items
        : b.kind === "p" || b.kind === "quote"
          ? [b.text]
          : [],
    ),
  ),
];
const TEXT = [...aiSections.map((s) => s.title), ...RICH.map(plainText)].join("\n");

describe("the how-we-use-ai copy", () => {
  it("states each sentence once", () => {
    const sentences = RICH.map(plainText)
      .flatMap((text) => text.split(/(?<=[.!?:])\s+/))
      .map((s) => s.trim().toLowerCase())
      .filter((s) => s.length > 25);
    const seen = new Set<string>();
    const repeated = sentences.filter((s) => (seen.has(s) ? true : (seen.add(s), false)));
    expect(repeated).toEqual([]);
  });

  it("names the badge and the report reason in the words the site shows", () => {
    expect(TEXT).toContain(AI_TITLE);
    expect(TEXT).toContain(REASONS.find((r) => r.key === "offers_not_same")!.title);
  });

  it("says AI matching serves electronics, so a second department forces a review", () => {
    expect(TEXT).toMatch(/electronics/);
  });

  it("names no host, address, network or hardware the models run on", () => {
    expect(TEXT).not.toMatch(
      /tailscale|broker|home server|\bgpu\b|graphics card|\bcpu\b|processor/i,
    );
    expect(TEXT).not.toMatch(/\b\d{1,3}(?:\.\d{1,3}){3}\b/);
    expect(TEXT).not.toMatch(/[0-9a-f]{1,4}(?::[0-9a-f]{0,4}){3,}/i);
    expect(TEXT.replaceAll(HELLO_EMAIL, "")).not.toMatch(/\b[\w-]+\.(?:dev|net|com|io|org)\b/);
    expect(TEXT).not.toMatch(/cloudflare/i);
  });

  it("makes no promise about training or fine-tuning our own models", () => {
    // We will train and fine-tune models; the page must not say otherwise.
    expect(TEXT).not.toMatch(/(?:not|never) (?:be )?(?:trained|fine-tuned)/i);
    expect(TEXT).not.toMatch(/used only to show/i);
  });

  it("links how we crawl, contact and the general address, and nothing else", () => {
    const hrefs = new Set(RICH.flatMap(hrefsOf));
    expect(hrefs).toEqual(
      new Set([routes.howWeCrawl(), routes.contact(), `mailto:${HELLO_EMAIL}`]),
    );
  });

  it("gives every section a unique, linkable id", () => {
    const ids = aiSections.map((s) => s.id);
    expect(new Set(ids).size).toBe(ids.length);
    for (const id of ids) expect(id).toMatch(/^[a-z][a-z-]*[a-z]$/);
  });
});

describe("the how-we-use-ai page", () => {
  it("renders its heading, sections and the rules as a quotation", async () => {
    const { default: HowWeUseAiPage } = await import("@/app/(site)/how-we-use-ai/page");
    const { container } = render(<HowWeUseAiPage />);
    expect(screen.getByRole("heading", { level: 1, name: aiArticle.title })).toBeVisible();
    for (const section of aiSections) {
      expect(screen.getByRole("heading", { level: 2, name: section.title })).toBeVisible();
    }
    expect(container.querySelector("blockquote")).toHaveTextContent(
      "unless a stated fact contradicts",
    );
    const notAi = container.querySelector("#not-ai") as HTMLElement;
    expect(within(notAi).getByRole("link", { name: "How we crawl" })).toHaveAttribute(
      "href",
      "/how-we-crawl",
    );
  });
});
