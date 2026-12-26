import type { ComponentPropsWithoutRef, ReactNode } from "react"
import { cn } from "cn"

import {
  Empty,
  EmptyContent,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from "@/components/ui/empty"

type EmptyStateProps = Omit<
  ComponentPropsWithoutRef<"div">,
  "title" | "children"
> & {
  icon?: ReactNode
  /** What is missing. */
  title: ReactNode
  /** Why, and when something will be here. */
  description?: ReactNode
  /** The next step: one main button or link, and at most one more. */
  actions?: ReactNode
}

/** What a part shows when it loaded and there is nothing in it. */
export function EmptyState({
  icon,
  title,
  description,
  actions,
  className,
  ...props
}: EmptyStateProps) {
  return (
    <Empty className={cn("px-2 wrap-anywhere", className)} {...props}>
      <EmptyHeader>
        {icon && (
          <EmptyMedia variant="icon" aria-hidden>
            {icon}
          </EmptyMedia>
        )}
        <EmptyTitle>{title}</EmptyTitle>
        {description && <EmptyDescription>{description}</EmptyDescription>}
      </EmptyHeader>
      {actions && (
        <EmptyContent className="flex-row flex-wrap justify-center">
          {actions}
        </EmptyContent>
      )}
    </Empty>
  )
}
