import * as CollapsiblePrimitive from "@radix-ui/react-collapsible";
import type { ComponentProps } from "react";

export const Collapsible = CollapsiblePrimitive.Root;
export const CollapsibleTrigger = (props: ComponentProps<typeof CollapsiblePrimitive.Trigger>) => <CollapsiblePrimitive.Trigger data-slot="collapsible-trigger" {...props} />;
export const CollapsibleContent = (props: ComponentProps<typeof CollapsiblePrimitive.Content>) => <CollapsiblePrimitive.Content data-slot="collapsible-content" {...props} />;
