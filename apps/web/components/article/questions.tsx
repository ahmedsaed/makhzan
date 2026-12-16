import { ChevronDown } from "lucide-react";

import { Prose } from "@/components/prose";
import type { ArticleQuestion } from "@/lib/content/article";

/**
 * Questions as `<details>` on one card: each opens and closes without
 * JavaScript, and each has an id so it can be linked (`/faq#price-differs`).
 * With JavaScript, a linked question also opens itself (OpenFromHash, which
 * the layout adds once to an article with questions).
 */
export function Questions({ items }: { items: ArticleQuestion[] }) {
  return (
    <div className="mt-3 overflow-hidden rounded-card border border-line bg-surface">
      {items.map((item) => (
        <details
          key={item.id}
          id={item.id}
          data-faq={item.id}
          className="group scroll-mt-[72px] border-b border-line last:border-b-0 lg:scroll-mt-6"
        >
          <summary className="flex min-h-[52px] cursor-pointer list-none items-center justify-between gap-3 px-4 py-2.5 text-[15px] font-semibold text-ink [&::-webkit-details-marker]:hidden">
            {item.question}
            <ChevronDown
              aria-hidden="true"
              className="size-[18px] shrink-0 text-ink-3 transition-transform group-open:rotate-180 motion-reduce:transition-none"
            />
          </summary>
          <div className="flex flex-col gap-3 px-4 pb-3.5 text-[15px] leading-relaxed text-ink-2">
            {item.answer.map((parts, i) => (
              <p key={i}>
                <Prose parts={parts} />
              </p>
            ))}
          </div>
        </details>
      ))}
    </div>
  );
}
