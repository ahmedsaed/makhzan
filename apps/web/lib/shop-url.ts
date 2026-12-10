/**
 * The one way out of makhzan (rule P4).
 *
 * Every link to a shop is tagged so a shop can see in its own analytics how
 * many visitors we sent — the number the conversation with suppliers rests on
 * (docs/PRODUCT.md):
 *
 * - `ref=makhzan.merope.dev`: our address, so a shop that has never heard of
 *   makhzan can tell who sent the visitor (it said `makhzan` until December
 *   2026);
 * - `utm_source=makhzan.merope.dev&utm_medium=referral`, which Google
 *   Analytics, Shopify and WooCommerce report as a source of their own, where
 *   `ref` is only part of a page's address;
 * - `utm_campaign=makhzan`, a column of its own in those reports, which keeps
 *   our name where an assistant replaced the source (ChatGPT writes
 *   `utm_source=chatgpt.com` on the links it shows).
 *
 * The MCP server tags its links the same way, with `utm_medium=ai-assistant`
 * (apps/api/app/mcp/shapes.py, `SHOP_LINK_TAGS`). The two must agree.
 *
 * The shop's own parameters are kept: some product URLs only resolve with them.
 */

export const REF_PARAM = "ref";
export const REF_VALUE = "makhzan.merope.dev";
/** What a shop's analytics shows as the source, medium and campaign of our visitors. */
export const UTM_SOURCE = "makhzan.merope.dev";
export const UTM_MEDIUM = "referral";
export const UTM_CAMPAIGN = "makhzan";

export function shopUrl(url: string): string {
  try {
    const parsed = new URL(url);
    parsed.searchParams.set(REF_PARAM, REF_VALUE);
    parsed.searchParams.set("utm_source", UTM_SOURCE);
    parsed.searchParams.set("utm_medium", UTM_MEDIUM);
    parsed.searchParams.set("utm_campaign", UTM_CAMPAIGN);
    return parsed.toString();
  } catch {
    // Not an absolute URL. Supplier data is not guaranteed to be clean, and a
    // link without the tag beats no link at all.
    return url;
  }
}
