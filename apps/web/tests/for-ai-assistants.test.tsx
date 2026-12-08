/**
 * /for-ai-assistants: the MCP endpoint is filled from SITE_URL, every tool is
 * named, and a browser opening /mcp is sent here while MCP clients are not.
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ArticleLayout } from "@/components/article/article-layout";
import { agentsArticle, MCP_URL, SITE } from "@/lib/content/agents";
import { plainText, type Rich } from "@/lib/content/prose";
import { MCP_TOOLS } from "@/lib/llms";
import nextConfig from "../next.config";

const RICH: Rich[] = [
  ...agentsArticle.lead,
  ...agentsArticle.sections.flatMap((s) =>
    s.blocks.flatMap((b) =>
      b.kind === "ul" || b.kind === "ol" ? b.items : b.kind === "p" ? [b.text] : [],
    ),
  ),
];
const TEXT = RICH.map(plainText).join("\n");

describe("the for-ai-assistants copy", () => {
  it("names the endpoint on our own origin, filled by the page", () => {
    const origin = "https://makhzan.example";
    render(<ArticleLayout article={agentsArticle} fill={(t) => t.replaceAll(SITE, origin)} />);
    expect(screen.getAllByText(`${origin}/mcp`, { exact: false }).length).toBeGreaterThan(0);
    expect(document.body.textContent).not.toContain(SITE);
  });

  it("names every tool the server has", () => {
    for (const [name] of MCP_TOOLS) expect(TEXT).toContain(name);
  });

  it("gives Claude Code a command with the endpoint in it", () => {
    const snippets = agentsArticle.sections.flatMap((s) =>
      s.blocks.flatMap((b) => (b.kind === "snippet" ? [b.snippet] : [])),
    );
    expect(snippets).toContain(MCP_URL);
    expect(snippets).toContain(`claude mcp add --transport http makhzan ${MCP_URL}`);
  });
});

describe("opening /mcp in a browser", () => {
  it("redirects a request for HTML to the page, and nothing else", async () => {
    const redirects = await nextConfig.redirects!();
    const rule = redirects.find((r) => r.source === "/mcp")!;
    expect(rule.destination).toBe(agentsArticle.href);
    expect(rule.permanent).toBe(false);
    const accept = new RegExp(`^${rule.has![0].value}$`);
    expect(accept.test("text/html,application/xhtml+xml,*/*;q=0.8")).toBe(true);
    expect(accept.test("application/json, text/event-stream")).toBe(false);
  });
});
