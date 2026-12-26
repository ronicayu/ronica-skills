"use client"

import { useId } from "react"
import { type LucideIcon, MonitorIcon, MoonIcon, SunIcon } from "lucide-react"

import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Button } from "@/components/ui/registry-button"

export type ThemeMode = "light" | "dark" | "system"

/** One question of the menu, with its answers in the order they are shown. */
export type ThemeChoice<Value extends string = string> = {
  label: string
  value: Value
  options: { value: Value; label: string }[]
  onValueChange: (value: Value) => void
}

export type ThemeMenuProps = {
  /** The name of the button, which shows only an icon. */
  label: string
  mode: ThemeChoice<ThemeMode>
  theme?: ThemeChoice
  /** Leave it out for a theme without accents. */
  accent?: ThemeChoice
}

const modeIcons = { light: SunIcon, dark: MoonIcon, system: MonitorIcon }

function ChoiceGroup<Value extends string>({
  choice: { label, value, options, onValueChange },
  icons,
}: {
  choice: ThemeChoice<Value>
  icons?: Record<Value, LucideIcon>
}) {
  const id = useId()
  return (
    <DropdownMenuRadioGroup
      aria-labelledby={id}
      value={value}
      // Radix types the value as a string; it is one of the options.
      onValueChange={(chosen) => onValueChange(chosen as Value)}
      className="flex flex-col gap-1 not-first:mt-2 not-first:border-t not-first:pt-1.5"
    >
      <DropdownMenuLabel id={id}>{label}</DropdownMenuLabel>
      {options.map((option) => {
        const Icon: LucideIcon | undefined = icons?.[option.value]
        return (
          <DropdownMenuRadioItem
            key={option.value}
            value={option.value}
            // The menu stays open, so that a choice is seen and changed again.
            onSelect={(event) => event.preventDefault()}
            className="scroll-my-2 gap-2 wrap-anywhere focus:bg-muted focus:text-popover-foreground focus:**:text-inherit focus-visible:z-10 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring focus-visible:outline-solid data-[state=checked]:bg-accent data-[state=checked]:text-accent-foreground data-[state=checked]:focus:bg-accent data-[state=checked]:focus:text-accent-foreground pointer-coarse:min-h-11"
          >
            {Icon && <Icon aria-hidden />}
            {option.label}
          </DropdownMenuRadioItem>
        )
      })}
    </DropdownMenuRadioGroup>
  )
}

export function ThemeMenu({ label, mode, theme, accent }: ThemeMenuProps) {
  const ModeIcon = modeIcons[mode.value]
  return (
    // A modal menu hides the page from a screen reader, and its button with it.
    <DropdownMenu modal={false}>
      <DropdownMenuTrigger asChild>
        <Button
          variant="ghost"
          size="icon"
          aria-label={label}
          className="pointer-coarse:size-11"
        >
          <ModeIcon aria-hidden />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent
        align="end"
        collisionPadding={8}
        className="w-auto max-w-(--radix-dropdown-menu-content-available-width) min-w-44 border p-1.5 shadow-overlay ring-0"
      >
        <ChoiceGroup choice={mode} icons={modeIcons} />
        {theme && <ChoiceGroup choice={theme} />}
        {accent && <ChoiceGroup choice={accent} />}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
