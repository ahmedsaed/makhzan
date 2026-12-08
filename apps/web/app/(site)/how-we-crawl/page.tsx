import { Mail } from "lucide-react";
import type { Metadata } from "next";

import { Link } from "@/components/link";
import { Prose } from "@/components/prose";
import { Container } from "@/components/section";
import { type CrawlerAddresses, fetchCrawlerActivity, fetchCrawlerAddresses } from "@/lib/api";
import {
  ADDRESSES_JSON_PATH,
  CONTACT_EMAIL,
  type CrawlBlock,
  crawlingContent as content,
  REQUEST,
  SECTION,
  SITE,
} from "@/lib/content/crawling";
import type { Rich } from "@/lib/content/prose";
import { pageMetadata } from "@/lib/metadata";
import { routes } from "@/lib/routes";
import { siteUrl } from "@/lib/site";
import { cn } from "@/lib/utils";

import { CrawlerActivitySection } from "./activity";
import { Snippet } from "./snippet";

/**
 * The page to point a supplier at when they ask what we are doing. Indexable,
 * and readable even when the catalogue is not: its fetches, the crawler's
 * activity and its address list, fail soft — the policy renders without them,
 * and the activity section says the figures can't be shown.
 *
 * Prose in one reading column (lib/content/crawling.ts), whole without
 * JavaScript: the only client code is the copy button on each snippet.
 */
export const metadata: Metadata = pageMetadata({
  title: content.title,
  description: content.description,
  path: routes.howWeCrawl(),
});

type Fill = (text: string) => string;

const BODY = "text-[15px] leading-relaxed text-ink-2";
/** Under the sticky header on a phone; a little air above from `lg`. */
const ANCHOR = "scroll-mt-[72px] lg:scroll-mt-6";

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
    <Container className="py-7 pb-16">
      <article id="top" className="mx-auto max-w-[48rem]">
        <h1 className="text-[clamp(28px,5vw,36px)] leading-tight">{content.title}</h1>
        {content.lead.map((parts, i) => (
          <p key={i} className="mt-3 text-[17px] leading-relaxed text-ink">
            <Prose parts={parts} />
          </p>
        ))}

        <nav aria-labelledby="contents-heading" className="mt-6 border-y border-line py-3">
          <p id="contents-heading" className="text-sm font-semibold text-ink">
            {content.contentsLabel}
          </p>
          <ul className="mt-1 flex flex-wrap gap-x-5 text-[15px]">
            {content.sections.map((section) => (
              <li key={section.id}>
                <a
                  href={`#${section.id}`}
                  className="inline-flex min-h-11 items-center font-semibold text-link hover:underline md:min-h-8"
                >
                  {section.nav ?? section.title}
                </a>
              </li>
            ))}
          </ul>
        </nav>

        {content.sections.map((section) => {
          if (section.id === SECTION.activity) {
            return (
              <CrawlerActivitySection
                key={section.id}
                activity={activity}
                content={content.activity}
                now={new Date()}
              />
            );
          }
          if (section.id === SECTION.contact) return <Contact key={section.id} />;
          return (
            <section
              key={section.id}
              id={section.id}
              aria-labelledby={`${section.id}-heading`}
              className={cn("pt-9", ANCHOR)}
            >
              <h2 id={`${section.id}-heading`} className="text-[22px] text-ink">
                {section.title}
              </h2>
              {section.blocks.map((block, i) => (
                <Block key={i} block={block} fill={fill} addresses={addresses} />
              ))}
            </section>
          );
        })}
      </article>
    </Container>
  );
}

/** `{site}` filled in wherever a paragraph's text can carry it. */
function filled(parts: Rich, fill: Fill): Rich {
  return parts.map((part) => {
    if (typeof part === "string") return fill(part);
    if ("mono" in part) return { mono: fill(part.mono) };
    return part;
  });
}

function Block({
  block,
  fill,
  addresses,
}: {
  block: CrawlBlock;
  fill: Fill;
  addresses: CrawlerAddresses | null;
}) {
  switch (block.kind) {
    case "p":
      return (
        <p id={block.id} className={cn("mt-3", BODY, block.id && ANCHOR)}>
          <Prose parts={filled(block.text, fill)} />
        </p>
      );
    case "ul":
      return (
        <ul className={cn("mt-3 flex list-disc flex-col gap-1.5 ps-5", BODY)}>
          {block.items.map((item, i) => (
            <li key={i}>
              <Prose parts={filled(item, fill)} />
            </li>
          ))}
        </ul>
      );
    case "h3":
      return (
        <h3 id={block.id} className={cn("mt-6 text-base text-ink", ANCHOR)}>
          {block.title}
        </h3>
      );
    case "snippet":
      return <Snippet text={fill(block.snippet)} name={block.name} />;
    case "request":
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
    case "addresses":
      return addresses ? (
        <>
          <h3 id={SECTION.addresses} className={cn("mt-6 text-base text-ink", ANCHOR)}>
            {content.addresses.heading}
          </h3>
          <AddressesPanel addresses={addresses} fill={fill} />
        </>
      ) : (
        <p className={cn("mt-3", BODY)}>{content.addresses.none}</p>
      );
  }
}

function Contact() {
  const { contact } = content;
  return (
    <section
      id={SECTION.contact}
      aria-labelledby={`${SECTION.contact}-heading`}
      className={cn("pt-9", ANCHOR)}
    >
      <h2 id={`${SECTION.contact}-heading`} className="text-[22px] text-ink">
        Contact
      </h2>
      <p className={cn("mt-3", BODY)}>
        {contact.lead}{" "}
        <a
          href={`mailto:${CONTACT_EMAIL}`}
          className="inline-flex items-center gap-1.5 font-semibold break-all text-link hover:underline"
        >
          <Mail aria-hidden="true" className="size-4 shrink-0" />
          {CONTACT_EMAIL}
        </a>
        . {contact.forSuppliers}{" "}
        <Link href={routes.forSuppliers()} className="font-semibold text-link hover:underline">
          For suppliers
        </Link>
        {contact.elsewhere}{" "}
        <Link href={routes.contact()} className="font-semibold text-link hover:underline">
          Contact
        </Link>
        .
      </p>
    </section>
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
  const copy = content.addresses;
  const name = addresses.reverse_dns ?? "";
  const example = addresses.ipv6[0];
  return (
    <div className={BODY} data-crawler-addresses>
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
