import type { ComponentPropsWithoutRef } from "react"
import { cn } from "cn"

type ErrorTextProps = Omit<ComponentPropsWithoutRef<"p">, "children"> & {
  children: string
}

/** The message of a system as it came, line breaks included. */
export function ErrorText({ className, ...props }: ErrorTextProps) {
  return (
    <p
      // A translated error message can no longer be searched for.
      translate="no"
      className={cn(
        "max-w-full rounded-md bg-muted px-2.5 py-1.5 text-left font-mono text-xs text-wrap wrap-anywhere whitespace-pre-wrap text-foreground",
        className
      )}
      {...props}
    />
  )
}
