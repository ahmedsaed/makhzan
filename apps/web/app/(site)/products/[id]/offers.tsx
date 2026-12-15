import { ChevronDown, ExternalLink } from "lucide-react";

import { AiBadge } from "@/components/ai-badge";
import { ConditionBadge } from "@/components/condition-badge";
import { Freshness } from "@/components/freshness";
import { Link } from "@/components/link";
import { PriceRange } from "@/components/price";
import { ShopLink } from "@/components/shop-link";
import { StockBadge } from "@/components/stock-badge";
import { titleOf, type Offer } from "@/lib/api";
import { NO_PRICE, plural, PRICE_ON_REQUEST } from "@/lib/format";
import { parseVerified } from "@/lib/freshness";
import { isInStock, isOnRequest, needsEach, rowSpan, unitPrice } from "@/lib/offers";
import { routes } from "@/lib/routes";
import { isAiMatched } from "@/lib/shop-view";
import { cn } from "@/lib/utils";

import { OfferRowShell, PickTitle } from "./shop-view";
import { RowTerms } from "./terms";

/**
 * Every offer of a product in one list (rule P3), with the out-of-stock ones
 * (C2) and the out-of-date ones (C2b) each folded underneath in a `<details>`,
 * which opens without JavaScript.
 *
 * Each offer is a two-line card at every width: on a wide screen the offers
 * sit in the page's narrow column, under the photo, and the wide one is left
 * to what the shops wrote. One layout also means nothing can say one thing on
 * a phone and another on a laptop.
 *
 * The shop view (shop-view.tsx) rings the picked offer's row; clicking any
 * other row picks it. `picked` is the offer the server
 * picked: its fold, if it is folded, is rendered open.
 */
export function Offers({
  listed,
  outOfStock,
  stale,
  productTitle,
  picked = null,
  now,
}: {
  listed: Offer[];
  outOfStock: Offer[];
  stale: Offer[];
  productTitle: string;
  picked?: string | null;
  now: Date;
}) {
  const holds = (offers: Offer[]) => offers.some((offer) => offer.id === picked);
  return (
    <section aria-labelledby="offers-heading" className="mt-6">
      <div className="flex items-baseline justify-between gap-3">
        <h2 id="offers-heading" className="text-[17px] lg:text-lg">
          Offers
        </h2>
        {/* Said only when there is an order to speak of: offers on request
            have no price to sort by. */}
        {[...listed, ...outOfStock, ...stale].some((offer) => unitPrice(offer, now)) && (
          <span className="text-[13px] text-ink-2">lowest price first</span>
        )}
      </div>
      {/* Not more than this: what differs between two shops' titles is for the
          reader to see, and a sentence claiming it would be a guess. */}
      <p className="mt-1 mb-2.5 text-[13px] leading-snug text-ink-2">
        Each offer shows the shop&apos;s own title.
      </p>
      <div
        className={cn(
          "-mx-4 overflow-hidden border-y border-line bg-surface md:mx-0 md:rounded-card md:border",
          ROUNDED_ENDS,
        )}
      >
        <OfferList offers={listed} productTitle={productTitle} now={now} />
        <Fold
          offers={outOfStock}
          kind="out of stock"
          data="out-of-stock"
          open={holds(outOfStock)}
          productTitle={productTitle}
          now={now}
        />
        <Fold
          offers={stale}
          kind="out of date"
          data="stale"
          open={holds(stale)}
          productTitle={productTitle}
          now={now}
        />
      </div>
    </section>
  );
}

/**
 * The box is rounded from `md` up and clips its rows, so a picked row's inset
 * ring, square at the corners, was cut off where the box curves. The box's
 * first row takes its top radius and its last row (in an open fold, when a
 * fold ends the box) its bottom one, less the 1px border so the ring runs
 * parallel to it; every other row stays square. A row ending a list that a
 * fold follows is not the box's last row. On a phone the box is square.
 */
const ROUNDED_ENDS = [
  "md:[&>ul:first-child>li:first-child]:rounded-t-[calc(var(--radius-card)_-_1px)]",
  "md:[&>ul:last-child>li:last-child]:rounded-b-[calc(var(--radius-card)_-_1px)]",
  "md:[&>details:last-child>ul>li:last-child]:rounded-b-[calc(var(--radius-card)_-_1px)]",
].join(" ");

/** "Show 2 out of stock offers": the offers a default hides, one click away. */
function Fold({
  offers,
  kind,
  data,
  open,
  productTitle,
  now,
}: {
  offers: Offer[];
  kind: string;
  data: "out-of-stock" | "stale";
  /** Holds the offer the page opened on, so it opens too. */
  open: boolean;
  productTitle: string;
  now: Date;
}) {
  if (offers.length === 0) return null;
  return (
    // data-out-of-stock / data-stale, for tests and styles alike.
    <details {...{ [`data-${data}`]: "" }} open={open} className="group border-t border-line">
      <summary className="flex h-12 cursor-pointer list-none items-center gap-1.5 px-4 text-sm font-medium text-link [&::-webkit-details-marker]:hidden">
        <span className="group-open:hidden">Show {plural(offers.length, `${kind} offer`)}</span>
        <span className="hidden group-open:inline">Hide {kind} offers</span>
        <ChevronDown aria-hidden="true" className="size-4 group-open:rotate-180" />
      </summary>
      <OfferList
        offers={offers}
        productTitle={productTitle}
        now={now}
        className="border-t border-line"
      />
    </details>
  );
}

function OfferList({
  offers,
  productTitle,
  now,
  className,
}: {
  offers: Offer[];
  productTitle: string;
  now: Date;
  className?: string;
}) {
  return (
    <ul className={cn("text-sm", className)}>
      {offers.map((offer) => (
        <OfferRow key={offer.id} offer={offer} productTitle={productTitle} now={now} />
      ))}
    </ul>
  );
}

/** One run of the offer's second line, with its leading "·" in the gutter. */
const META_RUN =
  "relative flex flex-wrap items-baseline gap-x-1.5 ps-3 before:absolute before:start-1 before:text-ink-3 before:content-['·']";

/**
 * One offer, led by the shop's own title: a shop legitimately lists several
 * variants of one product, and without the title those rows are identical
 * lines with different prices (rule P3). Its price is the price of one, with
 * "each" when the shop sells a minimum; "Price on request" when it gives none.
 * Under it, the terms its shop states (RowTerms): a stock count, the minimum,
 * quantity prices, "Ships from abroad", a part number, what it fits, options.
 *
 * Self-contained on purpose — nothing here reads a neighbouring row — so that
 * variant groups can later wrap runs of rows without rewriting them.
 */
function OfferRow({ offer, productTitle, now }: { offer: Offer; productTitle: string; now: Date }) {
  const supplier = offer.supplier;
  const title = titleOf(offer) || productTitle;
  // Every price the row's options show, in stock or not: the table inside
  // the row says which are in stock.
  const span = rowSpan(offer);
  return (
    <OfferRowShell
      offer={offer.id}
      className="grid grid-cols-[minmax(0,1fr)_auto] items-start gap-x-1.5 gap-y-1 border-b border-line px-4 py-3 [grid-template-areas:'title_price'_'meta_view'_'extra_extra'] last:border-b-0"
    >
      <div className="[grid-area:title]">
        <span
          data-offer-title
          dir="auto"
          className="line-clamp-2 text-[15px] leading-snug font-medium text-ink lg:text-sm"
        >
          {supplier ? (
            <PickTitle offer={offer.id} slug={supplier.slug} shop={supplier.name}>
              {title}
            </PickTitle>
          ) : (
            title
          )}
        </span>
      </div>
      {/* The shop (with its badges) and the check date are two runs that
          wrap as wholes: side by side when the line has room, the date on a
          line of its own when it has not, never broken a word a line. Each
          run is led by a "·" drawn in the gutter the inner row is pulled
          into; the outer box clips that gutter (sideways only, so the badges keep their 44px tap height), so a run starting a line
          shows no dot and only a run following another on its line does. */}
      <div className="pointer-events-none relative z-10 overflow-x-clip text-[13px] [grid-area:meta] [&_a]:pointer-events-auto [&_button]:pointer-events-auto [&_input]:pointer-events-auto [&_label]:pointer-events-auto [&_summary]:pointer-events-auto">
        <div className="-ms-3 flex flex-wrap items-baseline gap-y-0.5">
          <span className={META_RUN}>
            {supplier ? (
              <Link
                href={routes.shop(supplier.slug)}
                className="font-semibold whitespace-nowrap text-ink hover:underline"
              >
                {supplier.name}
              </Link>
            ) : (
              <span className="text-ink-2">Unknown shop</span>
            )}
            {/* In stock is the norm in this list and goes unsaid; anything
                else is the row's business. */}
            {isAiMatched(offer) && <AiBadge className="self-center" />}
            <ConditionBadge item={offer} className="self-center" />
            {!isInStock(offer.stock_signal) && <StockBadge signal={offer.stock_signal} />}
          </span>
          <span className={META_RUN}>
            <Freshness lastVerified={parseVerified(offer.last_verified_at)} now={now} />
          </span>
        </div>
      </div>
      <div className="ps-3 text-end whitespace-nowrap [grid-area:price]">
        {span === null ? (
          isOnRequest(offer) ? (
            <span data-price data-on-request className="figure text-sm text-ink">
              {PRICE_ON_REQUEST}
            </span>
          ) : (
            <span data-price data-no-price className="text-sm font-medium text-ink-2">
              {NO_PRICE}
            </span>
          )
        ) : (
          <>
            <PriceRange
              min={span.min}
              max={span.max}
              currency={offer.currency}
              className="text-base"
            />
            {needsEach(offer) && (
              <span data-each className="ms-1 text-xs font-medium text-ink-2">
                each
              </span>
            )}
          </>
        )}
      </div>
      <div className="pointer-events-none relative z-10 ps-3 text-end [grid-area:view] [&_a]:pointer-events-auto [&_button]:pointer-events-auto [&_input]:pointer-events-auto [&_label]:pointer-events-auto [&_summary]:pointer-events-auto">
        {offer.source_url && supplier && (
          <ShopLink
            href={offer.source_url}
            shop={supplier.slug}
            aria-label={`View at ${supplier.name}`}
            className="inline-flex h-11 items-center gap-1 rounded-control border-[1.5px] border-link px-3 text-sm font-semibold whitespace-nowrap text-link lg:h-9"
          >
            View
            <ExternalLink aria-hidden="true" className="size-3.5" />
          </ShopLink>
        )}
      </div>
      <RowTerms offer={offer} now={now} />
    </OfferRowShell>
  );
}
