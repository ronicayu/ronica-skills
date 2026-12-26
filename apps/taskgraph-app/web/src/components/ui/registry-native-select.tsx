// Derived from shadcn/ui, Copyright (c) 2023 shadcn, MIT License:
// https://github.com/shadcn-ui/ui/blob/main/LICENSE.md
import * as React from "react"
import { cn } from "cn"
import { ChevronDownIcon } from "lucide-react"

/** `className` styles the box around the select. */
const NativeSelect = React.forwardRef<
  HTMLSelectElement,
  React.ComponentPropsWithoutRef<"select">
>(function NativeSelect({ className, ...props }, ref) {
  return (
    <div
      data-slot="native-select-wrapper"
      className={cn(
        "relative w-full min-w-0 has-[select:disabled]:opacity-50",
        className
      )}
    >
      <select
        ref={ref}
        data-slot="native-select"
        // An option without a value is the placeholder. `scheme-dark` turns the
        // browser's own list dark. A select does not scroll, so a long choice
        // goes on in further lines.
        className="min-h-8 w-full min-w-0 appearance-none rounded-lg wrap-anywhere whitespace-normal border border-input bg-card py-0.5 pr-8 pl-2.5 text-base text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring disabled:cursor-not-allowed disabled:border-border disabled:bg-muted has-[option[value='']:checked]:text-muted-foreground aria-invalid:border-destructive aria-invalid:ring-1 aria-invalid:ring-destructive md:text-sm dark:bg-input/15 dark:scheme-dark dark:disabled:bg-muted"
        {...props}
      />
      <ChevronDownIcon
        aria-hidden
        data-slot="native-select-icon"
        className="pointer-events-none absolute top-1/2 right-2.5 size-4 -translate-y-1/2 text-muted-foreground"
      />
    </div>
  )
})

const NativeSelectOption = React.forwardRef<
  HTMLOptionElement,
  React.ComponentPropsWithoutRef<"option">
>(function NativeSelectOption({ className, ...props }, ref) {
  return (
    <option
      ref={ref}
      data-slot="native-select-option"
      className={cn("bg-popover text-popover-foreground", className)}
      {...props}
    />
  )
})

const NativeSelectOptGroup = React.forwardRef<
  HTMLOptGroupElement,
  React.ComponentPropsWithoutRef<"optgroup">
>(function NativeSelectOptGroup({ className, ...props }, ref) {
  return (
    <optgroup
      ref={ref}
      data-slot="native-select-optgroup"
      className={cn("bg-popover text-popover-foreground", className)}
      {...props}
    />
  )
})

export { NativeSelect, NativeSelectOptGroup, NativeSelectOption }
