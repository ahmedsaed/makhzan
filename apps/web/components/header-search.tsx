"use client";

import { usePathname, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { SearchField } from "@/components/search-field";
import { departmentLabel } from "@/lib/departments";

/**
 * The header's field, holding the query being shown on /search so it can be
 * edited rather than retyped. It lives in a shared layout that never sees the
 * page's search params, hence a client component reading them.
 *
 * On a shop's page, or a search inside one shop, it searches that shop: a
 * visitor who has narrowed to a shop and types a new part number means "in
 * this shop" too. The scope is a visible, checked "This shop only" box, so
 * unticking it searches every shop, with JavaScript or without.
 *
 * A department's pages, and a search inside one department, work the same
 * way, with "Only in {department}". Those pages once had a second field of
 * their own, "Search in {department}", under the header's: two search boxes
 * on one screen ask the visitor to choose between them (as the home page
 * already avoids, components/site-header.tsx).
 *
 * Keyed on the query and the scope: a new search remounts the uncontrolled
 * input with the new value instead of keeping what was typed before.
 */
export function HeaderSearch({ className }: { className?: string }) {
  const pathname = usePathname();
  // Only /search reads the query string. `useSearchParams` makes the server
  // render the Suspense fallback instead of this field, so a shop's or a
  // department's scope comes from the path alone: rendered on the server, its
  // box is ticked in the HTML and holds without JavaScript.
  if (pathname === "/search") {
    return (
      <Suspense fallback={<SearchField compact className={className} />}>
        <SearchPageField className={className} />
      </Suspense>
    );
  }
  return <ScopedField scope={scopeOfPath(pathname)} q="" className={className} />;
}

function SearchPageField({ className }: { className?: string }) {
  const params = useSearchParams();
  const shop = params.get("shop");
  const domain = params.get("domain");
  return (
    <ScopedField
      scope={shop ? shopScope(shop) : domain ? domainScope(domain) : undefined}
      q={params.get("q") ?? ""}
      className={className}
    />
  );
}

type Scope = { name: string; value: string; label: string };

function ScopedField({ scope, q, className }: { scope?: Scope; q: string; className?: string }) {
  return (
    <SearchField
      key={`${scope?.name ?? ""}:${scope?.value ?? ""}:${q}`}
      compact
      defaultValue={q}
      scopeToggle={scope}
      className={className}
    />
  );
}

const shopScope = (shop: string): Scope => ({ name: "shop", value: shop, label: "This shop only" });
const domainScope = (domain: string): Scope => ({
  name: "domain",
  value: domain,
  label: `Only in ${departmentLabel(domain)}`,
});

function scopeOfPath(pathname: string): Scope | undefined {
  const shop = shopOfPath(pathname);
  if (shop) return shopScope(shop);
  const domain = departmentOfPath(pathname);
  return domain ? domainScope(domain) : undefined;
}

/** `/departments/tools`, or one of its groups or categories → `tools`; anything else → null. */
function departmentOfPath(pathname: string): string | null {
  const match = /^\/departments\/([^/]+)/.exec(pathname);
  return match ? decodeURIComponent(match[1]) : null;
}

/** `/shops/shop-a` → `shop-a`; anything else → null. */
function shopOfPath(pathname: string): string | null {
  const match = /^\/shops\/([^/]+)\/?$/.exec(pathname);
  return match ? decodeURIComponent(match[1]) : null;
}
