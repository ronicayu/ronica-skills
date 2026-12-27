import { useEffect, useRef, useState } from "react";
import { ChevronLeftIcon, ChevronRightIcon, ExternalLinkIcon, ImageOffIcon, Maximize2Icon, Minimize2Icon, XIcon } from "lucide-react";
import { Dialog } from "radix-ui";
import { Button } from "@/components/ui/registry-button";
import type { Picture } from "@/lib/pictures";
import { cn } from "@/lib/utils";
import { s } from "@/strings";

const SWIPE = 60;

interface PicturesProps {
  pictures: Picture[];
  src: (link: string) => string;
  /** The one that is open, or null. */
  at: number | null;
  onAt: (at: number | null) => void;
  lang: string;
}

function Image({ picture, src, className, lazy }: { picture: Picture; src: string; className?: string; lazy?: boolean }) {
  const [failed, setFailed] = useState(false);
  if (failed)
    return (
      <span className="flex size-full min-h-24 flex-col items-center justify-center gap-1.5 p-3 text-xs text-muted-foreground">
        <ImageOffIcon aria-hidden className="size-5" />
        {s.pictures.failed}
      </span>
    );
  return <img src={src} alt={picture.caption} loading={lazy ? "lazy" : undefined} draggable={false} className={className} onError={() => setFailed(true)} />;
}

/** The pictures of a decision as a row of small ones. Each opens in the window, and there the others are one step away. */
export function Pictures({ pictures, src, at, onAt, lang }: PicturesProps) {
  const [full, setFull] = useState(false);
  const start = useRef<{ x: number; y: number } | null>(null);
  const row = useRef<HTMLUListElement>(null);
  const shown = at === null ? undefined : pictures[at];
  const step = (by: number) => {
    if (at !== null && pictures[at + by]) onAt(at + by);
  };
  useEffect(() => setFull(false), [at]);
  if (!pictures.length) return null;

  return (
    <section aria-label={s.pictures.title}>
      <ul ref={row} className="-m-1 flex snap-x scroll-px-1 gap-3 overflow-x-auto p-1" data-pictures>
        {pictures.map((picture, n) => (
          <li key={picture.link} className="w-56 shrink-0 snap-start sm:w-64">
            <button type="button" aria-label={s.pictures.open(n + 1, pictures.length, picture.caption)} onClick={() => onAt(n)} className="group flex w-full cursor-zoom-in flex-col gap-1.5 rounded-lg text-left outline-offset-2 focus-visible:outline-2 focus-visible:outline-focus-ring">
              <span className="block h-36 w-full overflow-hidden rounded-lg border bg-card group-hover:border-input sm:h-40">
                <Image picture={picture} src={src(picture.link)} lazy className="size-full object-cover object-top" />
              </span>
              <span className="line-clamp-2 text-xs text-muted-foreground [overflow-wrap:anywhere]" lang={lang}>
                {picture.caption}
              </span>
            </button>
          </li>
        ))}
      </ul>
      <Dialog.Root open={shown !== undefined} onOpenChange={(open) => !open && onAt(null)}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-50 bg-black/60" />
          <Dialog.Content
            aria-describedby={undefined}
            className="fixed inset-0 z-50 flex flex-col bg-background outline-none md:inset-4 md:overflow-hidden md:rounded-lg md:border"
            onCloseAutoFocus={(event) => {
              event.preventDefault();
              row.current?.querySelector("button")?.focus({ preventScroll: true });
            }}
            onKeyDown={(event) => {
              if (event.key === "ArrowLeft") step(-1);
              if (event.key === "ArrowRight") step(1);
            }}
          >
            {shown && at !== null && (
              <>
                <header className="flex items-center gap-1 border-b py-2 pr-2 pl-4 pt-[max(0.5rem,env(safe-area-inset-top))]">
                  <Dialog.Title className="line-clamp-2 min-w-0 flex-1 text-sm font-medium [overflow-wrap:anywhere]" lang={lang}>
                    {shown.caption}
                  </Dialog.Title>
                  <Button variant="ghost" size="icon" className="pointer-coarse:size-10" aria-pressed={full} aria-label={full ? s.pictures.fit : s.pictures.larger} title={full ? s.pictures.fit : s.pictures.larger} onClick={() => setFull(!full)}>
                    {full ? <Minimize2Icon /> : <Maximize2Icon />}
                  </Button>
                  <Button asChild variant="ghost" size="icon" className="pointer-coarse:size-10">
                    <a href={shown.link} target="_blank" rel="noopener noreferrer" aria-label={s.pictures.source} title={s.pictures.source}>
                      <ExternalLinkIcon />
                    </a>
                  </Button>
                  <Dialog.Close asChild>
                    <Button variant="ghost" size="icon" className="pointer-coarse:size-10" aria-label={s.common.close}>
                      <XIcon />
                    </Button>
                  </Dialog.Close>
                </header>
                <div
                  tabIndex={0}
                  role="group"
                  aria-label={s.pictures.count(at + 1, pictures.length)}
                  className={cn("min-h-0 flex-1 bg-muted focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-focus-ring", full ? "overflow-auto" : "flex items-center justify-center p-2")}
                  onTouchStart={(event) => (start.current = event.touches.length === 1 && !full ? { x: event.touches[0].clientX, y: event.touches[0].clientY } : null)}
                  onTouchEnd={(event) => {
                    const from = start.current;
                    start.current = null;
                    if (!from) return;
                    const dx = event.changedTouches[0].clientX - from.x;
                    if (Math.abs(dx) > SWIPE && Math.abs(dx) > 2 * Math.abs(event.changedTouches[0].clientY - from.y)) step(dx < 0 ? 1 : -1);
                  }}
                >
                  <Image key={shown.link} picture={shown} src={src(shown.link)} className={full ? "max-w-none" : "max-h-full max-w-full object-contain"} />
                </div>
                {pictures.length > 1 && (
                  <footer className="flex items-center justify-center gap-4 border-t py-2 pb-[max(0.5rem,env(safe-area-inset-bottom))]">
                    <Button variant="outline" size="icon" className="pointer-coarse:size-10" aria-label={s.pictures.previous} disabled={at === 0} onClick={() => step(-1)}>
                      <ChevronLeftIcon />
                    </Button>
                    <span aria-live="polite" className="text-muted-foreground">{s.pictures.count(at + 1, pictures.length)}</span>
                    <Button variant="outline" size="icon" className="pointer-coarse:size-10" aria-label={s.pictures.next} disabled={at === pictures.length - 1} onClick={() => step(1)}>
                      <ChevronRightIcon />
                    </Button>
                  </footer>
                )}
              </>
            )}
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </section>
  );
}
