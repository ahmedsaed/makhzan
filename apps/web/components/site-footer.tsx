import { Link } from "@/components/link";
import { Logo } from "@/components/logo";
import { ThemeToggle } from "@/components/theme-toggle";
import { ARTICLES } from "@/lib/content/articles";
import { routes } from "@/lib/routes";

/** The articles a footer group lists (lib/content/articles.ts), as links. */
const articlesIn = (group: (typeof ARTICLES)[number]["footer"]) =>
  ARTICLES.filter((a) => a.footer === group).map((a) => ({ label: a.title, href: a.href }));

/**
 * The footer's links, in three labelled groups (the owner's choice over one
 * long row, November 2026): makhzan itself; the pages a supplier needs, on
 * every page because a shop owner can arrive anywhere; and the legal pages.
 * Articles are listed from the registry, after their group's first page.
 */
export const FOOTER_GROUPS = [
  {
    title: "makhzan",
    links: [
      { label: "About", href: routes.about() },
      ...articlesIn("makhzan"),
      { label: "FAQ", href: routes.faq() },
      { label: "Contact", href: routes.contact() },
    ],
  },
  {
    title: "For shops",
    links: [{ label: "For suppliers", href: routes.forSuppliers() }, ...articlesIn("For shops")],
  },
  {
    title: "Legal",
    links: [
      { label: "Privacy", href: routes.privacy() },
      { label: "Terms", href: routes.terms() },
    ],
  },
] as const;

/**
 * On a phone: the logo, two columns of groups, then the theme toggle and
 * "Made by Merope". From `md`, the groups sit in a row beside the logo and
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
        <Link
          href={routes.home()}
          aria-label="makhzan, home"
          className="mt-1 flex h-11 shrink-0 items-center"
        >
          <Logo className="text-lg" />
        </Link>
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
        <div className="flex flex-[1_1_100%] flex-wrap items-center gap-x-6 gap-y-3 md:mt-1 md:h-11 md:flex-[1_1_auto] md:justify-end">
          <ThemeToggle />
          <p className="text-ink-2">
            Made by{" "}
            <a href="https://merope.dev" className="text-link underline">
              Merope
            </a>
          </p>
        </div>
      </div>
    </footer>
  );
}
