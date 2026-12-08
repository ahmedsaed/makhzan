import { HeaderSearchField } from "@/components/header-search-field";

/**
 * Every page without a route of its own here: the plain field. Not left to
 * default.tsx, which only a full page load renders — moving inside the site
 * from a shop's page to /about would otherwise keep the shop's scope.
 */
export default function Search() {
  return <HeaderSearchField />;
}
