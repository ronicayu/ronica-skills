import { useLayoutEffect, useRef, useState } from "react";
import { Markdown } from "@/lib/markdown";
import { cn } from "@/lib/utils";
import { s } from "@/strings";
import { Button } from "./ui/registry-button";

/** The text of a decision. Where the answers stand below it, a long one is cut so that they stay near, and a button opens it. */
export function Description({ text, lang }: { text: string; lang: string }) {
  const [open, setOpen] = useState(false);
  const [overflows, setOverflows] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    const el = box.current;
    if (!el || open) return;
    const measure = () => setOverflows(el.scrollHeight > el.clientHeight + 1);
    measure();
    const watch = new ResizeObserver(measure);
    watch.observe(el);
    return () => watch.disconnect();
  }, [text, open]);

  return (
    <div>
      <div ref={box} className={cn("leading-relaxed [overflow-wrap:anywhere] *:last:mb-0", !open && "max-xl:max-h-56 max-xl:overflow-hidden", !open && overflows && "max-xl:mask-b-from-60%")} lang={lang} data-description data-open={open}>
        <Markdown text={text} />
      </div>
      {(overflows || open) && (
        <Button variant="link" size="sm" className="mt-1 px-0 xl:hidden" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? s.common.showLess : s.common.showMore}
        </Button>
      )}
    </div>
  );
}
