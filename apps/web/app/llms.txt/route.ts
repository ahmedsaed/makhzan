import { llmsTxt, mcpEnabled } from "@/lib/llms";
import { siteUrl } from "@/lib/site";

/** /llms.txt: what the site is, for AI assistants and coding agents (lib/llms.ts). */
export function GET() {
  return new Response(llmsTxt(siteUrl().origin, { mcp: mcpEnabled() }), {
    headers: {
      "content-type": "text/plain; charset=utf-8",
      "cache-control": "public, max-age=3600",
    },
  });
}

/** SITE_URL and MCP_ENABLED are read when the file is requested, not baked in at build. */
export const dynamic = "force-dynamic";
