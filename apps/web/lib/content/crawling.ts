/**
 * Long-form copy for the /how-we-crawl page.
 *
 * Kept out of the page component so the copy can be read and corrected as
 * prose, without wading through markup.
 *
 * This page exists because publishing an aggregator invites the question, and
 * the honest answer here is a good one. It is also the page to point a supplier
 * at when they ask what we are doing — so it has to be accurate, not
 * aspirational. If any of it stops being true, change the crawler or change the
 * page.
 *
 * Prose, not devices (rewrite of December 2026): each section is paragraphs,
 * and the only things that are not are the ones a shop copies or checks — the
 * example request, the User-Agent, the key directory, the two robots.txt lines
 * and the live address list — and the live Crawler activity record. Every fact
 * is stated once, in the section it belongs to. Before adding a sentence, look
 * for the one that already says it.
 *
 * Where the facts are held true: the identity and signature,
 * apps/ingestion/worker/identity.py and docs/crawler-identity.md; robots.txt
 * (re-read hourly, retried once, a copy up to 30 days old), worker/robots.py;
 * the pace and the slowdown, worker/http.py (`POLITE_DELAY`, `SLOWDOWN_*`,
 * `RETRY_AFTER_CAP`); the 03:00 UTC run, makhzan_schemas/crawl.py
 * (`REFRESH_HOUR`); confirming before archiving and the re-check,
 * docs/crawler-scheduling.md (T4, T12, "Re-check first"); product-page details,
 * worker/details.py; AI, lib/content/ai.ts (/how-we-use-ai); removal within 7
 * days, lib/content/supplier-requests.ts. Every enabled shop is read as
 * makhzanbot (the private sources.toml, since 2026-11-18), so the page does
 * not hedge about a browser User-Agent.
 */
import type { Rich } from "@/lib/content/prose";
import { routes } from "@/lib/routes";

/**
 * Our robots.txt product token. The crawler matches robots.txt groups on it
 * whichever headers it sends (apps/ingestion/worker/robots.py), so this block
 * stops it on every shop.
 */
export const ROBOTS_TOKEN = "makhzanbot";
export const ROBOTS_BLOCK = `User-agent: ${ROBOTS_TOKEN}\nDisallow: /`;

/**
 * A mailbox that exists. The crawler and this page used to name an address on
 * a domain with no mail records, so a shop that wrote in got a bounce — the
 * worst possible answer to "who are you?".
 */
export const CONTACT_EMAIL = "crawler@makhzan.merope.dev";

/** Where the Web Bot Auth public keys are published (served by the API). */
export const KEY_DIRECTORY_PATH = "/.well-known/http-message-signatures-directory";

/** The crawler's addresses as JSON, for firewalls (app/crawler-addresses.json). */
export const ADDRESSES_JSON_PATH = "/crawler-addresses.json";

/**
 * Placeholder for the site's own origin in the copy below. The page replaces
 * it with SITE_URL at request time, so the copy never hard-codes a host.
 */
export const SITE = "{site}";

/** makhzanbot's User-Agent, as apps/ingestion/worker/identity.py sends it. */
export const USER_AGENT = `makhzanbot/1.0 (+${SITE}/how-we-crawl; ${CONTACT_EMAIL})`;

/** The "Crawler activity" section: measured figures, read from the API. */
export type ActivityContent = {
  heading: string;
  lead: string;
  gapNote: string;
  /** Shown in place of the figures when the API cannot give them. */
  unavailable: string;
  /** When the daily sweep is switched off: no next run to announce. */
  noNextRun: string;
  histogramHeading: string;
  histogramLead: string;
};

/** Ids of the page's sections and subsections, which are also its in-page links. */
export const SECTION = {
  read: "read",
  verify: "verify",
  userAgent: "user-agent",
  signature: "signature",
  addresses: "addresses",
  robots: "robots",
  block: "block",
  pace: "pace",
  endOfPass: "end-of-pass",
  keep: "keep",
  prices: "prices",
  activity: "activity",
  suppliers: "suppliers",
  contact: "contact",
} as const;

const at = (id: string) => `#${id}`;

/**
 * One piece of a section. Paragraphs and lists are prose (`Rich`, with
 * `{site}` filled in by the page); the rest are the few things that are not:
 * a subheading with its own anchor, text to copy as it is, the example
 * request, and the live address list.
 */
export type CrawlBlock =
  | { kind: "p"; text: Rich; id?: string }
  | { kind: "ul"; items: Rich[] }
  | { kind: "h3"; id: string; title: string }
  | { kind: "snippet"; snippet: string; name: string }
  | { kind: "request" }
  | { kind: "addresses" };

export type CrawlSection = {
  id: string;
  title: string;
  /** Its name in the "On this page" list, when shorter than the title. */
  nav?: string;
  /** Empty for Crawler activity and Contact, which the page draws itself. */
  blocks: CrawlBlock[];
};

const p = (...text: Rich): CrawlBlock => ({ kind: "p", text });

/** The example request, line by line; `{site}` is filled in by the page. */
export const REQUEST = {
  start: `GET /shop/page/2 HTTP/1.1\nHost: your-shop.example`,
  headers: [
    `User-Agent: ${USER_AGENT}`,
    `From: ${CONTACT_EMAIL}`,
    `Signature-Agent: "${SITE}"`,
    `Signature-Input: sig1=("@authority" "signature-agent");created=…;expires=…;nonce="…";keyid="…";alg="ed25519";tag="web-bot-auth"`,
    "Signature: sig1=:…:",
  ],
};

export const crawlingContent = {
  title: "How we crawl",
  /** The page's description for search engines and link previews. */
  description:
    "How makhzan’s crawler, makhzanbot, reads Egyptian shops’ public websites: what it reads, how to recognise and verify it, how slowly it goes, what we keep, and how to change any of it.",
  lead: [
    [
      "makhzan is a directory. It shows what Egyptian shops publish on their own websites and sends you to them to buy. Nothing is sold here, and no shop pays to appear. To show a shop’s products we have to read its site, and this page is the full account of how we do that: what we read, how to recognise our requests and check they are really ours, how slowly we go, what we keep, and how to change any of it. Further down, a live record shows what our crawler did on each shop’s site this week.",
    ],
    ["If any of this stops being true, we change the crawler or we change this page."],
  ] satisfies Rich[],
  contentsLabel: "On this page",

  sections: [
    {
      id: SECTION.read,
      title: "What we read",
      blocks: [
        p(
          "We read the same things any visitor to your shop can read without logging in: your catalogue and category pages, the product listings your shop’s platform already serves to every browser (WooCommerce’s and Shopify’s public product feeds, for example), and, for some shops, individual product pages, which is where descriptions, specifications, datasheet links and extra photos usually are. We also read your robots.txt before anything else, and, near the end of a pass, sometimes your sitemap (see ",
          { link: "At the end of a pass", href: at(SECTION.endOfPass) },
          ").",
        ),
        p(
          "Where your pages publish your shop’s contact details as structured data, such as a phone number or an address, we read those too, and your page on makhzan says they were read automatically from your site.",
        ),
        p(
          "We never create an account, log in, add anything to a cart or place an order. We do not read anything behind a login, and we collect nothing about your customers. If a page needs a password to see it, we do not see it.",
        ),
      ],
    },
    {
      id: SECTION.verify,
      title: "How to recognise us, and check it is really us",
      nav: "How to recognise us",
      blocks: [
        p(
          "Our crawler is called makhzanbot, and every request we send to a shop comes from it. A request from makhzanbot looks like this:",
        ),
        { kind: "request" },
        p(
          "Three things in it identify us. The User-Agent gives our name and the address of this page. The ",
          { mono: "From" },
          " header gives an email address that reaches a person. And the three ",
          { mono: "Signature" },
          " headers prove the request came from us, which the other two cannot: anyone can type a User-Agent.",
        ),
        { kind: "h3", id: SECTION.userAgent, title: "In your logs" },
        p(
          "To find our requests, search your access logs for this User-Agent, or simply for ",
          { mono: ROBOTS_TOKEN },
          ":",
        ),
        { kind: "snippet", snippet: USER_AGENT, name: "User-Agent" },
        { kind: "h3", id: SECTION.signature, title: "Checking the signature" },
        p(
          "Every request makhzanbot sends is signed with Web Bot Auth, the IETF’s way for a crawler to prove who it is, built on HTTP message signatures (RFC 9421). Each request is signed afresh with our private key, and the signature expires a minute after it is made, so a copied signature is useless a minute later. Anyone can check a signature against our public key, and nobody without our private key can make one. That holds whichever address a request comes from, which is why the signature, not the address, is the proof. Many security services and web application firewalls can check Web Bot Auth signatures for you; any RFC 9421 library can check them by hand. Our public keys are published at:",
        ),
        { kind: "snippet", snippet: `${SITE}${KEY_DIRECTORY_PATH}`, name: "key directory URL" },
        { kind: "addresses" },
      ],
    },
    {
      id: SECTION.robots,
      title: "We follow what each site publishes",
      nav: "robots.txt",
      blocks: [
        p(
          "Your robots.txt decides what we read on your site. We fetch it before anything else and check every request against it, using the full address including any query string, and we understand the ",
          { mono: "*" },
          " and ",
          { mono: "$" },
          " wildcards the way search engines do. Rules you write for ",
          { mono: ROBOTS_TOKEN },
          " apply to us by name; if you write none, we follow your rules for every crawler (",
          { mono: "User-agent: *" },
          ").",
        ),
        p(
          "If your robots.txt cannot be read, because your server is briefly down or answers with an error, we do not take that as permission. We try once more after our usual pause. If it still cannot be read, we follow the last copy we read successfully, as long as it is less than 30 days old. With no such copy, we read nothing on your site until your robots.txt can be read again.",
        ),
        p(
          "If your robots.txt sets a ",
          { mono: "Crawl-delay" },
          ", we treat it as the shortest gap allowed, never as a target. Our own gap is 15 seconds, already longer than most crawlers use: ask for 20 and you get 20, ask for 5 and you still get 15.",
        ),
        { kind: "h3", id: SECTION.block, title: "To stop us reading your site altogether" },
        p(
          "Add these two lines to your robots.txt. We read it again at least once an hour while we are crawling your site, so we stop within the hour.",
        ),
        { kind: "snippet", snippet: ROBOTS_BLOCK, name: "robots.txt block" },
        p(
          "Or write to us instead: ",
          { link: "For suppliers", href: routes.forSuppliers() },
          " has the email ready to send.",
        ),
      ],
    },
    {
      id: SECTION.pace,
      title: "We go slowly on purpose",
      nav: "Our pace",
      blocks: [
        p(
          "We send one request at a time to your site and wait at least 15 seconds between them. That gap is per site, not per address: it is the same whether our requests come from one address or several. Your robots.txt can make it longer, as above.",
        ),
        p(
          "We do not read a whole catalogue in one go. A run starts every day at 03:00 UTC, early morning in Egypt when most shops are quiet, and reads only a slice of each catalogue, so a full pass over a shop takes about a week and your site sees a steady trickle rather than a spike. Our progress is saved after every page, so a run that is interrupted picks up where it stopped instead of starting again from page one, which would cost you the same requests twice. How many requests that comes to for your shop, day by day, is in the ",
          { link: "record below", href: at(SECTION.activity) },
          ".",
        ),
        p("When a site pushes back, we back off:"),
        {
          kind: "ul",
          items: [
            [
              { strong: "If your site starts answering with errors or timing out," },
              " we slow down rather than retry harder. An occasional error changes nothing; every third error in a row doubles our gap, up to four times our normal pace. Three good answers in a row halve it again, and an hour after the last error we forget the slowdown altogether.",
            ],
            [
              { strong: "If your site asks us to wait" },
              " with a ",
              { mono: "Retry-After" },
              " header, we wait at least that long, and we apply it to the whole site, not only to the request that was refused.",
            ],
            [
              { strong: "If it asks for more than ten minutes," },
              " we stop for the day and resume from the same place on the next run.",
            ],
          ],
        },
        { kind: "h3", id: SECTION.endOfPass, title: "At the end of a pass" },
        p(
          "When a product stops appearing in your catalogue, it leaves makhzan, but never on the strength of one run: only after a full pass has failed to see it. Even then, where your platform makes it cheap, we ask once more before removing it. On some shops one request can ask about up to a hundred products at a time; on others we check the sitemap and then the product’s own page. A product that is still there stays. These requests count against the same daily limit and keep the same pace.",
        ),
        p(
          "Two other kinds of request come out of turn. If a visitor reports that one of your prices or stock levels is wrong on makhzan and we agree, the next run reads that product again, first where your platform allows it, so the correction comes from your site and not from us. And product pages, where we read them, are read a limited number a day; a page we have already read is read again only when your listing shows it changed, or after a few months at most.",
        ),
      ],
    },
    {
      id: SECTION.keep,
      title: "What we keep, and what we do not do with it",
      nav: "What we keep",
      blocks: [
        p("For each product, we keep:"),
        {
          kind: "ul",
          items: [
            ["its name;"],
            ["its price, and how the price has changed over time;"],
            ["whether it is in stock;"],
            ["its description, specifications and datasheet links;"],
            ["links to its photos."],
          ],
        },
        p(
          "Every product on makhzan links to its page on your site, which is where people buy. The photos are shown straight from your site; we do not copy photos. We use what we read only to show it here, with that link. We do not sell or license your content to anyone, and we do not let anyone else train AI models on it.",
        ),
        p(
          "We do use AI models ourselves, for one job: deciding whether listings from two shops are the same product, so one page can show both offers. The models run on our own machines, and shop content is not sent to any outside AI service. They read a listing’s title, category, brand, part number, specifications and description, never its price. ",
          { link: "How we use AI", href: routes.howWeUseAi() },
          " explains what they do and where they stop.",
        ),
        p(
          "Our own robots.txt refuses the known AI training crawlers by name and asks every other crawler not to train on our pages. Search engines and AI assistants may still read them, as they can read your own.",
        ),
        {
          kind: "p",
          id: SECTION.prices,
          text: [
            { strong: "Prices here may be out of date." },
            " Every listing shows when we last checked it. We do not control your prices and cannot promise one is still current, so we tell buyers to confirm on your site before they buy.",
          ],
        },
      ],
    },
    { id: SECTION.activity, title: "Crawler activity", blocks: [] },
    {
      id: SECTION.suppliers,
      title: "If you run a shop",
      blocks: [
        p(
          "We would rather have your permission than work around its absence, so most of what this page describes can be changed for your shop on request. Write to us and we will read your site at a different hour, more slowly, or fewer pages a day. If you would rather we did not show your descriptions or photos, we will stop, keeping only the name, price and a link to your page. If you want your shop off makhzan entirely, it is gone within 7 days, and we stop reading your site.",
        ),
        p(
          "If your site or your hosting refuses our crawler, we do not try to get past it: we never disguise our requests, switch to fresh addresses or retry harder to get round a block. We write to you instead.",
        ),
        p(
          "And if you would like your shop listed and it is not yet, that is the easiest request of all.",
        ),
      ],
    },
    { id: SECTION.contact, title: "Contact", blocks: [] },
  ] satisfies CrawlSection[],

  /** The live address list's copy (GET /crawler/addresses), and its absence. */
  addresses: {
    heading: "Our addresses",
    lead: "Most of our requests come from a fixed set of IPv6 addresses that do nothing but crawl. The set grows only as the crawler does, never to get around a block, and the list below is always the current one. The addresses help you allow us; the signature is still the proof.",
    jsonLead: "The same list, for firewalls and scripts:",
    checkTitle: "To check an address is ours",
    checkLead: "the way search engines’ crawlers are checked:",
    /** `{name}` is the reverse DNS name the addresses resolve back to. */
    checkSteps: [
      "Look up its reverse DNS name. It should be {name}.",
      "Look that name up in turn. It should return the same address.",
    ],
    /** `{address}`: the server's own IPv4, which also carries other services. */
    sharedIpv4:
      "A shop that cannot be reached over IPv6 is read from our server's address, {address}. It also carries other services, so it has no crawler name: for it, the signature is the check.",
    /** `{address}`: an IPv4 address used for crawling only. */
    dedicatedIpv4:
      "A shop that cannot be reached over IPv6 is read from {address}, which is used for crawling only and passes the same check.",
    /** Shown while no address list is published. */
    none: "We do not publish our addresses: the signature is the proof.",
  },

  activity: {
    heading: "Crawler activity",
    lead: "What our crawler did on each shop’s site over the last 7 days, recorded as each request was sent. If you run one of these shops, you can check it against your own server logs. A shop we are still checking before we list it appears here from its first request.",
    gapNote:
      "A gap is the time between one request to a site and the next. The shortest and the typical (median) gap are both measured, not set. “—” means nothing was recorded for that shop this week: we began recording the gaps in November 2026. The line beside a count is requests per day (UTC); a day whose count was not recorded is left out of it, and a run counts on the day it started.",
    unavailable: "These figures can't be shown right now. Please check back in a few minutes.",
    noNextRun: "Not scheduled at the moment",
    histogramHeading: "How far apart our requests were this week",
    histogramLead:
      "Every gap between two requests to one site, all shops together, floored to the second.",
  } satisfies ActivityContent,

  /** The closing paragraph; the page links For suppliers and Contact with `routes`. */
  contact: {
    lead: "Questions, corrections, or a request to change how we crawl your site: write to",
    forSuppliers: "To be removed, added or corrected, see",
    elsewhere: "; for anything else,",
  },
};

export type CrawlingContent = typeof crawlingContent;
