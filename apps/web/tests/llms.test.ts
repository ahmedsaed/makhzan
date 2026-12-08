import { describe, expect, it } from "vitest";

import { MCP_TOOLS, llmsTxt, mcpEnabled } from "@/lib/llms";

const ORIGIN = "https://makhzan.example";

describe("llms.txt", () => {
  it("opens with the site's name and a one-paragraph summary, as llmstxt.org lays it out", () => {
    const text = llmsTxt(ORIGIN, { mcp: false });
    expect(text.startsWith("# makhzan\n\n> ")).toBe(true);
    expect(text).toContain("sells nothing");
    expect(text).toContain(`[Departments](${ORIGIN}/departments)`);
  });

  it("names the MCP server and its tools only while it is switched on", () => {
    const on = llmsTxt(`${ORIGIN}/`, { mcp: true });
    expect(on).toContain(`[MCP server](${ORIGIN}/mcp)`);
    expect(on).toContain(`claude mcp add --transport http makhzan ${ORIGIN}/mcp`);
    for (const [name] of MCP_TOOLS) expect(on).toContain(`\`${name}\``);
    expect(llmsTxt(ORIGIN, { mcp: false })).not.toContain("/mcp");
  });

  it("never advertises the REST API", () => {
    const text = llmsTxt(ORIGIN, { mcp: true });
    expect(text).not.toMatch(/\/api|openapi/i);
  });

  it("reads the same switch as the mcp service", () => {
    expect(mcpEnabled("true")).toBe(true);
    expect(mcpEnabled("1")).toBe(true);
    expect(mcpEnabled("false")).toBe(false);
    expect(mcpEnabled(undefined)).toBe(false);
  });
});
