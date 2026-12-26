import * as React from "react"
import { cn } from "cn"

const Input = React.forwardRef<
  HTMLInputElement,
  React.ComponentPropsWithoutRef<"input">
>(function Input({ className, ...props }, ref) {
  return (
    <input
      ref={ref}
      data-slot="input"
      // `scheme-dark` turns the browser's own date picker and its icon dark.
      className={cn(
        "h-8 w-full min-w-0 rounded-lg border border-input bg-card px-2.5 py-1 text-base text-foreground tabular-nums file:inline-flex file:h-6 file:border-0 file:bg-transparent file:text-sm file:font-medium file:text-foreground placeholder:text-muted-foreground read-only:border-border read-only:bg-muted read-only:text-muted-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring disabled:cursor-not-allowed disabled:opacity-50 aria-invalid:border-destructive aria-invalid:ring-1 aria-invalid:ring-destructive md:text-sm dark:bg-input/15 dark:scheme-dark dark:read-only:bg-muted",
        // A date does not scroll in its field, as a text does. With large text
        // in a narrow field it goes on in a second line, and the field grows.
        "[&[type^=date]]:h-auto [&[type^=date]]:min-h-8 [&[type^=date]]:py-0.5 [&::-webkit-datetime-edit-fields-wrapper]:flex [&::-webkit-datetime-edit-fields-wrapper]:flex-wrap",
        // The calendar button is a part of a date field that takes the focus.
        // The field then matches neither :focus nor :focus-visible, and nothing
        // on the button itself tells that it has the focus.
        "focus-within:not-focus:outline-2 focus-within:not-focus:outline-offset-2 focus-within:not-focus:outline-focus-ring focus-within:not-focus:[&::-webkit-calendar-picker-indicator]:outline-2 focus-within:not-focus:[&::-webkit-calendar-picker-indicator]:outline-offset-2 focus-within:not-focus:[&::-webkit-calendar-picker-indicator]:outline-focus-ring",
        className
      )}
      {...props}
    />
  )
})

export { Input }
