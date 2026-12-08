/**
 * The one way out of makhzan (rule P4).
 *
 * Every link to a shop is tagged so a shop can see in its own analytics how
 * many visitors we sent — the number the conversation with suppliers rests on
 * (docs/PRODUCT.md):
 *
 * - `ref=makhzan`, the tag shops have seen from us from the start;
 * - `utm_source=makhzan&utm_medium=referral`, which Google Analytics, Shopify
 *   and WooCommerce report as a source of their own, where `ref` is only part
 *   of a page's address. The MCP server tags its links the same way, with
 *   `utm_medium=ai-assistant` (apps/api/app/mcp/shapes.py, `shop_link`).
 *
 * The shop's own parameters are kept: some product URLs only resolve with them.
 */

export const REF_PARAM = "ref";
export const REF_VALUE = "makhzan";
/** What a shop's analytics shows as the source and medium of our visitors. */
export const UTM_SOURCE = "makhzan";
export const UTM_MEDIUM = "referral";

export function shopUrl(url: string): string {
  try {
    const parsed = new URL(url);
    parsed.searchParams.set(REF_PARAM, REF_VALUE);
    parsed.searchParams.set("utm_source", UTM_SOURCE);
    parsed.searchParams.set("utm_medium", UTM_MEDIUM);
    return parsed.toString();
  } catch {
    // Not an absolute URL. Supplier data is not guaranteed to be clean, and a
    // link without the tag beats no link at all.
    return url;
  }
}
