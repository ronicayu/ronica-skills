import { useLayoutEffect, useRef, useState } from "react";
import { Markdown } from "@/lib/markdown";
import { cn } from "@/lib/utils";
import { s } from "@/strings";
import { Button } from "./ui/button";
import { Collapsible } from "./ui/collapsible";

const CLAMP_LINES = 6;

// The description of a decision under its title: about six lines, and a toggle when the text is longer.
export function Description({ text, lang, className, small }: { text: string; lang: string; className?: string; small?: boolean }) {
  const [open, setOpen] = useState(false);
  const [overflows, setOverflows] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const long = overflows || text.split("\n").length > CLAMP_LINES;

  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const measure = () => setOverflows((was) => (open ? was : el.scrollHeight > el.clientHeight + 1));
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(measure);
    watch.observe(el);
    return () => watch.disconnect();
  }, [text, open]);

  return (
    <Collapsible open={open} onOpenChange={setOpen} className={className}>
      <div
        ref={box}
        className={cn("desc overflow-hidden text-sm leading-[22px] text-foreground", small && "text-xs leading-[18px]", !open && (small ? "max-h-[108px]" : "max-h-[132px]"))}
        lang={lang}
        data-description
        data-open={open}
      >
        <Markdown text={text} />
      </div>
      {long && (
        <Button variant="link" className="h-9 justify-start p-0 text-xs font-semibold" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? s.common.showLess : s.common.showMore}
        </Button>
      )}
    </Collapsible>
  );
}
