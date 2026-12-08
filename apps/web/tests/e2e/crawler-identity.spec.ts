import { expect, test } from "@playwright/test";

/**
 * What lets a shop recognise, verify and block our crawler.
 *
 * The Web Bot Auth key directory lives on the public site, at the address our
 * `Signature-Agent` header names, but is served by the API. A verifier
 * (Cloudflare, Shopify) requires a plain 200 there: a redirect fails
 * verification. So the web app must proxy it — a rewrite, never a redirect —
 * and pass the media type and the response's own signature through unchanged.
 */
const PATH = "/.well-known/http-message-signatures-directory";

test("the key directory is proxied with a plain 200, never redirected", async ({ request }) => {
  const response = await request.get(PATH, { maxRedirects: 0 });
  expect(response.status()).toBe(200);
  const headers = response.headers();
  expect(headers["content-type"]).toBe("application/http-message-signatures-directory+json");
  expect(headers["signature-input"]).toContain('tag="http-message-signatures-directory"');
  expect(headers.signature).toBe("sig1=:c3R1Yg==:");
  expect(await response.json()).toEqual({ keys: [{ kty: "OKP", crv: "Ed25519", x: "stub" }] });
});

test("how-we-crawl names our robots.txt token and gives the block to copy", async ({ page }) => {
  await page.goto("/how-we-crawl");
  await expect(page.getByText("Rules you write for makhzanbot apply to us by name")).toBeVisible();
  await expect(page.locator("#block + p + div pre")).toHaveText(
    "User-agent: makhzanbot\nDisallow: /",
  );
  // Every enabled shop is on makhzanbot now (the move ended 2026-11-18): no hedge.
  await expect(
    page.getByText("every request we send to a shop comes from it", { exact: false }),
  ).toBeVisible();
  await expect(page.getByText("looks like a browser")).toHaveCount(0);
});

test("how-we-crawl says how to recognise and verify us, on the public origin", async ({ page }) => {
  await page.goto("/how-we-crawl");
  // SITE_URL (playwright.config.ts), filled in at request time: the User-Agent
  // a shop sees names this page there, never the copy's placeholder.
  const origin = "https://makhzan.test";
  const userAgent = `makhzanbot/1.0 (+${origin}/how-we-crawl; crawler@makhzan.merope.dev)`;
  const verify = page.locator("#verify");
  await expect(verify.locator("pre").filter({ hasText: /^makhzanbot\/1\.0/ })).toHaveText(
    userAgent,
  );
  // The example request: the User-Agent, the From header and the signature
  // headers, the Signature-Agent naming our own origin.
  const request = page.locator("[data-example-request]");
  await expect(request).toContainText(`User-Agent: ${userAgent}`);
  await expect(request).toContainText("From: crawler@makhzan.merope.dev");
  await expect(request).toContainText(`Signature-Agent: "${origin}"`);
  await expect(request).toContainText('tag="web-bot-auth"');

  await expect(verify.locator("pre", { hasText: `${origin}${PATH}` })).toBeVisible();
  // The signature is the proof; no address is published (the IPs are shared).
  await expect(page.getByText("203.0.113.10")).toHaveCount(0);
  await expect(page.getByText("{site}")).toHaveCount(0);
  // What we keep, and the promises a shop can hold us to.
  await expect(page.getByText("let anyone else train AI models on it")).toBeVisible();
  await expect(page.getByText("We do use AI models ourselves, for one job")).toBeVisible();
  await expect(page.locator("#keep").getByRole("link", { name: "How we use AI" })).toHaveAttribute(
    "href",
    "/how-we-use-ai",
  );
  await expect(page.getByText("We may use AI models to help organise")).toHaveCount(0);
  await expect(page.getByText("refuses the known AI training crawlers by name")).toBeVisible();
  await expect(page.getByText("feed it to AI tools")).toHaveCount(0);
  await expect(page.getByText("we do not copy photos")).toBeVisible();
  await expect(page.getByText("we will stop, keeping only the name, price")).toBeVisible();
});

test("how-we-crawl does not mention Cloudflare", async ({ page }) => {
  // Not until the verified-bots registration is settled.
  await page.goto("/how-we-crawl");
  expect(await page.locator("body").innerHTML()).not.toMatch(/cloudflare/i);
});

test("every link on this page lands on a heading of its own", async ({ page }) => {
  await page.goto("/how-we-crawl");
  const contents = page.getByRole("navigation", { name: "On this page" }).getByRole("link");
  await expect(contents).toHaveText([
    "What we read",
    "How to recognise us",
    "robots.txt",
    "Our pace",
    "What we keep",
    "Crawler activity",
    "If you run a shop",
    "Contact",
  ]);
  for (const href of await contents.evaluateAll((links) =>
    links.map((a) => a.getAttribute("href")!),
  )) {
    await expect(page.locator(href)).toHaveCount(1);
  }
  // The old in-page anchors still land.
  for (const id of ["block", "prices", "activity", "suppliers", "contact"]) {
    await expect(page.locator(`#${id}`)).toHaveCount(1);
  }
});

test("without JavaScript the page is whole and nothing pretends to copy", async ({ browser }) => {
  const context = await browser.newContext({ javaScriptEnabled: false });
  const page = await context.newPage();
  await page.goto("/how-we-crawl");
  for (const heading of ["In your logs", "Checking the signature", "At the end of a pass"]) {
    await expect(page.getByRole("heading", { level: 3, name: heading, exact: true })).toBeVisible();
  }
  await expect(page.getByText(`https://makhzan.test${PATH}`)).toBeVisible();
  await expect(page.locator("#block + p + div pre")).toBeVisible();
  await expect(page.getByRole("button", { name: /^Copy/ })).toHaveCount(0);
  await context.close();
});

test("with JavaScript each snippet gets a copy button that says what it copies", async ({
  page,
  context,
}) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto("/how-we-crawl");
  await expect(page.getByRole("button", { name: "Copy User-Agent", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Copy key directory URL" })).toBeVisible();

  const copy = page.getByRole("button", { name: "Copy robots.txt block" });
  await copy.click();
  // The outcome is announced by a status beside the button; the button keeps its name.
  await expect(page.locator("#robots").getByRole("status")).toHaveText("Copied robots.txt block");
  await expect(copy).toHaveAccessibleName("Copy robots.txt block");
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(
    "User-agent: makhzanbot\nDisallow: /",
  );
});
