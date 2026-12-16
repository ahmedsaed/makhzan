/**
 * The contact page's copy (/contact): which way reaches us for what. There is
 * no form and no endpoint; every route is a link or a `mailto:`.
 *
 * Two addresses, on purpose: crawler@ (CONTACT_EMAIL, lib/content/crawling.ts)
 * is for shops and for personal-data requests, as /how-we-crawl, /for-suppliers
 * and /privacy already say; hello@ is Merope's general address, for
 * everything else (the owner's choice, November 2026).
 */
import type { Article, ArticleBlock, ArticleSection } from "@/lib/content/article";
import { CONTACT } from "@/lib/content/articles";
import { CONTACT_EMAIL } from "@/lib/content/crawling";
import type { Rich } from "@/lib/content/prose";
import { routes } from "@/lib/routes";

/** Merope's general address: ideas, a shop to add, press, other questions. */
export const HELLO_EMAIL = "hello@merope.dev";

/** The label of the button beside each product's title (components/report-problem.tsx). */
export const REPORT_LABEL = "Report a problem";

const p = (...text: Rich): ArticleBlock => ({ kind: "p", text });
const email = (address: string): ArticleBlock => ({
  kind: "action",
  label: "Email",
  name: `Email ${address}`,
  href: `mailto:${address}`,
});

const sections: ArticleSection[] = [
  {
    id: "wrong",
    title: "A price, stock or product is wrong",
    nav: "Something is wrong",
    blocks: [
      p(
        "Use ",
        { flag: REPORT_LABEL },
        " beside the product’s title. It sends us the product and the offers as you saw them, so we can fix it. To buy, or about an order, contact the shop: its details are on the product and shop pages.",
      ),
    ],
  },
  {
    id: "shops",
    title: "You run a shop",
    blocks: [
      p(
        "Remove your shop, add it, correct its details, or ask about how our crawler reads your site.",
      ),
      { kind: "action", label: "For suppliers", href: routes.forSuppliers(), primary: true },
    ],
  },
  {
    id: "data",
    title: "Your personal data",
    blocks: [
      p(
        "To ask what we hold about you, or to correct or delete it, write to ",
        { mono: CONTACT_EMAIL },
        ", as ",
        { link: "Privacy", href: routes.privacy() },
        " explains. Include your report’s reference (like R-1234) or the email you gave.",
      ),
      email(CONTACT_EMAIL),
    ],
  },
  {
    id: "else",
    title: "Anything else",
    blocks: [
      p(
        "Ideas, a shop we should know about, press, or a question this site doesn’t answer: ",
        { mono: HELLO_EMAIL },
        ".",
      ),
      email(HELLO_EMAIL),
    ],
  },
];

export const contactArticle: Article = {
  ...CONTACT,
  updated: "13 November 2026",
  lead: [
    [
      "makhzan has no contact form. Pick what fits, and it reaches the right place. Many questions are answered in the ",
      { link: "FAQ", href: routes.faq() },
      ".",
    ],
  ],
  sections,
};
