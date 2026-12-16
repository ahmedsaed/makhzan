import { Link } from "@/components/link";
import { Logo } from "@/components/logo";
import { ThemeToggle } from "@/components/theme-toggle";
import { ARTICLE_GROUPS, ARTICLES, articleLabel } from "@/lib/content/articles";
import { routes } from "@/lib/routes";

/**
 * The footer's links, in three labelled groups (the owner's choice over one
 * long row, November 2026): makhzan itself; the pages a supplier needs, on
 * every page because a shop owner can arrive anywhere; and the legal pages.
 * Every one is an article, listed from the registry in its order.
 */
export const FOOTER_GROUPS = ARTICLE_GROUPS.map((title) => ({
  title,
  links: ARTICLES.filter((a) => a.footer === title).map((a) => ({
    label: articleLabel(a),
    href: a.href,
  })),
}));

/**
 * On a phone: the logo with "Made by Merope" under it, two columns of groups,
 * then the theme toggle. From `md`, the groups sit in a row beside the logo and
 * the toggle moves to the right, on the logo's line at the top rather than
 * centred on the groups. Every link is 44 px tall on a phone (S4); from `md`,
 * where S4 does not apply, 32 px, so the groups sit closer.
 *
 * One "Footer" landmark holds the three groups, each a list named by its
 * visible heading: three navs made a screen reader's landmark list three
 * entries longer for one footer.
 *
 * No data fetching, for the same reason as the header: it renders on error
 * pages and must not depend on the API.
 */
export function SiteFooter() {
  return (
    <footer data-site-footer className="mt-12 border-t border-line bg-surface">
      <div className="mx-auto flex max-w-7xl flex-wrap items-start gap-x-6 gap-y-3 px-4 py-6 text-sm md:px-6">
        <div className="mt-1 shrink-0 md:me-8">
          <Link href={routes.home()} aria-label="makhzan, home" className="flex h-11 items-center">
            <Logo className="text-lg" />
          </Link>
          <p className="text-ink-2">
            Made by{" "}
            <a href="https://merope.dev" className="text-link underline">
              Merope
            </a>
          </p>
        </div>
        <nav
          aria-label="Footer"
          className="grid flex-[1_1_100%] grid-cols-2 gap-x-6 gap-y-1 md:flex-[0_1_auto] md:grid-cols-[repeat(3,auto)] md:gap-x-14"
        >
          {FOOTER_GROUPS.map((group) => {
            const headingId = `footer-group-${group.title.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
            return (
              <div key={group.title} data-footer-group={group.title}>
                <h2
                  id={headingId}
                  className="mt-2.5 font-sans text-xs font-semibold tracking-[0.06em] text-ink-3 uppercase"
                >
                  {group.title}
                </h2>
                <ul aria-labelledby={headingId} className="flex flex-col items-start md:mt-1">
                  {group.links.map((link) => (
                    <li key={link.href}>
                      <Link
                        href={link.href}
                        className="flex h-11 items-center text-ink-2 hover:text-ink md:h-8"
                      >
                        {link.label}
                      </Link>
                    </li>
                  ))}
                </ul>
              </div>
            );
          })}
        </nav>
        <div className="flex flex-[1_1_100%] items-center md:mt-1 md:h-11 md:flex-[1_1_auto] md:justify-end">
          <ThemeToggle />
        </div>
      </div>
    </footer>
  );
}
