import { expect, test, type APIRequestContext } from "@playwright/test";

/**
 * The brand and the layer around the pages: the logo, the icons and the
 * manifest, the sitemap and robots.txt, and the link-preview cards. Stub data
 * (tests/e2e/stub-api.mjs); SITE_URL is https://makhzan.test
 * (playwright.config.ts).
 */

const SITE = "https://makhzan.test";

test("the header carries the logo, named as the way home", async ({ page }) => {
  await page.goto("/departments");
  const home = page.locator("header").getByRole("link", { name: "makhzan, home" });
  await expect(home).toBeVisible();
  await expect(home.locator("[data-logo] svg")).toBeVisible();
  await expect(home).toContainText("makhzan");
  await home.click();
  await expect(page).toHaveURL("/");
  await expect(page.locator("header [data-logo]")).toBeVisible();
});

test("the icons, the manifest, the sitemap and robots.txt respond", async ({ request }) => {
  const svg = await request.get("/icon.svg");
  expect(svg.status()).toBe(200);
  expect(svg.headers()["content-type"]).toContain("image/svg+xml");
  expect(await svg.text()).toContain("prefers-color-scheme: dark");

  for (const path of ["/icon.png", "/apple-icon.png", "/icon-192.png", "/icon-512.png"]) {
    const res = await request.get(path);
    expect(res.status(), path).toBe(200);
    expect(res.headers()["content-type"], path).toBe("image/png");
  }
  expect((await request.get("/favicon.ico")).status()).toBe(200);

  const manifest = await request.get("/manifest.webmanifest");
  expect(manifest.status()).toBe(200);
  const body = await manifest.json();
  expect(body.name).toBe("makhzan");
  expect(body.icons.map((icon: { sizes: string }) => icon.sizes)).toEqual(
    expect.arrayContaining(["192x192", "512x512"]),
  );

  // /sitemap.xml is the index; the pages are file 0, the products 1..N.
  const index = await request.get("/sitemap.xml");
  expect(index.status()).toBe(200);
  expect(index.headers()["content-type"]).toContain("xml");
  const indexXml = await index.text();
  expect(indexXml).toContain("<sitemapindex");
  expect(indexXml).toContain(`<loc>${SITE}/sitemap/0.xml</loc>`);
  expect(indexXml).toContain(`<loc>${SITE}/sitemap/1.xml</loc>`);
  // Three stub products fill one file, and the index promises no other.
  expect(indexXml).not.toContain("/sitemap/2.xml");

  const sitemap = await request.get("/sitemap/0.xml");
  expect(sitemap.status()).toBe(200);
  const xml = await sitemap.text();
  for (const path of [
    "/",
    "/departments",
    "/departments/electronics",
    "/departments/electronics/ics",
  ]) {
    expect(xml, path).toContain(`<loc>${SITE}${path === "/" ? "" : path}`);
  }
  expect(xml).toContain(`<loc>${SITE}/shops/shop-a</loc>`);
  expect(xml).toContain(`<loc>${SITE}/how-we-crawl</loc>`);
  // A shop with nothing listed is not a page worth sending a crawler to.
  expect(xml).not.toContain("/shops/gone-shop");

  const products = await request.get("/sitemap/1.xml");
  expect(products.status()).toBe(200);
  const productXml = await products.text();
  // The readable URL where the title has Latin words, the bare id where not;
  // lastmod is when the product's content changed.
  expect(productXml).toContain(
    `<loc>${SITE}/products/1b9d6bcd-bbfd-4b2d-9b5d-ab8dfbbd4bed-sg90-micro-servo-180</loc>`,
  );
  expect(productXml).toContain("<lastmod>2026-10-02T08:30:00Z</lastmod>");
  expect(productXml).toContain(`<loc>${SITE}/products/6ec0bd7f-11c0-43da-975e-2a8ad9ebae0b</loc>`);
  expect(productXml).toContain(`<loc>${SITE}/products/9f8e7d6c-5b4a-4321-8fed-cba987654321</loc>`);
  expect(productXml).not.toContain("/departments");
  // The main photo as Google's image extension, on the shop's host, escaped.
  expect(productXml).toContain('xmlns:image="http://www.google.com/schemas/sitemap-image/1.1"');
  expect(productXml).toContain(
    "<image:loc>https://volt-corner.test/img/sg90.jpg?w=800&amp;h=800</image:loc>",
  );
  expect(productXml.match(/<image:image>/g)).toHaveLength(1);
  expect((await request.get("/sitemap/2.xml")).status()).toBe(404);

  const robots = await request.get("/robots.txt");
  expect(robots.status()).toBe(200);
  const text = await robots.text();
  expect(robots.headers()["content-type"]).toContain("text/plain");
  expect(text).toContain(
    "User-agent: *\nContent-Signal: search=yes, ai-input=yes, ai-train=no\nDisallow: /search\n",
  );
  // Allowing is the default; an `Allow: /` would win first-match parsers outright.
  expect(text).not.toMatch(/^Allow:/m);
  expect(text).toContain("Disallow: /search\n");
  expect(text).toContain("Disallow: /departments*?stale=\n");
  expect(text).toContain("Disallow: /shops*&sort=\n");
  expect(text).not.toContain("offset=");
  expect(text).toContain(`Sitemap: ${SITE}/sitemap.xml`);
  // Training and backlink crawlers share one group that refuses everything.
  expect(text).toMatch(/User-agent: GPTBot\n(User-agent: \S+\n)*Disallow: \/\n/);
  for (const agent of ["ClaudeBot", "CCBot", "SemrushBot", "SERankingBacklinksBot", "AhrefsBot"]) {
    expect(text).toContain(`User-agent: ${agent}\n`);
  }
  // Paced, with the facet rules repeated (a named group ignores `*`).
  expect(text).toMatch(/User-agent: Claude-SearchBot\nUser-agent: Bingbot\n[^]*?Crawl-delay: 5\n/);
  expect(text.match(/Disallow: \/departments\*\?stale=/g)).toHaveLength(2);
  // Search engines and answer agents are not named: the * group is theirs.
  expect(text).not.toMatch(
    /User-agent: (Googlebot|OAI-SearchBot|ChatGPT-User|Claude-User|PerplexityBot)\n/,
  );
});

test("the head links the icons and the manifest", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator('link[rel="icon"][type="image/svg+xml"]')).toHaveCount(1);
  await expect(page.locator('link[rel="apple-touch-icon"]')).toHaveCount(1);
  await expect(page.locator('link[rel="manifest"]')).toHaveCount(1);
});

/** The `content` of a meta tag, by property or name. */
async function meta(page: import("@playwright/test").Page, key: string) {
  return page
    .locator(`meta[property="${key}"], meta[name="${key}"]`)
    .first()
    .getAttribute("content");
}

/** Fetch a card from the page's own og:image, on the test server rather
 *  than SITE_URL, and check it is a PNG. */
async function expectCard(request: APIRequestContext, ogImage: string) {
  const { pathname, search } = new URL(ogImage);
  const res = await request.get(pathname + search);
  expect(res.status(), pathname).toBe(200);
  expect(res.headers()["content-type"]).toBe("image/png");
  const png = await res.body();
  // The PNG signature, and the card's size from the IHDR chunk.
  expect(png.subarray(1, 4).toString()).toBe("PNG");
  expect([png.readUInt32BE(16), png.readUInt32BE(20)]).toEqual([1200, 630]);
}

test("a product page's preview tags are absolute, on SITE_URL", async ({ page, request }) => {
  await page.goto("/products/p-multi");
  expect(await meta(page, "og:title")).toBe("ESP32 Development Board 30 pin · makhzan");
  const description = await meta(page, "og:description");
  expect(description).toContain("EGP 260 – 295");
  expect(description).toContain("at 2 shops");
  expect(await meta(page, "og:url")).toBe(`${SITE}/products/p-multi`);
  expect(await meta(page, "og:site_name")).toBe("makhzan");
  expect(await meta(page, "twitter:card")).toBe("summary_large_image");

  const image = await meta(page, "og:image");
  expect(image).toMatch(new RegExp(`^${SITE}/products/p-multi/opengraph-image`));
  await expectCard(request, image!);
});

test("a product card renders with its photo, and without one it cannot get", async ({
  page,
  request,
}) => {
  for (const id of ["p-photo", "p-photo-missing", "p-photo-garbage"]) {
    await page.goto(`/products/${id}`);
    const image = await meta(page, "og:image");
    expect(image, id).toMatch(new RegExp(`^${SITE}/products/${id}/opengraph-image`));
    await expectCard(request, image!);
  }
});

test("every kind of page has a card, and search is not indexed", async ({ page, request }) => {
  for (const path of [
    "/",
    "/departments/electronics",
    "/departments/electronics/ics",
    "/shops/shop-a",
  ]) {
    await page.goto(path);
    const image = await meta(page, "og:image");
    expect(image, path).toMatch(new RegExp(`^${SITE}/`));
    await expectCard(request, image!);
  }

  // Pages without a card of their own carry the site's.
  await page.goto("/how-we-crawl");
  expect(await meta(page, "og:image")).toMatch(new RegExp(`^${SITE}/opengraph-image`));

  await page.goto("/search?q=esp32");
  expect(await meta(page, "robots")).toBe("noindex, follow");
  expect(await meta(page, "og:image")).toMatch(new RegExp(`^${SITE}/opengraph-image`));
});

test("the home page describes the site to search engines", async ({ page }) => {
  await page.goto("/");
  const blocks = await page.locator('script[type="application/ld+json"]').allTextContents();
  const data = blocks.flatMap((text) => JSON.parse(text));
  const site = data.find((item: { "@type": string }) => item["@type"] === "WebSite");
  expect(site.url).toBe(`${SITE}/`);
  expect(site.name).toBe("makhzan");
  // The sitelinks search box is retired; its markup would do nothing.
  expect(site).not.toHaveProperty("potentialAction");
  const organization = data.find((item: { "@type": string }) => item["@type"] === "Organization");
  expect(organization.logo).toBe(`${SITE}/icon-512.png`);
  expect(site.publisher).toEqual({ "@id": organization["@id"] });
  expect(await meta(page, "description")).toContain("57,207 products from 8 shops");
  await expect(page.locator('link[rel="canonical"]')).toHaveAttribute("href", SITE);
});
