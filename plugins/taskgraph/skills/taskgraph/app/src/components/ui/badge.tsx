import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

const badgeVariants = cva("badge", {
  variants: {
    variant: {
      busy: "b-busy",
      prompt: "b-prompt",
      asked: "b-asked",
      idle: "b-idle",
      stuck: "b-stuck",
      quiet: "b-quiet",
      ended: "b-ended",
      ghost: "b-ghost",
    },
  },
  defaultVariants: { variant: "idle" },
});

export function Badge({ className, variant, asChild = false, ...props }: ComponentProps<"span"> & VariantProps<typeof badgeVariants> & { asChild?: boolean }) {
  const Comp = asChild ? Slot : "span";
  return <Comp data-slot="badge" className={cn(badgeVariants({ variant }), className)} {...props} />;
}
