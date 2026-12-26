import * as React from "react"
import { cn } from "cn"

const Textarea = React.forwardRef<
  HTMLTextAreaElement,
  React.ComponentPropsWithoutRef<"textarea">
>(function Textarea({ className, ...props }, ref) {
  return (
    <textarea
      ref={ref}
      data-slot="textarea"
      className={cn(
        "field-sizing-content min-h-16 w-full rounded-lg border border-input bg-card px-2.5 py-1.5 text-base text-foreground placeholder:text-muted-foreground read-only:border-border read-only:bg-muted read-only:text-muted-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring disabled:cursor-not-allowed disabled:opacity-50 aria-invalid:border-destructive aria-invalid:ring-1 aria-invalid:ring-destructive md:text-sm dark:bg-input/15 dark:read-only:bg-muted",
        className
      )}
      {...props}
    />
  )
})

export { Textarea }
