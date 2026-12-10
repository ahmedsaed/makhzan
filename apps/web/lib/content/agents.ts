/**
 * The copy of /for-ai-assistants: makhzan's MCP server, for the people who
 * would connect an assistant to it and the developers who would build on it.
 * It is also the public documentation the AI apps' directories ask for.
 *
 * A living page, like /how-we-crawl: if any of it stops being true, change
 * the server or change the page. Every claim is held true elsewhere, and must
 * change with it:
 *
 * - the endpoint, transport, protocol versions, no sign-in, the tools and
 *   their caps (25 results, offset 200, 30 offers), the defaults and the
 *   limits (30 a minute, 1,000 a day): docs/mcp.md, apps/api/app/mcp/
 *   (server.py, ratelimit.py) and docker-compose.prod.yml's `mcp` service;
 * - the tool names and what each does: `MCP_TOOLS` (lib/llms.ts), imported;
 * - "checked within N days": `STALE_AFTER_DAYS` (lib/freshness.ts), imported;
 * - what is recorded: /privacy#agents (lib/content/privacy.ts), linked, not
 *   restated;
 * - the registry name: apps/api/app/mcp/server.json;
 * - the Claude and ChatGPT listings' addresses: docs/mcp-listings.md;
 * - how to add it in each app: those apps' own help pages, as of `updated`.
 *
 * Our origin is written `{site}` and filled from SITE_URL by the page, so one
 * image serves any host. Never named here: hosts, addresses or machines
 * behind the site.
 */
import type { Article, ArticleBlock, ArticleSection } from "@/lib/content/article";
import { FOR_AI_ASSISTANTS } from "@/lib/content/articles";
import { HELLO_EMAIL } from "@/lib/content/contact";
import type { Rich } from "@/lib/content/prose";
import { STALE_AFTER_DAYS } from "@/lib/freshness";
import { MCP_TOOLS } from "@/lib/llms";
import { routes } from "@/lib/routes";

/** Our origin in the copy; the page fills it from SITE_URL (lib/content/crawling.ts does the same). */
export const SITE = "{site}";
export const MCP_URL = `${SITE}/mcp`;
/** The official MCP Registry's name for the server (apps/api/app/mcp/server.json). */
export const REGISTRY_NAME = "dev.merope.makhzan/makhzan";
/** makhzan's listing in Claude's Connectors Directory (listed 8 December 2026; docs/mcp-listings.md). */
export const CLAUDE_DIRECTORY_URL =
  "https://claude.ai/plugins/id/plugin_01CioEN7zXYEMXzWPz4xAd68?via=directory";
/** makhzan's listing in ChatGPT's plugin directory (published 10 December 2026; docs/mcp-listings.md). */
export const CHATGPT_PLUGIN_URL =
  "https://chatgpt.com/plugins/plugin_asdk_app_6b181dc163048191a1a5fb675cca8587";

const p = (...text: Rich): ArticleBlock => ({ kind: "p", text });
const ul = (...items: Rich[]): ArticleBlock => ({ kind: "ul", items });
const ol = (...items: Rich[]): ArticleBlock => ({ kind: "ol", items });
const h3 = (id: string, title: string): ArticleBlock => ({ kind: "h3", id, title });
const snippet = (text: string, name: string): ArticleBlock => ({
  kind: "snippet",
  snippet: text,
  name,
});

/** What each tool does, in llms.txt's words, with the page's typographic apostrophes. */
const tool = Object.fromEntries(
  MCP_TOOLS.map(([name, what]) => [name, what.replaceAll("'", "’")]),
) as Record<(typeof MCP_TOOLS)[number][0], string>;

const lead: Rich[] = [
  [
    "You can ask an AI assistant, such as Claude or ChatGPT, to search makhzan for you. Connect it once, then ask in your own words, “who has an IRFZ44N MOSFET in stock, and for how much?”, and it looks the part up across every shop makhzan lists and answers with prices, shops and links.",
  ],
  [
    "This page shows how to connect each assistant, what it can and cannot do once connected, and, for developers, how the connection works. It is free, needs no account, and only reads: an assistant can look things up on makhzan, never change anything or buy anything.",
  ],
];

const sections: ArticleSection[] = [
  {
    id: "how-it-works",
    title: "How it works",
    blocks: [
      p(
        "makhzan runs an ",
        { strong: "MCP server" },
        ". MCP, the Model Context Protocol, is an open standard that lets an AI assistant use another service’s tools: instead of opening our pages and reading them as a person would, the assistant asks makhzan a direct question, “search for this part”, “show me this product’s offers”, and gets back exactly the answer, as data.",
      ),
      p(
        "The assistant reads the same catalogue you see on the site, through the same code, with the same rules: shops we do not show stay hidden, and an offer we mark out of date is marked out of date there too. Nothing an assistant sees is something you could not see here.",
      ),
      p("Its address is the only thing you need:"),
      snippet(MCP_URL, "address"),
    ],
  },
  {
    id: "connect",
    title: "Connect your assistant",
    nav: "Connect",
    blocks: [
      h3("claude", "Claude"),
      p(
        "makhzan is in Claude’s connector directory: ",
        { link: "open makhzan in Claude", href: CLAUDE_DIRECTORY_URL },
        " and add it from there. Or add it yourself, on claude.ai or in the Claude desktop app:",
      ),
      ol(
        ["Open ", { strong: "Customize" }, ", then ", { strong: "Connectors" }, "."],
        ["Choose ", { strong: "Add" }, ", then ", { strong: "Add custom connector" }, "."],
        [
          "Name it “makhzan”, paste the address above, choose ",
          { strong: "No sign-in" },
          ", and choose ",
          { strong: "Add" },
          ".",
        ],
      ),
      p(
        "In a chat, switch it on from the ",
        { strong: "+" },
        " menu, under ",
        { strong: "Connectors" },
        ", and ask about a part. Every plan can add it; the free plan allows one custom connector. On a Team or Enterprise plan, an owner adds it for everyone under ",
        { strong: "Organization settings" },
        ", then ",
        { strong: "Connectors" },
        ".",
      ),
      h3("claude-code", "Claude Code"),
      p("In a terminal:"),
      snippet(`claude mcp add --transport http makhzan ${MCP_URL}`, "command"),
      h3("chatgpt", "ChatGPT"),
      p(
        "makhzan is in ChatGPT’s plugin directory: ",
        { link: "open makhzan in ChatGPT", href: CHATGPT_PLUGIN_URL },
        ", or choose ",
        { strong: "Plugins" },
        " in the sidebar and search for “makhzan”, then choose ",
        { strong: "Install plugin" },
        ". In a chat, mention it as ",
        { mono: "@makhzan" },
        ", or choose ",
        { strong: "+" },
        " and pick it, then ask about a part. Whether you can install a plugin depends on your ChatGPT plan, workspace and region; in a Business, Enterprise or Edu workspace, an admin may need to allow it first.",
      ),
      p(
        "Where the directory’s plugin is not available, a workspace can still add the address above itself. Open ",
        { strong: "Plugins" },
        ", choose ",
        { strong: "+" },
        ", then ",
        { strong: "Add custom MCP server" },
        ". Name it “makhzan”, paste the address above, choose no authentication, confirm, and choose ",
        { strong: "Create as a plugin" },
        ". Your workspace’s admin may need to allow custom plugins first.",
      ),
      h3("other-apps", "Other apps"),
      p(
        "Any app that can connect to a remote MCP server can use makhzan: give it the address above, with the ",
        { strong: "Streamable HTTP" },
        " transport and no authentication. Apps that only run local servers can reach it through a bridge such as ",
        { mono: "mcp-remote" },
        ".",
      ),
      p(
        "The steps above were checked on the date at the top of this page. These apps change their menus often; if a step no longer matches, their own help pages have the current one.",
      ),
    ],
  },
  {
    id: "asking",
    title: "What to ask",
    blocks: [
      p(
        "Ask the way you would ask someone who knows every shop. Part numbers work best, but names, brands and Arabic work too. For example:",
      ),
      ul(
        ["“Who sells an LM2596 step-down module, and which is cheapest?”"],
        ["“Find a Bosch impact drill under 3,000 EGP, and give me the shop’s WhatsApp number.”"],
        ["“Compare prices for an IRFZ44N MOSFET, and tell me when each price was checked.”"],
        ["“What kinds of safety equipment does makhzan list?”"],
        ["“Where is Ram Electronics, and what is its phone number?”"],
      ),
      p(
        "A good answer names the shop and the date with each price, and links to the product. If an assistant gives you a price without saying where it came from, ask it.",
      ),
    ],
  },
  {
    id: "tools",
    title: "What an assistant can do",
    nav: "Tools",
    blocks: [
      p("makhzan gives an assistant five tools, all read-only:"),
      ul(
        [{ strong: "search_products" }, `: ${tool.search_products}.`],
        [{ strong: "get_product" }, `: ${tool.get_product}.`],
        [{ strong: "list_categories" }, `: ${tool.list_categories}.`],
        [{ strong: "list_shops" }, `: ${tool.list_shops}.`],
        [{ strong: "get_shop" }, `: ${tool.get_shop}.`],
      ),
      p(
        `Answers follow the site’s defaults: a search returns products in stock whose price was checked in the last ${STALE_AFTER_DAYS} days, and a product’s offers come cheapest first, without the out-of-stock and out-of-date ones. An assistant can ask for those too, and each answer says which filters it used and how many results they hid.`,
      ),
    ],
  },
  {
    id: "limits",
    title: "Limits",
    blocks: [
      ul(
        [
          { strong: "It cannot buy." },
          " makhzan sells nothing and takes no orders, so neither can an assistant through it. To buy, follow the link to the shop, or contact the shop directly.",
        ],
        [
          { strong: "Prices are as of their last check." },
          " Prices and stock are read from each shop’s website, usually once a day. Check the shop’s own page before you buy.",
        ],
        [
          { strong: "It answers questions; it does not hand over the catalogue." },
          " A search returns at most 25 products at a time and goes no deeper than the first 200 results, and there is no tool that lists everything.",
        ],
        [
          { strong: "Fair use." },
          " Each connection can make 30 requests a minute and 1,000 a day. That is far more than a conversation needs; an assistant over the limit is told how long to wait.",
        ],
        [
          { strong: "Assistants make mistakes." },
          " The assistant chooses what to ask makhzan and writes the answer you read. makhzan’s data is the same as on this site, but an assistant can still misread it or summarise it wrongly.",
        ],
      ),
    ],
  },
  {
    id: "privacy",
    title: "What we record",
    blocks: [
      p(
        "When an assistant uses makhzan, we record which tool it used, whether it worked, how long it took, and the app’s name and version, never your IP address or what you asked the assistant. The full details are under ",
        { link: "When an AI assistant uses makhzan", href: `${routes.privacy()}#agents` },
        " in our privacy policy. What you say to the assistant itself is covered by that assistant’s own privacy policy, not ours.",
      ),
    ],
  },
  {
    id: "developers",
    title: "For developers",
    nav: "Developers",
    blocks: [
      ul(
        [{ strong: "Endpoint." }, ` ${MCP_URL}, Streamable HTTP, stateless (no sessions).`],
        [
          { strong: "Protocol." },
          " MCP 2026-07-28, and earlier clients from 2025-11-25 back, from the same endpoint.",
        ],
        [{ strong: "Authentication." }, " None, and no key: makhzan is public, and so is this."],
        [
          { strong: "Results." },
          " Every tool returns structured content and the same data as compact JSON text. Each tool is annotated read-only and idempotent. Errors are one plain sentence an agent can act on, such as “limit must be between 1 and 25.”",
        ],
        [
          { strong: "Rate limits." },
          " Over a limit, a tool call returns an error result saying how many seconds to wait; too many requests of any kind get HTTP 429 with Retry-After.",
        ],
        [
          { strong: "Stable names." },
          " Tool names and result fields are a public interface: we add to them, and do not rename or remove them.",
        ],
        [
          { strong: "Discovery." },
          ` Listed in the official MCP Registry as ${REGISTRY_NAME}, and described in `,
          { link: "/llms.txt", href: "/llms.txt" },
          ".",
        ],
      ),
      p(
        "makhzan offers no other API. The JSON the website fetches is its own and changes without notice; please use MCP. Please do not use it to copy the catalogue or to train AI models; our ",
        { link: "terms", href: routes.terms() },
        " and robots.txt ask the same.",
      ),
    ],
  },
  {
    id: "questions",
    title: "Questions",
    blocks: [
      p(
        "If an assistant shows you something wrong about a product, report it on the product’s page as you would any other problem. For anything else about connecting, or if you are building something on makhzan, write to ",
        { email: HELLO_EMAIL },
        ".",
      ),
    ],
  },
];

export const agentsArticle: Article = {
  ...FOR_AI_ASSISTANTS,
  updated: "10 December 2026",
  lead,
  sections,
};
