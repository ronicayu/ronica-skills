import { type ReactNode, useEffect, useId, useRef, useState } from "react"
import { cn } from "cn"
import { MenuIcon, PanelLeftIcon, XIcon } from "lucide-react"

import {
  Sheet,
  SheetClose,
  SheetContent,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet"
import { Button } from "@/components/ui/registry-button"

export type AppShellLink = {
  label: string
  href: string
  icon?: ReactNode
  /** Shown at the end of the link, formatted by the project. */
  count?: string
  /** Whether this is the page on screen. */
  current?: boolean
}

export type AppShellGroup = { label?: string; links: AppShellLink[] }

/** What a link of the project's router gets. It has to pass on `onClick`. */
export type AppShellLinkProps = {
  href: string
  className: string
  "aria-current": "page" | undefined
  /** Closes the panel that the sidebar is on a phone. */
  onClick: (() => void) | undefined
  children: ReactNode
}

export type AppShellProps = {
  /** The product's name or logo. */
  brand: ReactNode
  navigation: AppShellGroup[]
  /** At the bottom of the sidebar, such as the signed-in user. */
  sidebarFooter?: ReactNode
  /** Where the user is: a title, a path or a search. */
  header?: ReactNode
  /** At the end of the header, such as the theme menu. */
  actions?: ReactNode
  labels: {
    skipToContent: string
    /** The name of the navigation, and of the panel on a phone. */
    navigation: string
    /** The button that shows and hides the sidebar on a wide screen. */
    toggleSidebar: string
    openMenu: string
    closeMenu: string
  }
  /** Renders a link with the project's router. Without it, a link is an `<a>`. */
  renderLink?: (props: AppShellLinkProps) => ReactNode
  defaultSidebarOpen?: boolean
  onSidebarOpenChange?: (open: boolean) => void
  /** The page. It becomes the content of `<main>`. */
  children: ReactNode
}

// Where the classes below change from the phone to the wide layout: `md`.
const wideScreen = "(min-width: 48rem)"

const plainLink = ({ children, ...props }: AppShellLinkProps) => (
  <a {...props}>{children}</a>
)

function LinkGroup({
  group: { label, links },
  renderLink,
  onFollow,
}: {
  group: AppShellGroup
  renderLink: NonNullable<AppShellProps["renderLink"]>
  onFollow?: () => void
}) {
  const id = useId()
  return (
    <div className="flex flex-col gap-1">
      {label && (
        <p
          id={id}
          className="px-2.5 text-xs font-medium wrap-anywhere text-muted-foreground"
        >
          {label}
        </p>
      )}
      <ul aria-labelledby={label && id} className="flex flex-col gap-1">
        {links.map(({ label, href, icon, count, current }) => (
          <li key={href}>
            {renderLink({
              href,
              "aria-current": current ? "page" : undefined,
              onClick: onFollow,
              className:
                "relative flex scroll-my-2 gap-2.5 rounded-lg px-2.5 py-1.5 hover:bg-muted focus-visible:z-10 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring aria-[current=page]:bg-sidebar-accent aria-[current=page]:font-medium aria-[current=page]:text-sidebar-accent-foreground aria-[current=page]:before:absolute aria-[current=page]:before:inset-y-1.5 aria-[current=page]:before:left-0 aria-[current=page]:before:border-l-2 aria-[current=page]:before:border-mark pointer-coarse:py-3 [&_svg]:size-4",
              children: (
                <>
                  {icon && (
                    <span aria-hidden className="flex h-lh shrink-0 items-center">
                      {icon}
                    </span>
                  )}
                  {/* A long count moves below its label. */}
                  <span className="flex min-w-0 flex-1 flex-wrap items-baseline gap-x-2.5">
                    <span className="min-w-0 flex-1 basis-28 wrap-anywhere">
                      {label}
                    </span>
                    {count && (
                      <span className="ml-auto text-xs font-normal text-muted-foreground tabular-nums">
                        {count}
                      </span>
                    )}
                  </span>
                </>
              ),
            })}
          </li>
        ))}
      </ul>
    </div>
  )
}

/** The same content beside the page and in the panel on a phone. */
function SidebarContent({
  brand,
  close,
  navigation,
  footer,
  label,
  renderLink = plainLink,
  onFollow,
}: {
  brand: ReactNode
  close?: ReactNode
  navigation: AppShellGroup[]
  footer: ReactNode
  label: string
  renderLink: AppShellProps["renderLink"]
  onFollow?: () => void
}) {
  return (
    <>
      <div className="flex min-h-14 shrink-0 items-center gap-2 py-3 pr-2 pl-4.5">
        <div className="min-w-0 flex-1 font-heading text-base font-semibold wrap-anywhere">
          {brand}
        </div>
        {close}
      </div>
      <nav
        aria-label={label}
        className="flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto p-2"
      >
        {navigation.map((group, index) => (
          <LinkGroup
            key={index}
            group={group}
            renderLink={renderLink}
            onFollow={onFollow}
          />
        ))}
      </nav>
      {footer && (
        <div className="shrink-0 border-t border-sidebar-border px-4.5 py-4 wrap-anywhere">
          {footer}
        </div>
      )}
    </>
  )
}

export function AppShell({
  brand,
  navigation,
  sidebarFooter,
  header,
  actions,
  labels,
  renderLink,
  defaultSidebarOpen = true,
  onSidebarOpenChange,
  children,
}: AppShellProps) {
  const [sidebarOpen, setSidebarOpen] = useState(defaultSidebarOpen)
  const [menuOpen, setMenuOpen] = useState(false)
  const sidebarId = useId()
  const mainId = useId()
  const main = useRef<HTMLElement>(null)
  const headerBar = useRef<HTMLElement>(null)

  // What the keyboard or a link brings into view stops below the header, which
  // stays on top of the page and grows with a long title.
  useEffect(() => {
    const measure = () =>
      main.current?.style.setProperty(
        "--app-shell-header",
        `${headerBar.current?.offsetHeight ?? 0}px`
      )
    measure()
    window.addEventListener("resize", measure)
    return () => window.removeEventListener("resize", measure)
  })

  // A turned tablet or a widened window shows the sidebar, and the panel would
  // still cover the page.
  useEffect(() => {
    if (!menuOpen) return
    const wide = window.matchMedia(wideScreen)
    const close = () => setMenuOpen(false)
    wide.addEventListener("change", close)
    return () => wide.removeEventListener("change", close)
  }, [menuOpen])

  const sidebar = {
    brand,
    navigation,
    footer: sidebarFooter,
    label: labels.navigation,
    renderLink,
  }

  return (
    <div className="flex min-h-svh bg-background text-sm text-foreground">
      <a
        href={`#${mainId}`}
        // The address stays as it is: a router may read its hash.
        onClick={(event) => {
          event.preventDefault()
          main.current?.focus()
        }}
        className="sr-only z-50 rounded-lg border bg-popover px-3 py-2 font-medium text-popover-foreground shadow-overlay focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:px-3 focus:py-2 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring"
      >
        {labels.skipToContent}
      </a>

      <aside
        id={sidebarId}
        className={cn(
          "sticky top-0 hidden h-svh w-60 shrink-0 flex-col border-r border-sidebar-border bg-sidebar text-sidebar-foreground",
          sidebarOpen && "md:flex"
        )}
      >
        <SidebarContent {...sidebar} />
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header
          ref={headerBar}
          className="sticky top-0 z-30 flex min-h-14 items-center gap-2 border-b bg-background px-2 py-1.5 md:px-4"
        >
          <Sheet open={menuOpen} onOpenChange={setMenuOpen}>
            <SheetTrigger asChild>
              <Button
                variant="ghost"
                size="icon"
                aria-label={labels.openMenu}
                className="md:hidden pointer-coarse:size-11"
              >
                <MenuIcon aria-hidden />
              </Button>
            </SheetTrigger>
            <SheetContent
              side="left"
              // The close button of shadcn/ui has a fixed English name.
              showCloseButton={false}
              aria-describedby={undefined}
              className="gap-0 border-sidebar-border bg-sidebar text-sidebar-foreground shadow-overlay"
            >
              <SheetTitle className="sr-only">{labels.navigation}</SheetTitle>
              <SidebarContent
                {...sidebar}
                onFollow={() => setMenuOpen(false)}
                close={
                  <SheetClose asChild>
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label={labels.closeMenu}
                      className="pointer-coarse:size-11"
                    >
                      <XIcon aria-hidden />
                    </Button>
                  </SheetClose>
                }
              />
            </SheetContent>
          </Sheet>
          <Button
            variant="ghost"
            size="icon"
            aria-label={labels.toggleSidebar}
            aria-expanded={sidebarOpen}
            aria-controls={sidebarId}
            onClick={() => {
              setSidebarOpen(!sidebarOpen)
              onSidebarOpenChange?.(!sidebarOpen)
            }}
            // An open sidebar is the normal state, not a pressed button.
            className="hidden aria-expanded:bg-transparent aria-expanded:hover:bg-muted md:inline-flex pointer-coarse:size-11"
          >
            <PanelLeftIcon aria-hidden />
          </Button>
          <div className="min-w-0 flex-1 font-medium wrap-anywhere">{header}</div>
          {actions && (
            <div className="flex shrink-0 items-center gap-1">{actions}</div>
          )}
        </header>
        <main
          ref={main}
          id={mainId}
          tabIndex={-1}
          className="min-w-0 flex-1 scroll-mt-(--app-shell-header) p-4 outline-none **:scroll-mt-[calc(var(--app-shell-header)+--spacing(2))] md:p-6"
        >
          {children}
        </main>
      </div>
    </div>
  )
}
