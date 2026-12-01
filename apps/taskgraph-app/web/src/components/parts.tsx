import { Check } from "lucide-react";
import type { ReactNode } from "react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { cn } from "@/lib/utils";

export const gridClass = "grid grid-cols-[minmax(0,1fr)] gap-6 min-[960px]:grid-cols-[minmax(0,760px)_280px] min-[960px]:justify-center";
export const headClass = "mb-3.5 flex flex-wrap items-end justify-between gap-3";
export const titleClass = "text-2xl leading-[30px] font-bold tracking-[-.01em]";

export function Dot({ on = true, className }: { on?: boolean; className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={cn("size-2 flex-none rounded-full", on ? "bg-ok shadow-[0_0_0_3px_var(--ok-soft)]" : "bg-faint shadow-[0_0_0_3px_var(--accent)]", className)}
    />
  );
}

export function Rail({ label, children }: { label: string; children: ReactNode }) {
  return (
    <aside className="hidden min-[960px]:sticky min-[960px]:top-[120px] min-[960px]:block min-[960px]:self-start" aria-label={label}>
      <div className="flex flex-col gap-3.5">{children}</div>
    </aside>
  );
}

export function RailPanel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Card className="gap-3 py-4 shadow-(--shadow)">
      <CardHeader className="px-4">
        <h2 className="text-xs font-semibold tracking-[.06em] text-muted-foreground uppercase">{title}</h2>
      </CardHeader>
      <CardContent className="px-4">{children}</CardContent>
    </Card>
  );
}

export function Stat({ swatch, label, value }: { swatch: string; label: string; value: number }) {
  return (
    <div className="flex items-center justify-between py-1.5 text-sm">
      <span>
        <i className={cn("mr-2 inline-block size-2.5 rounded-[3px]", swatch)} />
        {label}
      </span>
      <b className="text-base">{value}</b>
    </div>
  );
}

export const btn = "h-11 rounded-[10px] px-4 font-semibold";
export const btnOutline = `${btn} bg-card shadow-none dark:bg-card dark:hover:bg-accent`;

const banner = {
  bad: "bg-urgent-soft text-foreground [&>svg]:text-urgent",
  warn: "bg-soon-soft text-foreground [&>svg]:text-soon",
} as const;

export function Banner({ kind, icon, role, children }: { kind: keyof typeof banner; icon: ReactNode; role?: "alert" | "status"; children: ReactNode }) {
  return (
    <Alert className={cn("mb-3.5 items-center border-transparent px-3.5 py-2.5 leading-5", banner[kind])} role={role}>
      {icon}
      <AlertDescription className="flex flex-wrap items-center gap-x-3 gap-y-2 text-foreground">{children}</AlertDescription>
    </Alert>
  );
}

export function EmptyState({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Card className="items-center gap-0 border-dashed border-input px-5 pt-12 pb-14 text-center shadow-none">
      <div className="mb-4 grid size-[72px] place-items-center rounded-full bg-ok-soft text-ok">
        <Check className="size-9 stroke-[2.4]" aria-hidden="true" />
      </div>
      <h2 className="mb-1.5 text-2xl">{title}</h2>
      <p className="text-sm text-muted-foreground">{children}</p>
    </Card>
  );
}
