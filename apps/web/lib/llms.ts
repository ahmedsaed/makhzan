/**
 * /llms.txt (llmstxt.org): a short, plain description of the site for coding
 * agents and AI assistants, with where to start and how to connect an agent.
 * Served by app/llms.txt/route.ts; built here so the unit tests read it.
 *
 * A community proposal, not a standard, and few fetchers read it; it is cheap,
 * and the readers it does have (coding agents) are the ones looking for "how do
 * I connect". The MCP server is named only while it is switched on
 * (`MCP_ENABLED`, the same flag the mcp service reads), so the file never
 * points at an endpoint that answers 503. The REST API under /api is the web
 * app's own backend, not an interface for others, and is not mentioned.
 */
import { CONTENT_SIGNAL } from "@/lib/robots";
import { STALE_AFTER_DAYS } from "@/lib/freshness";

export const MCP_TOOLS = [
  ["search_products", "search by part number, name or brand; lowest price, shops, stock"],
  ["get_product", "one product's offers: each shop's price, stock and link"],
  ["list_categories", "departments and categories, with product counts"],
  ["list_shops", "the shops makhzan lists"],
  ["get_shop", "one shop's contact details, address and opening hours"],
] as const;

export function mcpEnabled(value: string | undefined = process.env.MCP_ENABLED): boolean {
  return ["1", "true", "yes", "on"].includes((value ?? "").trim().toLowerCase());
}

export function llmsTxt(origin: string, { mcp }: { mcp: boolean }): string {
  const site = origin.replace(/\/+$/, "");
  const lines = [
    "# makhzan",
    "",
    "> A directory of hardware sold by Egyptian shops: electronic components, tools, " +
      "electrical, computer hardware and more. It finds a product across shops' catalogues, " +
      "compares their prices (EGP) and stock, and links to the shop to buy. makhzan sells " +
      "nothing and takes no orders.",
    "",
    "Prices and stock are read from each shop's public catalogue, usually daily, and every " +
      `price carries the date it was last checked; one unchecked for over ${STALE_AFTER_DAYS} ` +
      "days is marked out of date. Quote a price with its shop and date. Content signals: " +
      `${CONTENT_SIGNAL}.`,
  ];
  if (mcp) {
    lines.push(
      "",
      "## For agents",
      "",
      `- [MCP server](${site}/mcp): remote MCP over Streamable HTTP, read-only, no sign-in ` +
        "or key, rate-limited per client. Claude Code: " +
        `\`claude mcp add --transport http makhzan ${site}/mcp\``,
      ...MCP_TOOLS.map(([name, what]) => `  - \`${name}\`: ${what}`),
      `- [makhzan for AI assistants](${site}/for-ai-assistants): connecting Claude, ChatGPT ` +
        "and other apps; limits and fair use",
    );
  }
  lines.push(
    "",
    "## Start here",
    "",
    `- [Departments](${site}/departments): every department and its categories`,
    `- [Shops](${site}/shops): the shops listed, with their contact details`,
    `- [Search](${site}/search?q=LM358): search by part number, name or brand`,
    "",
    "## About the data",
    "",
    `- [How we crawl](${site}/how-we-crawl): what the crawler reads, how often, and how it identifies itself`,
    `- [About](${site}/about)`,
    `- [FAQ](${site}/faq)`,
    `- [For shops](${site}/for-suppliers)`,
    "",
    "## Optional",
    "",
    `- [Terms](${site}/terms)`,
    `- [Privacy](${site}/privacy)`,
  );
  return lines.join("\n") + "\n";
}
