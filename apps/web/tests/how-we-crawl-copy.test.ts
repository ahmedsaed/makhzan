/**
 * The /how-we-crawl copy, read as prose: each fact once, every in-page link
 * landing somewhere, and no claim the page cannot stand behind.
 */
import { describe, expect, it } from "vitest";

import { crawlArticle, crawlingContent, SECTION } from "@/lib/content/crawling";
import { routes } from "@/lib/routes";

/** Every prose string in the copy, leaving out text to copy as it is and link targets. */
function prose(value: unknown, key = ""): string[] {
  if (["snippet", "request", "block", "href"].includes(key)) return [];
  if (typeof value === "string") return [value];
  if (Array.isArray(value)) return value.flatMap((item) => prose(item));
  if (value && typeof value === "object") {
    return Object.entries(value).flatMap(([k, v]) => prose(v, k));
  }
  return [];
}

/** Every link target in the copy. */
function hrefs(value: unknown, key = ""): string[] {
  if (key === "href" && typeof value === "string") return [value];
  if (Array.isArray(value)) return value.flatMap((item) => hrefs(item));
  if (value && typeof value === "object") {
    return Object.entries(value).flatMap(([k, v]) => hrefs(v, k));
  }
  return [];
}

const TEXT = prose(crawlingContent).join("\n");
const keep = crawlArticle.sections.find((s) => s.id === SECTION.keep)!;

describe("the how-we-crawl copy", () => {
  it("states each sentence once", () => {
    const sentences = prose(crawlingContent)
      .flatMap((text) => text.split(/(?<=[.!?:])\s+/))
      .map((s) => s.trim().toLowerCase())
      .filter((s) => s.length > 25);
    const seen = new Set<string>();
    const repeated = sentences.filter((s) => (seen.has(s) ? true : (seen.add(s), false)));
    expect(repeated).toEqual([]);
  });

  it("points every in-page link at an id the page has", () => {
    const ids = new Set<string>([...Object.values(SECTION), "top"]);
    const local = hrefs(crawlingContent).filter((href) => href.startsWith("#"));
    expect(local.length).toBeGreaterThan(0);
    for (const href of local) expect(ids.has(href.slice(1)), href).toBe(true);
  });

  it("does not mention Cloudflare until the registration is settled", () => {
    expect(JSON.stringify(crawlingContent)).not.toMatch(/cloudflare/i);
  });

  it("lists the sections in page order, Crawler activity in its place", () => {
    expect(crawlArticle.sections.map((s) => s.id)).toEqual([
      SECTION.read,
      SECTION.verify,
      SECTION.robots,
      SECTION.pace,
      SECTION.keep,
      SECTION.activity,
      SECTION.suppliers,
      SECTION.contact,
    ]);
  });

  it("says nothing about a browser User-Agent: every shop is read as makhzanbot", () => {
    // The move ended 2026-11-18; the hedge stayed on the page until the rewrite.
    expect(TEXT).not.toMatch(/not yet moved|looks like a browser|been moved/i);
  });

  it("names product matching as the one thing AI does, and links the page that explains it", () => {
    // Written 2026-11-13, before AI matching went live, the page said AI might
    // sort categories or read out specifications. It does neither.
    const ai = keep.blocks.find(
      (b) => b.kind === "p" && JSON.stringify(b.text).includes("AI models ourselves"),
    );
    expect(ai).toBeDefined();
    const text = JSON.stringify(ai);
    expect(text).toContain("same product");
    expect(text).toContain(routes.howWeUseAi());
    expect(TEXT).not.toMatch(/sorting products into categories|reading out specifications/i);
  });
});
