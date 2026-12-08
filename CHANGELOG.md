# Changelog

Notable changes, newest first. Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versions follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

**This file cuts the releases.** The newest dated section is the version on `main`. When CI passes
on a commit whose version has no release yet, the _Release_ workflow tags that commit, publishes the
section as the release notes, and gives the commit's images the version as a tag. To release: move
what is under `[Unreleased]` into a new `## [x.y.z] — YYYY-MM-DD` section and merge it. Releasing
does not deploy; see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md#releases).

Each section opens with one bold sentence, the headline: it is what the release is read as, here, on
GitHub and on [merope.dev's changelog](https://merope.dev/changelog). `scripts/release.py check`
(run by CI) refuses a section without one.

This file starts at `1.0.0`. Everything before it is in the git history and
[docs/ROADMAP.md](docs/ROADMAP.md).

## [Unreleased]

### Fixed

- A new search keeps where you are. Searching from a category page used to search
  its whole department, and searching from filtered results kept only the query.
  Now the category, department or shop you narrowed to is kept, shown as a chip
  beside the search ("Bearings", "Integrated Circuits at Shop A"); tap its ✕ to
  search everywhere. In stock, Checked recently, 2+ shops and the sort are kept
  too; the price range is not. This works with JavaScript off.
- Department and shop pages have one search box, not two.

## [1.0.0] — 2026-12-08

**makhzan's first release: one place to search what Egypt's hardware and electronics shops sell.**

### Added

- Search across the public catalogues of shops in Egypt, by name or part number,
  with each result showing who has it, at what price, and whether it is in stock.
- Departments well past electronics: tools, electrical, piping, timber, welding,
  safety gear and more.
- One page per product when several shops sell the same part, matched by part
  number and, where listings name it differently, by local models.
- Price history on every product, and results not checked recently marked as such.
- Shop pages with contact details, and links to shops tagged so they can see the
  visits makhzan sends them.
- An MCP server, so Claude, ChatGPT and other assistants can search makhzan.
  Read-only, no account. See [/for-ai-assistants](https://makhzan.merope.dev/for-ai-assistants).
- Open source under Apache-2.0.
