"use client";

import { useEffect, useState, useSyncExternalStore } from "react";

import { cn } from "@/lib/utils";

/**
 * The one thing on /how-we-crawl that needs JavaScript, and the page is whole
 * without it: text to copy as it is, which without JavaScript you select by
 * hand.
 */

const noop = () => () => {};

/** False on the server and in the first client render, true once hydrated. */
function useHydrated(): boolean {
  return useSyncExternalStore(
    noop,
    () => true,
    () => false,
  );
}

/**
 * Text to copy as it is. Without JavaScript the text is still there to
 * select; the button only appears once it can work. `name` says what is
 * copied ("Copy User-Agent"); the outcome is announced through a separate
 * status, so the button's own name stays put.
 */
export function Snippet({ text, name }: { text: string; name: string }) {
  const hydrated = useHydrated();
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");

  useEffect(() => {
    if (state === "idle") return;
    const timer = window.setTimeout(() => setState("idle"), 1600);
    return () => window.clearTimeout(timer);
  }, [state]);

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setState("copied");
    } catch {
      setState("failed");
    }
  }

  return (
    <div className="relative mt-2.5 rounded-card border border-line bg-ground">
      <pre
        className={cn(
          "p-3 font-mono text-[13px] leading-relaxed break-all whitespace-pre-wrap text-ink",
          hydrated && "pr-24",
        )}
      >
        {text}
      </pre>
      {hydrated && (
        <>
          <button
            type="button"
            onClick={copy}
            aria-label={`Copy ${name}`}
            className="absolute top-1.5 right-1.5 min-h-11 rounded-control border-[1.5px] border-line-strong bg-surface px-3 text-[13px] font-semibold text-ink hover:border-ink-3 md:min-h-9"
          >
            <span aria-hidden="true">
              {state === "copied" ? "Copied" : state === "failed" ? "Select to copy" : "Copy"}
            </span>
          </button>
          <span role="status" className="sr-only">
            {state === "copied"
              ? `Copied ${name}`
              : state === "failed"
                ? `Could not copy ${name}; select it to copy`
                : ""}
          </span>
        </>
      )}
    </div>
  );
}
