import { useLayoutEffect, useRef, useState } from "react";
import { Markdown } from "@/lib/markdown";
import type { Picture } from "@/lib/pictures";
import { cn } from "@/lib/utils";
import { s } from "@/strings";
import { Pictures } from "./Pictures";
import { Button } from "./ui/registry-button";

interface DescriptionProps {
  text: string;
  lang: string;
  /** Where the answers stand below it, a long text is cut so that they stay near, and a button opens it. The pictures are never cut. */
  clamp?: boolean;
  pictures: Picture[];
  src: (link: string) => string;
}

/** The text of a decision and its pictures. A link to a picture opens it here. */
export function Description({ text, lang, clamp = false, pictures, src }: DescriptionProps) {
  const [at, setAt] = useState<number | null>(null);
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
      {pictures.length > 0 && (
        <div className="mb-4">
          <Pictures pictures={pictures} src={src} at={at} onAt={setAt} lang={lang} />
        </div>
      )}
      <div ref={box} className={cn("leading-relaxed [overflow-wrap:anywhere] *:last:mb-0", clamp && !open && "max-xl:max-h-56 max-xl:overflow-hidden", clamp && !open && overflows && "max-xl:mask-b-from-60%")} lang={lang} data-description data-open={open}>
        <Markdown
          text={text}
          onPicture={(href) => {
            const n = pictures.findIndex((p) => p.link === href);
            if (n >= 0) setAt(n);
            return n >= 0;
          }}
        />
      </div>
      {clamp && (overflows || open) && (
        <Button variant="link" size="sm" className="mt-1 px-0 xl:hidden" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? s.common.showLess : s.common.showMore}
        </Button>
      )}
    </div>
  );
}
