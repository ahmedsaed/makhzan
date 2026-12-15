/**
 * The copy of /how-we-use-ai: the one job AI does on makhzan (deciding whether
 * two shops' listings are the same product), what the models see, what
 * overrules them, how they were checked, and their limits.
 *
 * A living policy page, like /how-we-crawl: if any of it stops being true,
 * change the matching or change the page. Every claim is held true elsewhere,
 * and must change with it:
 *
 * - the models, the departments served and the thresholds:
 *   packages/schemas/makhzan_schemas/ai/policy.py (`MODELS`, `DOMAINS`, `POLICIES`). The
 *   departments are `AI_DEPARTMENTS` below, held equal to `policy.DOMAINS` by
 *   tests/how-we-use-ai-copy.test.tsx: the copy about a department is shown only while the
 *   pipeline serves it, so serving one is a change to both, in one pull request;
 * - each department's checks: makhzan_schemas/ai/vetoes.py (electronics) and
 *   vetoes_computer_hardware.py (`computerHardwareChecks` summarises them);
 * - the two judges in turn, both reading orders, the lower score counting:
 *   makhzan_schemas/ai/pipelines.py; the fields shown, no price, the 150-word
 *   cap, the rules summarised below: makhzan_schemas/ai/prompt.py (`RULES`);
 * - candidates by title-word overlap, ten per listing, vetoes and rulings first,
 *   re-asked on a change: makhzan_schemas/ai/candidates.py;
 * - AI acting last, joining only, checked against every member, mutual best
 *   match per shop: makhzan_schemas/grouping.py (`_ai_phase`), ai/decisions.py;
 * - the off switch: makhzan_schemas/ai/mode.py;
 * - the dated figures (229/227, 80 of 80, 1,048 → 3,130, 19 and 27 November):
 *   docs/ai/decision-review.md. They are history, and stay true as such. Computer hardware's
 *   (198 fresh pairs, 63 of 63): docs/ai/departments.md §5.4;
 * - the badge's words: `AI_TITLE` (lib/shop-view.ts) and the report reason
 *   (`REASONS`, lib/report.ts), imported so they cannot drift.
 *
 * Never named here: hosts, addresses, the network the models sit on, or the
 * hardware they run on. tests/how-we-use-ai-copy.test.tsx holds the page to that (the
 * computer-hardware checks name processors and graphics chips as products sold, not as
 * anything the models run on).
 */
import type { Article, ArticleBlock, ArticleSection } from "@/lib/content/article";
import { HOW_WE_USE_AI } from "@/lib/content/articles";
import { HELLO_EMAIL, REPORT_LABEL } from "@/lib/content/contact";
import type { Rich } from "@/lib/content/prose";
import { REASONS } from "@/lib/report";
import { routes } from "@/lib/routes";
import { AI_TITLE } from "@/lib/shop-view";

/**
 * The departments AI matching serves, as `policy.DOMAINS` names them (a test holds the two
 * equal). The page is written for each set it can be; a department it has no copy for is an
 * error, never a silent omission.
 */
export const AI_DEPARTMENTS: readonly string[] = ["electronics", "computer-hardware"];

const ELECTRONICS = "electronics";
const COMPUTER_HARDWARE = "computer-hardware";
const WRITTEN_FOR = new Set([ELECTRONICS, COMPUTER_HARDWARE]);

const p = (...text: Rich): ArticleBlock => ({ kind: "p", text });
const ul = (...items: Rich[]): ArticleBlock => ({ kind: "ul", items });

const offersNotSame = REASONS.find((r) => r.key === "offers_not_same")!.title;

const lead: Rich[] = [
  [
    "makhzan uses AI for one job: deciding whether two listings from different shops are the same product, so that one page can show both shops’ offers side by side. Everything else on makhzan, from reading a shop’s prices to sorting products into categories to ordering search results, is done by rules we wrote, and some of it by people.",
  ],
  [
    "This page explains that one job in full: what the models see, how they decide, what overrules them, how we checked them, and where they fall short. Wherever AI made a match, the product page says so.",
  ],
];

/**
 * What computer hardware's checks refuse (ai/vetoes_computer_hardware.py), shown only while the
 * department is served. Exported so the copy test can tell its product words (processors,
 * graphics chips) from words about where the models run.
 */
export const computerHardwareChecks: ArticleBlock = p(
  "Computer hardware has checks of its own, because one model is often sold in versions that differ in a single detail. They never put together two listings that differ in colour (a listing that names no colour is taken to be the black one, except a laptop or desktop, whose colour is then unknown), a processor sold boxed and one sold as a tray, capacity (1 TB and 2 TB, 16 GB and 32 GB, two 8 GB sticks and one 16 GB stick), memory speed, wattage, screen size or refresh rate, a model and its suffixed version (a 4070 and a 4070 SUPER), the processor or graphics chip, an item alone and a bundle with something more (a cooler, a game, a power supply), a UK plug and an EU one, or two laptop models with the same specifications. In computer hardware a listing is only compared with listings in its own category, and a listing that offers several capacities or colours on one page is left out of AI matching altogether.",
);

function sectionsFor(departments: readonly string[]): ArticleSection[] {
  const hardware = departments.includes(COMPUTER_HARDWARE);
  return [
    {
      id: "problem",
      title: "The problem: the same part, described differently",
      nav: "The problem",
      blocks: [
        p(
          "Egyptian shops describe the same part in different ways. One calls it “ESP32 Development Board 30 pin”, another “ESP-WROOM-32 DevKit V1 Type-C”, a third writes the title in Arabic. Most of makhzan’s matching is done by rules: we read part numbers out of titles, and put two shops’ listings on one page when they share a part number and their titles agree. Rules are predictable, but they are cautious by design, and they miss two listings of the same part that are worded too differently.",
        ),
        p(
          "We would rather miss a match than make a wrong one. A missed match means a product page shows one shop when it could have shown two. A wrong match is worse: it puts two different things on one page and shows a price range that is not real. So the AI’s job is narrow. It looks for matches the rules missed, and it may only add them under the same checks the rules obey.",
        ),
      ],
    },
    {
      id: "pipeline",
      title: "What happens to a pair of listings",
      nav: "A pair of listings",
      blocks: [
        ...(hardware
          ? [
              p(
                { strong: "Finding candidates." },
                " Each time the catalogue is rebuilt, we take every listing in electronics and in computer hardware that is new or has changed and find the ten listings from other shops in the same department whose titles share the most words with it. This step is plain word overlap, not AI, and listings are never compared across departments. Before anything reaches a model, a pair is dropped if our rules already refuse it, and each department has its own checks. In both, two listings from the same shop never match, nor do two whose prices are too far apart. In electronics, nor do titles that state different values (30 pins and 38 pins, a 10-pack and a 100-pack) or different forms (a bare chip and a module). A pair our rules have already put on one page, or one a person has already ruled on, is not put to the models either.",
              ),
              computerHardwareChecks,
            ]
          : [
              p(
                { strong: "Finding candidates." },
                " Each time the catalogue is rebuilt, we take every electronics listing that is new or has changed and find the ten listings from other shops whose titles share the most words with it. This step is plain word overlap, not AI. Before anything reaches a model, a pair is dropped if our rules already refuse it: two listings from the same shop never match, nor do titles that state different values (30 pins and 38 pins, a 10-pack and a 100-pack), different forms (a bare chip and a module) or prices too far apart. A pair our rules have already put on one page, or one a person has already ruled on, is not put to the models either.",
              ),
            ]),
        p(
          { strong: "Two judges." },
          " Each remaining pair is read by two small AI models in turn. The first gives a score for how likely the two listings are the same product. Below its threshold, the answer is “not the same” and the pair stops there. Above it, the second model reads the pair and must clear a stricter threshold. Only a pair both models pass is recorded as “the same”. Each model reads a pair twice, with the two listings swapped, and the lower of its two scores is the one that counts: a model that is only confident when it reads the listings in one order is not confident. When the first reading already falls short, the second is skipped, since it could not change the answer.",
        ),
        p(
          { strong: "The rebuild, where AI goes last." },
          ` Decisions are stored, not acted on at once. When the catalogue is next rebuilt, the rules and any rulings people have made form every product first. Only then may an AI “same” join two products together, and only if the join passes every check against every listing on both sides, not just the two the model compared: ${hardware ? "no shop twice, none of the department’s checks refusing it" : "no shop twice, no conflicting values or forms"}, no price gap that gives it away, and no person’s ruling against it. If the first model was confident that any two of those listings are not the same, the join is blocked. And a pair counts only when each listing is the other’s best match in that shop.`,
        ),
        p(
          "Because AI goes last, it can only join products; it never splits one the rules made. Because the rebuild works from stored decisions, it comes out the same every time, and we can preview a change before it reaches the site. When a listing’s text changes, the models are asked again, and the old decision stands until the new one replaces it.",
        ),
        p(
          "The first model also scores pairs our rules matched, as a check on the rules. Those scores are only recorded: they never split or change a product.",
        ),
      ],
    },
    {
      id: "inputs",
      title: "What the models see, and what they do not",
      nav: "What the models see",
      blocks: [
        p(
          "For each listing, the models see these fields, each labelled, with “not stated” where the shop gives nothing: the title, the category, the brand, the part number, the pack size (read from the title), the specifications and the description. The first model reads the first 150 words of the description, the second all of it; in the rare case a description is too long for the second model, it is cut from the end.",
        ),
        p(
          "They never see the price, the shop’s name, stock or photos. Price is left out on purpose: within a family of parts everything costs about the same, and a model that leaned on price would match a module to the bare chip on it.",
        ),
        p("Each model is also given the rules we use to label pairs ourselves. In short:"),
        {
          kind: "quote",
          text: [
            "They are the same product unless a stated fact contradicts. A different brand alone does not make a different product, nor do different wording, spelling or language, a drop-in revision in the same package and pinout, or sizes within about 5% of each other. A different value or rating, pin count, package, chip in the same family, stated pack size, or a module against a bare chip makes a different product, and so does one listing that includes something the other lacks, “with cable” or “with I2C adapter”. A detail only one listing states is unknown, not different. Ignore price, shop name, stock and marketing text.",
          ],
        },
        p(
          "The question each model answers is: “Could a buyer take listing A and listing B as the identical part?”",
        ),
        ...(hardware
          ? [
              p(
                "Computer hardware’s pairs are read with these same rules and the same question. What sets its products apart, such as a colour, a capacity or a boxed or tray package, is refused by its own checks before a pair reaches a model.",
              ),
            ]
          : []),
      ],
    },
    {
      id: "models",
      title: "The models",
      blocks: [
        p(
          "The first judge is ",
          { strong: "H2O-Lightning-4B" },
          " and the second is ",
          { strong: "pplx-decider-flash v1.3" },
          ". Both are small, openly published models, and we use them only to answer a yes-or-no question about a pair of listings, never to chat or write. We run 4-bit compressed versions of both with llama.cpp, an open-source program for running models on your own computer. Until 27 November 2026 the first judge was Kev-4B; we replaced it when H2O-Lightning matched its accuracy on our test pairs.",
        ),
        p("They run on machines we own. Shop content is never sent to a hosted AI service."),
      ],
    },
    {
      id: "checked",
      title: "How we checked it before trusting it",
      nav: "How we checked it",
      blocks: [
        p(
          "Before AI matching went live, we built a set of several hundred pairs of real listings and labelled each by hand, “same” or “not the same”, by the rules above. The models’ thresholds were chosen against those labels. On that set, the current pair of judges matched 229 pairs, of which 227 were right; the two they got wrong were borderline cases even for us.",
        ),
        p(
          "Then, before switching it on, we looked at what it would do to the real catalogue. We read 80 products that AI matching would create (under the first judge we used then), chosen partly at random and partly to include the largest and the hardest, each with every listing, its photos and specifications in front of us. All 80 were right. That is a sample, not a guarantee: it means wrong matches are rare, not that there are none.",
        ),
        p(
          "AI matching went live on 19 November 2026, for electronics. It roughly tripled the number of products sold by more than one shop, from 1,048 to 3,130 on the day it was switched on.",
        ),
        ...(hardware
          ? [
              p(
                "Computer hardware was checked the same way before it was added, with its own hand-labelled pairs and its own checks, tuned on some pairs and measured on others they had never seen. On a final set of 198 pairs drawn fresh for that measurement, AI matching made 63 matches and all 63 were right; it found about two in three of the pairs that were the same. The rest stay apart, which costs a match, not a wrong one. Its second judge’s threshold was then lowered a little for this department, which made 67 matches on that set, still all right. AI matching went live for computer hardware on 15 December 2026; its existing listings are matched over the days that follow.",
              ),
            ]
          : []),
      ],
    },
    {
      id: "people",
      title: "Where people decide",
      blocks: [
        p("The models recommend; people set the rules they work under."),
        ul(
          [
            { strong: "People write the rules." },
            " The labelling rules the models are given, the thresholds, which models are used, and whether AI matching is on at all are decisions a person makes, each written down with its date. AI matching has an off switch, and with it off, the catalogue is built exactly as it was before AI.",
          ],
          [
            { strong: "A person’s ruling outranks everything." },
            " When we rule that two listings are, or are not, the same product, that ruling beats both the rules and the AI, and the models are never asked about that pair again.",
          ],
          [
            { strong: "A person reads every report." },
            " If you tell us that offers on a page are not the same product, we read it, and an accepted report becomes one of those rulings.",
          ],
        ),
      ],
    },
    {
      id: "on-the-site",
      title: "How to tell on the site",
      nav: "On the site",
      blocks: [
        p(
          "An offer that is on a product page only because AI matched it carries a small AI badge, “",
          AI_TITLE,
          "”, and the product page says how many of its offers were matched that way. If one of them is not the same product, use ",
          { strong: REPORT_LABEL },
          ` beside the title and choose “${offersNotSame}”; the form marks which offers AI matched. As with any offer, check the shop’s own page before you buy.`,
        ),
      ],
    },
    {
      id: "not-ai",
      title: "What does not use AI",
      blocks: [
        ul(
          [
            { strong: "Reading shops’ sites." },
            " Our crawler follows fixed rules; ",
            { link: "How we crawl", href: routes.howWeCrawl() },
            " sets them out.",
          ],
          [
            { strong: "Prices and stock." },
            " Read from what each shop publishes, by rules for each kind of shop platform.",
          ],
          [
            { strong: "Categories." },
            " A shop’s own categories are mapped to ours by fixed tables that a person checks. Where a shop has none we can use, keyword rules place a product by its title, and when a product sits in several of a shop’s categories, a fixed rule picks one.",
          ],
          [
            { strong: "Part numbers." },
            " Read out of titles by rules written for each department.",
          ],
          [
            { strong: "Search." },
            " Results are ordered by how well their words match what you typed, or by the sort you choose.",
          ],
          [
            { strong: "Checking new listings." },
            " A listing whose title we could not read is held back by a simple rule for a person to look at.",
          ],
          [
            { strong: "Writing." },
            " Every title, description and specification on makhzan is the shop’s own. We do not generate, summarise or translate any of it, and there is no chatbot.",
          ],
        ),
      ],
    },
    {
      id: "limits",
      title: "Limits",
      blocks: [
        ul(
          hardware
            ? [
                { strong: "Two departments." },
                " AI matching runs in electronics and computer hardware. Other departments are matched by rules alone, and most have no part-number rules yet, so their listings are put together less often.",
              ]
            : [
                { strong: "Electronics only." },
                " AI matching runs in the electronics department. Other departments are matched by rules alone, and most have no part-number rules yet, so their listings are put together less often.",
              ],
          [
            { strong: "Text only." },
            " The models read what the shops wrote. Two listings that describe different things in nearly the same words can fool them, and so can a listing whose title says less than its photo shows.",
          ],
          [
            { strong: "It can be wrong." },
            " The checks above make wrong matches rare, not impossible. That is why every AI match is marked.",
          ],
          [
            { strong: "It is not instant." },
            " Pairs are compared once a day, in the morning, Egypt time, in a queue, so a new listing can wait a day or more to be matched.",
          ],
          [
            { strong: "Not built yet." },
            " Accepted reports become rulings, but do not yet feed back into how the models are tested. Other uses we have considered, such as grouping one product’s options or suggesting categories, are not built; if we add one, we will test it the same way first and say so here.",
          ],
        ),
      ],
    },
    {
      id: "shop-content",
      title: "AI and shop content",
      nav: "Shop content",
      blocks: [
        p(
          "What shops publish is used to run makhzan: to show it, with a link to the shop, and to match listings. We do not sell or license it, and we do not let anyone else train AI models on it: our robots.txt refuses the known AI training crawlers by name and asks every other crawler not to train on our pages. Search engines and AI assistants may still read our pages, as they can read the shops’ own.",
        ),
        p(
          "Questions about any of this: write to ",
          { email: HELLO_EMAIL },
          ", or see ",
          { link: "Contact", href: routes.contact() },
          ".",
        ),
      ],
    },
  ];
}

/** The page for a set of served departments; one the page has no copy for is an error. */
export function aiArticleFor(departments: readonly string[]): Article {
  const unwritten = departments.filter((d) => !WRITTEN_FOR.has(d));
  if (unwritten.length || !departments.includes(ELECTRONICS)) {
    throw new Error(`/how-we-use-ai has no copy for AI matching in: ${departments.join(", ")}`);
  }
  return {
    ...HOW_WE_USE_AI,
    updated: "15 December 2026",
    lead,
    sections: sectionsFor(departments),
  };
}

export const aiArticle: Article = aiArticleFor(AI_DEPARTMENTS);
