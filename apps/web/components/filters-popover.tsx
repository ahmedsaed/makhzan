"use client";

import { useEffect, useRef } from "react";

import { FILTERS_ID, SEARCH_FORM_ID } from "@/lib/filters";

/** How far a swipe down must carry the sheet to close it: 80px or a quarter
 *  of the sheet, at most half (the Browse sheet's rule, kept). */
const threshold = (height: number) => Math.min(Math.max(80, height * 0.25), height * 0.5);
const SPRING_MS = 380;
const SPRING = "cubic-bezier(0.3, 1.35, 0.5, 1)";
const GLIDE_MS = 180;
const GLIDE = "cubic-bezier(0.25, 0.6, 0.4, 1)";

/**
 * The filters panel's box: a native popover (`popover="auto"`), opened by the
 * funnel button in the header's field and the phone's pill through
 * `popovertarget`, so it opens, closes on Escape or a click outside, and
 * returns focus, all without JavaScript. It is not modal: nothing outside it
 * is made inert, and Tab moves from the funnel into it and on out of it. Its
 * look and placement are in globals.css (`[data-filters-panel]`): a bottom
 * sheet on a phone, a panel hanging under the field from `md`.
 *
 * What it adds with JavaScript:
 *
 * - **Closing applies** (the owner's decision, December 2026). However the
 *   panel closes (Close, Escape, a tap outside, a swipe down), if anything in
 *   it changed since it opened, the form is submitted as Show results would
 *   submit it. Nothing changed, and closing only closes, so a stray tap
 *   outside costs nothing. A price the browser refuses (below 0) opens the
 *   panel again on the field instead of losing it.
 * - A swipe down on the sheet's top bar closes it, on a phone: the sheet
 *   follows the finger; let go past the threshold or with a flick and it
 *   glides out, else it springs back.
 * - It tells each invoker whether the panel is open (`aria-expanded`), which
 *   browsers do not all say for a popover's invoker.
 */
export function FiltersPopover({
  labelledBy,
  freshByDefault,
  className,
  children,
}: {
  labelledBy: string;
  /** The page's own default for Checked recently (lib/results-query.ts):
   *  the header's submit reads it to write the shortest URL. */
  freshByDefault: boolean;
  className?: string;
  children: React.ReactNode;
}) {
  const panel = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const element = panel.current;
    if (!element) return;
    const invokers = () =>
      document.querySelectorAll(`[popovertarget="${FILTERS_ID}"][aria-haspopup]`);
    const expanded = (open: boolean) => {
      for (const invoker of invokers()) invoker.setAttribute("aria-expanded", String(open));
    };
    expanded(false);

    const form = () => document.getElementById(SEARCH_FORM_ID) as HTMLFormElement | null;
    // What the panel's controls said when it opened.
    let opened: string | null = null;
    // Set by a submit (Show results, Enter): its own close must not submit again.
    let submitted = false;
    const onSubmit = () => {
      submitted = true;
      // No condition ticked means every one, so the boxes say so: the address
      // may not change, and then nothing redraws them.
      const boxes = [...element.querySelectorAll<HTMLInputElement>("input[name=condition]")];
      if (!boxes.some((box) => box.checked)) for (const box of boxes) box.checked = true;
    };

    const onToggle = (event: Event) => {
      const open = (event as ToggleEvent).newState === "open";
      expanded(open);
      if (open) {
        opened = snapshot(element);
        submitted = false;
        return;
      }
      settle(element);
      const before = opened;
      opened = null;
      if (submitted || before === null || !element.isConnected) return;
      if (snapshot(element) === before) return;
      const search = form();
      if (!search) return;
      if (!search.checkValidity()) {
        // A value the browser refuses: show it rather than drop the change.
        element.showPopover();
        search.reportValidity();
        return;
      }
      const apply = element.querySelector<HTMLButtonElement>("[data-filters-apply]");
      search.requestSubmit(apply ?? undefined);
    };

    element.addEventListener("toggle", onToggle);
    const search = form();
    search?.addEventListener("submit", onSubmit);
    return () => {
      element.removeEventListener("toggle", onToggle);
      search?.removeEventListener("submit", onSubmit);
      for (const invoker of invokers()) invoker.removeAttribute("aria-expanded");
    };
  }, []);

  useSwipeToClose(panel);

  return (
    <div
      ref={panel}
      id={FILTERS_ID}
      popover="auto"
      role="dialog"
      aria-labelledby={labelledBy}
      data-filters-panel
      data-fresh-by-default={String(freshByDefault)}
      className={className}
    >
      {children}
    </div>
  );
}

/** The panel's controls as they stand: what a close compares. */
function snapshot(panel: HTMLElement): string {
  return [...panel.querySelectorAll<HTMLInputElement>("input")]
    .map((input) =>
      input.type === "checkbox" || input.type === "radio"
        ? `${input.name}=${input.value}:${input.checked}`
        : `${input.name}=${input.value}`,
    )
    .join("&");
}

/** No inline motion left on the sheet. */
function settle(panel: HTMLElement) {
  panel.style.removeProperty("transform");
  panel.style.removeProperty("transition");
}

function reducedMotion() {
  return (
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}

/**
 * Swipe down on the sheet's top bar (`[data-sheet-handle]`) to close it, below
 * `md` only. Kept small: the finger moves the sheet; let go past the threshold,
 * or with a flick faster than 0.5px/ms, and it glides out and closes (which
 * applies a change, as any close does); otherwise it springs back.
 */
function useSwipeToClose(panel: React.RefObject<HTMLDivElement | null>) {
  useEffect(() => {
    const sheet = panel.current;
    const handle = sheet?.querySelector<HTMLElement>("[data-sheet-handle]");
    if (!sheet || !handle) return;
    let drag: {
      y0: number;
      y: number;
      t: number;
      vy: number;
      dy: number;
      captured: boolean;
    } | null = null;
    let timer = 0;
    const narrow = () =>
      typeof window.matchMedia !== "function" || !window.matchMedia("(min-width: 48rem)").matches;

    const down = (event: PointerEvent) => {
      if (!narrow() || (event.target as HTMLElement).closest("button")) return;
      window.clearTimeout(timer);
      drag = {
        y0: event.clientY,
        y: event.clientY,
        t: event.timeStamp,
        vy: 0,
        dy: 0,
        captured: false,
      };
    };
    const move = (event: PointerEvent) => {
      if (!drag) return;
      const raw = event.clientY - drag.y0;
      // Captured once it is plainly a drag, so a press stays a click.
      if (!drag.captured) {
        if (Math.abs(raw) <= 4) return;
        try {
          handle.setPointerCapture(event.pointerId);
        } catch {
          // A pointer no longer active cannot be captured.
        }
        drag.captured = true;
        sheet.style.transition = "none";
      }
      const dt = event.timeStamp - drag.t;
      if (dt > 0) drag.vy = 0.8 * ((event.clientY - drag.y) / dt) + 0.2 * drag.vy;
      drag.y = event.clientY;
      drag.t = event.timeStamp;
      // Down follows the finger; up resists, and stops at 16px.
      drag.dy = raw >= 0 ? raw : -16 * (1 - Math.exp(raw / 40));
      sheet.style.transform = `translateY(${drag.dy}px)`;
    };
    const up = (event: PointerEvent) => {
      const d = drag;
      drag = null;
      if (handle.hasPointerCapture(event.pointerId)) handle.releasePointerCapture(event.pointerId);
      if (!d?.captured) return;
      if (event.timeStamp - d.t > 80) d.vy = 0; // held still before letting go
      const height = sheet.offsetHeight;
      if (d.dy > threshold(height) || d.vy > 0.5) {
        if (reducedMotion()) {
          sheet.hidePopover();
          return;
        }
        sheet.style.transition = `transform ${GLIDE_MS}ms ${GLIDE}`;
        sheet.style.transform = `translateY(${height}px)`;
        timer = window.setTimeout(() => {
          if (sheet.matches(":popover-open")) sheet.hidePopover();
          settle(sheet);
        }, GLIDE_MS);
      } else {
        sheet.style.transition = reducedMotion() ? "none" : `transform ${SPRING_MS}ms ${SPRING}`;
        sheet.style.transform = "translateY(0px)";
        timer = window.setTimeout(() => settle(sheet), SPRING_MS + 40);
      }
    };

    handle.addEventListener("pointerdown", down);
    handle.addEventListener("pointermove", move);
    handle.addEventListener("pointerup", up);
    handle.addEventListener("pointercancel", up);
    return () => {
      window.clearTimeout(timer);
      handle.removeEventListener("pointerdown", down);
      handle.removeEventListener("pointermove", move);
      handle.removeEventListener("pointerup", up);
      handle.removeEventListener("pointercancel", up);
    };
  }, [panel]);
}
