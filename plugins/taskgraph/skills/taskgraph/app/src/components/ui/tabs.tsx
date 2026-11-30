import * as TabsPrimitive from "@radix-ui/react-tabs";
import type { ComponentProps } from "react";

export const Tabs = TabsPrimitive.Root;
export const TabsList = (props: ComponentProps<typeof TabsPrimitive.List>) => <TabsPrimitive.List data-slot="tabs-list" {...props} />;
export const TabsTrigger = (props: ComponentProps<typeof TabsPrimitive.Trigger>) => <TabsPrimitive.Trigger data-slot="tabs-trigger" {...props} />;
export const TabsContent = (props: ComponentProps<typeof TabsPrimitive.Content>) => <TabsPrimitive.Content data-slot="tabs-content" {...props} />;
