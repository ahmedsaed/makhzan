import type { Metadata } from "next";

import { ARTICLE_ANCHOR, ArticleLayout } from "@/components/article/article-layout";
import { Snippet } from "@/components/article/snippet";
import { type CrawlerAddresses, fetchCrawlerActivity, fetchCrawlerAddresses } from "@/lib/api";
import { articleMetadata } from "@/lib/content/article-metadata";
import {
  ADDRESSES_JSON_PATH,
  crawlArticle,
  crawlingContent,
  REQUEST,
  SECTION,
  SITE,
  SLOT,
} from "@/lib/content/crawling";
import { siteUrl } from "@/lib/site";
import { cn } from "@/lib/utils";

import { CrawlerActivitySection } from "./activity";

/**
 * The page to point a supplier at when they ask what we are doing: an article
 * (components/article), its copy in lib/content/crawling.ts. Indexable, and
 * readable even when the catalogue is not: its fetches, the crawler's activity
 * and its address list, fail soft — the policy renders without them, and the
 * activity section says the figures can't be shown.
 */
export const metadata: Metadata = articleMetadata(crawlArticle);

type Fill = (text: string) => string;

export default async function HowWeCrawlPage() {
  const [activity, addresses] = await Promise.all([
    fetchCrawlerActivity(),
    fetchCrawlerAddresses(),
  ]);
  // The copy names our own origin (the User-Agent, the key directory) as SITE;
  // it is filled in here from SITE_URL so one image serves any host.
  const origin = siteUrl().origin;
  const fill: Fill = (text) => text.replaceAll(SITE, origin);

  return (
    <ArticleLayout
      article={crawlArticle}
      fill={fill}
      slots={{
        [SLOT.request]: <ExampleRequest fill={fill} />,
        [SLOT.addresses]: addresses ? (
          <>
            <h3 id={SECTION.addresses} className={cn("mt-6 text-base text-ink", ARTICLE_ANCHOR)}>
              {crawlingContent.addresses.heading}
            </h3>
            <AddressesPanel addresses={addresses} fill={fill} />
          </>
        ) : (
          <p className="mt-3 text-[15px] leading-relaxed text-ink-2">
            {crawlingContent.addresses.none}
          </p>
        ),
        [SLOT.activity]: (
          <CrawlerActivitySection
            activity={activity}
            content={crawlingContent.activity}
            now={new Date()}
          />
        ),
      }}
    />
  );
}

/** A request from makhzanbot, with our own origin in it. */
function ExampleRequest({ fill }: { fill: Fill }) {
  return (
    <pre
      data-example-request
      className="mt-3 rounded-card border border-line bg-ground p-3 font-mono text-[12.5px] leading-[1.65] break-all whitespace-pre-wrap text-ink-2"
    >
      <span className="text-ink-3">{REQUEST.start}</span>
      {REQUEST.headers.map((line) => (
        <span key={line}>
          {"\n"}
          <span className="text-ink">{fill(line)}</span>
        </span>
      ))}
    </pre>
  );
}

/**
 * Rendered per request, not at build time, so its canonical link resolves
 * against the runtime SITE_URL rather than whatever the build machine had.
 */
export const dynamic = "force-dynamic";

/** The published address list (GET /crawler/addresses): the IPv6 pool, how to
 *  check an address with reverse DNS, and the IPv4 the rest is read from. */
function AddressesPanel({ addresses, fill }: { addresses: CrawlerAddresses; fill: Fill }) {
  const copy = crawlingContent.addresses;
  const name = addresses.reverse_dns ?? "";
  const example = addresses.ipv6[0];
  return (
    <div className="text-[15px] leading-relaxed text-ink-2" data-crawler-addresses>
      <p className="mt-2">{copy.lead}</p>
      <ul className="my-2.5 list-none rounded-card border border-line bg-ground px-3 py-2.5 font-mono text-[12.5px] leading-[1.75] text-ink md:columns-2 md:gap-6">
        {addresses.ipv6.map((address) => (
          <li key={address} className="break-all">
            {address}
          </li>
        ))}
      </ul>
      <p>{copy.jsonLead}</p>
      <Snippet text={fill(`${SITE}${ADDRESSES_JSON_PATH}`)} name="address list URL" />
      {name ? (
        <>
          <p className="mt-2.5">
            <b className="font-semibold text-ink">{copy.checkTitle}</b>, {copy.checkLead}
          </p>
          <ol className="mt-1 list-decimal pl-5">
            {copy.checkSteps.map((step) => (
              <li key={step}>{step.replace("{name}", name)}</li>
            ))}
          </ol>
          {example ? <Snippet text={`host ${example}`} name="reverse DNS lookup" /> : null}
        </>
      ) : null}
      {addresses.ipv4.map((entry) => (
        <p key={entry.address} className="mt-2.5">
          {(entry.shared ? copy.sharedIpv4 : copy.dedicatedIpv4).replace(
            "{address}",
            entry.address,
          )}
        </p>
      ))}
    </div>
  );
}
