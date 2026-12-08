"use client";

import { useEffect, useRef, useState } from "react";

import { cn } from "@/lib/utils";

/**
 * An article's contents, built from its sections (restored from the
 * November 2026 /how-we-crawl design, the owner's preference): a chip row on
 * phones that sticks under the top and scrolls inside itself (the page never
 * does), a sticky rail from `lg`. With JavaScript, the section in view is
 * marked; without it, the links work all the same.
 */
export function Contents({ items }: { items: { href: string; label: string }[] }) {
  const [current, setCurrent] = useState<string | null>(null);
  const list = useRef<HTMLOListElement>(null);

  useEffect(() => {
    if (!("IntersectionObserver" in window)) return;
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) setCurrent(`#${entry.target.id}`);
        }
      },
      { rootMargin: "-30% 0px -60% 0px" },
    );
    for (const { href } of items) {
      const section = document.getElementById(href.slice(1));
      if (section) observer.observe(section);
    }
    return () => observer.disconnect();
  }, [items]);

  useEffect(() => {
    // Keep the marked chip in view on a phone's scrolling row.
    if (!current || window.innerWidth >= 1024 || !list.current) return;
    const link = list.current.querySelector<HTMLAnchorElement>(`a[href="${current}"]`);
    if (link) list.current.scrollTo({ left: link.offsetLeft - 16, behavior: "smooth" });
  }, [current]);

  return (
    <nav
      aria-label="On this page"
      className="sticky top-0 z-20 -mx-4 border-b border-line bg-ground px-4 py-2 md:-mx-6 md:px-6 lg:top-6 lg:mx-0 lg:self-start lg:border-0 lg:bg-transparent lg:p-0"
    >
      <p className="mb-2 ml-3 hidden text-xs font-semibold tracking-wider text-ink-3 uppercase lg:block">
        On this page
      </p>
      <ol
        ref={list}
        className="flex [scrollbar-width:none] gap-1.5 overflow-x-auto lg:flex-col lg:gap-0 lg:overflow-visible"
      >
        {items.map(({ href, label }) => {
          const on = current === href;
          return (
            <li key={href} className="shrink-0">
              <a
                href={href}
                aria-current={on ? "true" : undefined}
                className={cn(
                  "inline-flex min-h-11 items-center rounded-full border px-3.5 text-sm whitespace-nowrap",
                  "lg:min-h-9 lg:rounded-none lg:border-0 lg:border-l-2 lg:bg-transparent lg:px-3 lg:py-1.5 lg:whitespace-normal",
                  on
                    ? "border-chip-on bg-chip-on text-chip-on-ink lg:border-action lg:font-semibold lg:text-ink"
                    : "border-line-strong bg-surface text-ink-2 hover:text-ink lg:border-line",
                )}
              >
                {label}
              </a>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
