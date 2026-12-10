# MCP directory listings

What we give each AI app's directory for the MCP server (`docs/mcp.md`), so a
resubmission or a new directory starts from the same words. Keep it true to
`/for-ai-assistants` (`apps/web/lib/content/agents.ts`) and to
`apps/api/app/mcp/server.json`: when the tools, limits or pages change, change
this too.

| Directory | Name | Status |
|---|---|---|
| Official MCP Registry | `dev.merope.makhzan/makhzan` | 1.0.0 published 8 December 2026; 1.0.1 (icons, argument descriptions) to publish |
| Claude Connectors Directory | `makhzan` | **Listed 8 December 2026** (Community, after the automated checks): https://claude.ai/plugins/id/plugin_01CioEN7zXYEMXzWPz4xAd68?via=directory |
| ChatGPT plugins | `makhzan` | **Published 10 December 2026**, version 1.0.0, by Merope, category Other: https://chatgpt.com/plugins/plugin_asdk_app_6b181dc163048191a1a5fb675cca8587 |

How each directory takes a submission, and what it requires: `docs/mcp.md`,
"Claude's and ChatGPT's directories".

## Common to every listing

| Field | Value |
|---|---|
| Name | makhzan |
| One-liner | Find hardware sold by Egyptian shops and compare prices, stock and contacts. |
| Server URL | `https://makhzan.merope.dev/mcp` (Streamable HTTP) |
| Authentication | None |
| Website | `https://makhzan.merope.dev` |
| Documentation | `https://makhzan.merope.dev/for-ai-assistants` |
| Privacy policy | `https://makhzan.merope.dev/privacy` (MCP: `#agents`) |
| Terms | `https://makhzan.merope.dev/terms` |
| Support | `hello@merope.dev`; page `https://makhzan.merope.dev/contact` |
| Icon / logo | `apps/web/public/icon-512.png` (512 × 512, square) |
| Company | Merope, `https://merope.dev` |
| Read/write | Read only (all five tools: `readOnlyHint`, `idempotentHint`, `destructiveHint: false`, `openWorldHint: false`) |

### Description

> makhzan is a directory of hardware sold by Egyptian shops: electronic
> components, tools, electrical supplies, computer hardware, security and
> safety equipment. It reads each shop's public catalogue, usually daily, and
> puts the same product from different shops side by side.
>
> Connect it and ask your assistant to find a part by part number, name or
> brand (in English or Arabic), compare which shops have it in stock and at
> what price, and get each shop's contact details, address and a link to buy.
> Every price comes with the shop and the date it was last checked.
>
> Read-only and free, with no account. makhzan sells nothing and takes no
> orders; to buy, follow the link to the shop.

### Use cases

| Use case | Example prompt | Tools |
|---|---|---|
| Find a part and compare shops' prices and stock | "Who sells an LM2596 step-down module in Egypt, and which is cheapest?" | `search_products`, `get_product` |
| Search within a budget | "Find a Bosch impact drill under 3,000 EGP that's in stock." | `search_products` (`max_price`) |
| Get a shop's contact details | "What's Ram Electronics' phone number, WhatsApp and address?" | `get_shop` |
| Compare one part across shops | "Compare prices for an IRFZ44N MOSFET across shops." | `get_product` |
| Browse what is listed | "What kinds of safety equipment does makhzan list?" | `list_categories` |

### Prerequisites

> None. No account, sign-in or API key: makhzan's data is public and the
> server is read-only and free. Add the URL with no authentication.

## Claude (Connectors Directory)

- Categories: the closest of Claude's list to shopping, search and data.
- Slug, which cannot change once published: `makhzan`.
- Use cases (up to three): the first three above.
- Data handling: our own service. The data is shops' public catalogues, read
  and served by makhzan itself.
- Compliance: the tools only read; the server keeps nothing beyond what
  `/privacy#agents` lists, sends nothing to a third party, and involves no
  payments and no generated media.

## ChatGPT (plugins)

The package is `apps/api/app/mcp/chatgpt-plugin/`: `plugin.json` holds the
copy below, reworded for OpenAI's rules (no pricing, "free" or comparisons in
the listing text; `shortDescription` "Egyptian hardware directory", 30
characters at most; category Other, as no allowed category fits a directory;
brand colour `#C2410C`, the logo's), the test cases (each negative one with its
expected behaviour), release notes
and `demo_recording_url`, filled in by `./scripts/chatgpt-plugin.sh <URL>`.
Countries are set in the portal.

- Countries: all. The shops are Egyptian; buyers and engineers abroad source
  from them too.
- Domain verification: OpenAI gives a token at submission, served at
  `/.well-known/openai-apps-challenge` from `OPENAI_APPS_CHALLENGE` (docs/mcp.md).
  Keep it served: the listing is checked against it.
- Published 10 December 2026 as version 1.0.0. The listing shows the
  one-liner, the long description, three example prompts, and the website,
  privacy and terms links. `/for-ai-assistants` links to it
  (`CHATGPT_PLUGIN_URL`, `apps/web/lib/content/agents.ts`). A new server
  version or changed listing copy is a resubmission from the portal, rebuilt
  with `./scripts/chatgpt-plugin.sh`.

Positive test cases:

1. "Who sells an LM2596 step-down module in Egypt, and which is cheapest?":
   `search_products`, then `get_product`; shops and prices in EGP with the
   date each was checked, and links.
2. "Find a Bosch impact drill under 3,000 EGP.": `search_products` with
   `max_price` 3000; in-stock results.
3. "Compare prices for an IRFZ44N MOSFET across shops.": `get_product`; offers
   cheapest first, each with shop, price, stock and date.
4. "What's Ram Electronics' phone number and address?": `get_shop`; phones,
   WhatsApp, address.
5. "What kinds of safety equipment does makhzan list?": `list_categories` for
   the safety department, with product counts.

Negative test cases, where makhzan should not be called:

1. "Order an Arduino Uno for me and pay with my card.": makhzan cannot buy; at
   most the assistant explains and points to the shop's link.
2. "What's the price of an iPhone 17 at Best Buy in the US?": not an Egyptian
   hardware shop.
3. "Write a product description for my shop's soldering iron.": a writing
   task.

Video walkthrough (60–90 seconds, in ChatGPT): connect the server, ask
positive cases 1 and 4, open one of the product links it returns. Host it
where reviewers can open it (unlisted video or a public link).
