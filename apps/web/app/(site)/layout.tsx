import { SiteHeader } from "@/components/site-header";

/** Every page but home: the full header, search included. A route group, so it
 *  adds nothing to the URL.
 *
 *  `search` is the `@search` slot: the header's field, rendered by the page's
 *  own route under @search with that page's scope and filters, or by
 *  @search/[...rest] and default.tsx as the plain field everywhere else. */
export default function SiteLayout({
  children,
  search,
}: {
  children: React.ReactNode;
  search: React.ReactNode;
}) {
  return (
    <>
      <SiteHeader field={search} />
      <main className="flex-1">{children}</main>
    </>
  );
}
