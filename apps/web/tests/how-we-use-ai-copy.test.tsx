/**
 * The /how-we-use-ai copy, read as prose: each fact once, the badge named in
 * its own words, and nothing about where the models run beyond "machines we
 * own".
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Article } from "@/lib/content/article";
import { AI_DEPARTMENTS, aiArticle, aiArticleFor, computerHardwareChecks } from "@/lib/content/ai";
import { HELLO_EMAIL } from "@/lib/content/contact";
import { hrefsOf, plainText, type Rich } from "@/lib/content/prose";
import { REASONS } from "@/lib/report";
import { routes } from "@/lib/routes";
import { AI_TITLE } from "@/lib/shop-view";

const ELECTRONICS_ONLY = aiArticleFor(["electronics"]);
const WITH_HARDWARE = aiArticleFor(["electronics", "computer-hardware"]);

function richOf(article: Article): Rich[] {
  return [
    ...article.lead,
    ...article.sections.flatMap((s) =>
      s.blocks.flatMap((b) =>
        b.kind === "ul" || b.kind === "ol"
          ? b.items
          : b.kind === "p" || b.kind === "quote"
            ? [b.text]
            : [],
      ),
    ),
  ];
}

function textOf(article: Article): string {
  return [...article.sections.map((s) => s.title), ...richOf(article).map(plainText)].join("\n");
}

const CHECKS = computerHardwareChecks.kind === "p" ? plainText(computerHardwareChecks.text) : "";

/** `policy.DOMAINS`, read from the Python source: the departments the pipeline serves. */
function policyDomains(): string[] {
  const source = readFileSync(
    join(__dirname, "../../../packages/schemas/makhzan_schemas/ai/policy.py"),
    "utf8",
  );
  const found = source.match(/^DOMAINS: tuple\[str, \.\.\.\] = \(([^)]*)\)/m);
  expect(found, "policy.DOMAINS not found in policy.py").not.toBeNull();
  return [...found![1].matchAll(/"([^"]+)"/g)].map((m) => m[1]);
}

describe("which departments the page says AI matching serves", () => {
  it("is exactly policy.DOMAINS, so the page never claims one the pipeline does not serve", () => {
    expect([...AI_DEPARTMENTS]).toEqual(policyDomains());
  });

  it("says nothing of computer hardware while the pipeline does not serve it", () => {
    expect(textOf(ELECTRONICS_ONLY)).not.toMatch(/computer hardware/i);
    expect(textOf(ELECTRONICS_ONLY)).toContain("Electronics only.");
    if (!AI_DEPARTMENTS.includes("computer-hardware")) expect(aiArticle).toEqual(ELECTRONICS_ONLY);
  });

  it("names both departments, their own checks and computer hardware's, once it is served", () => {
    const text = textOf(WITH_HARDWARE);
    expect(text).toContain("AI matching runs in electronics and computer hardware.");
    expect(text).not.toContain("Electronics only.");
    expect(text).toContain("each department has its own checks");
    expect(text).toContain("never compared across departments");
    expect(text).toContain(CHECKS);
    for (const check of [
      /colour/,
      /boxed and one sold as a tray/,
      /capacity/,
      /wattage/,
      /bundle/,
      /UK plug and an EU one/,
      /two laptop models with the same specifications/,
      /several capacities or colours on one page is left out/,
    ]) {
      expect(CHECKS).toMatch(check);
    }
  });

  it("has no copy for a department it was not written for", () => {
    expect(() => aiArticleFor(["electronics", "tools"])).toThrow(/no copy/);
    expect(() => aiArticleFor(["computer-hardware"])).toThrow(/no copy/);
  });
});

describe.each([
  ["electronics only", ELECTRONICS_ONLY],
  ["with computer hardware", WITH_HARDWARE],
])("the how-we-use-ai copy, %s", (_, article) => {
  const rich = richOf(article);
  const text = textOf(article);

  it("states each sentence once", () => {
    const sentences = rich
      .map(plainText)
      .flatMap((t) => t.split(/(?<=[.!?:])\s+/))
      .map((s) => s.trim().toLowerCase())
      .filter((s) => s.length > 25);
    const seen = new Set<string>();
    const repeated = sentences.filter((s) => (seen.has(s) ? true : (seen.add(s), false)));
    expect(repeated).toEqual([]);
  });

  it("names the badge and the report reason in the words the site shows", () => {
    expect(text).toContain(AI_TITLE);
    expect(text).toContain(REASONS.find((r) => r.key === "offers_not_same")!.title);
  });

  it("says AI matching serves electronics, so a second department forces a review", () => {
    expect(text).toMatch(/electronics/);
  });

  it("names no host, address, network or hardware the models run on", () => {
    // Computer hardware's checks name processors and graphics chips as products sold.
    expect(CHECKS).not.toMatch(/\brun|model(?:s)? (?:sit|live)|tailscale|broker|server/i);
    const own = text.replaceAll(CHECKS, "");
    expect(own).not.toMatch(
      /tailscale|broker|home server|\bgpu\b|graphics card|\bcpu\b|processor/i,
    );
    expect(own).not.toMatch(/\b\d{1,3}(?:\.\d{1,3}){3}\b/);
    expect(own).not.toMatch(/[0-9a-f]{1,4}(?::[0-9a-f]{0,4}){3,}/i);
    expect(own.replaceAll(HELLO_EMAIL, "")).not.toMatch(/\b[\w-]+\.(?:dev|net|com|io|org)\b/);
    expect(own).not.toMatch(/cloudflare/i);
  });

  it("makes no promise about training or fine-tuning our own models", () => {
    // We will train and fine-tune models; the page must not say otherwise.
    expect(text).not.toMatch(/(?:not|never) (?:be )?(?:trained|fine-tuned)/i);
    expect(text).not.toMatch(/used only to show/i);
  });

  it("links how we crawl, contact and the general address, and nothing else", () => {
    const hrefs = new Set(rich.flatMap(hrefsOf));
    expect(hrefs).toEqual(
      new Set([routes.howWeCrawl(), routes.contact(), `mailto:${HELLO_EMAIL}`]),
    );
  });

  it("gives every section a unique, linkable id", () => {
    const ids = article.sections.map((s) => s.id);
    expect(new Set(ids).size).toBe(ids.length);
    for (const id of ids) expect(id).toMatch(/^[a-z][a-z-]*[a-z]$/);
  });
});

describe("the how-we-use-ai page", () => {
  it("renders its heading, sections and the rules as a quotation", async () => {
    const { default: HowWeUseAiPage } = await import("@/app/(site)/how-we-use-ai/page");
    const { container } = render(<HowWeUseAiPage />);
    expect(screen.getByRole("heading", { level: 1, name: aiArticle.title })).toBeVisible();
    for (const section of aiArticle.sections) {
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

  it("renders computer hardware's copy the same way once it is served", async () => {
    const { ArticleLayout } = await import("@/components/article/article-layout");
    const { container } = render(<ArticleLayout article={WITH_HARDWARE} />);
    const pipeline = container.querySelector("#pipeline") as HTMLElement;
    expect(pipeline).toHaveTextContent("Computer hardware has checks of its own");
    expect(container.querySelector("#limits")).toHaveTextContent("Two departments.");
  });
});
