import { Link } from "@/components/link";
import { Logo } from "@/components/logo";
import { routes } from "@/lib/routes";
import { cn } from "@/lib/utils";

/**
 * Logo, search, and the two ways to browse.
 *
 * Phones get two rows — logo and nav, then search full width — and from
 * `md` it is one row. Search stays visible at every width: collapsing it behind
 * a magnifier to save 44px is the wrong exchange on a site whose job is search.
 *
 * `field` is the search, filled by the page: the `@search` slot of
 * app/(site)/layout.tsx, which renders it on the server with the page's scope
 * and standing filters (components/header-search-field.tsx). Without one —
 * the home page, which leads with its own large field, and the error pages —
 * the header has no search: two search boxes on one screen ask the visitor to
 * choose between them.
 *
 * No data fetching, so it renders the same on error and 404 pages, and cannot
 * take a page down with it when the API is unreachable.
 */
export function SiteHeader({ field }: { field?: React.ReactNode }) {
  return (
    <header className="border-b border-line bg-surface">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-6 gap-y-2.5 px-4 py-2.5 md:flex-nowrap md:px-6">
        <Link
          href={routes.home()}
          aria-label="makhzan, home"
          className="flex h-11 shrink-0 items-center"
        >
          <Logo className="text-[22px]" />
        </Link>

        {field && (
          <div className="order-last w-full md:order-none md:max-w-2xl md:flex-1">{field}</div>
        )}

        <nav aria-label="Site" className="ms-auto flex items-center gap-1 text-sm">
          <NavLink href={routes.departments()}>Departments</NavLink>
          <NavLink href={routes.shops()}>Shops</NavLink>
          <NavLink href={routes.howWeCrawl()} className="hidden md:flex">
            How we crawl
          </NavLink>
        </nav>
      </div>
    </header>
  );
}

function NavLink({
  href,
  children,
  className,
}: {
  href: string;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <Link
      href={href}
      className={cn(
        "flex h-11 items-center px-2.5 whitespace-nowrap text-ink-2 hover:text-ink",
        className,
      )}
    >
      {children}
    </Link>
  );
}
