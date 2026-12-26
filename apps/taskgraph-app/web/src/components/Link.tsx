import { forwardRef, type ComponentPropsWithoutRef } from "react";
import { follow, href, type Route } from "@/lib/route";

type Props = Omit<ComponentPropsWithoutRef<"a">, "href"> & { to: Omit<Route, "id"> & { id?: number | null } };

/** A link to another view, project or item of this page. */
export const Link = forwardRef<HTMLAnchorElement, Props>(function Link({ to, onClick, ...props }, ref) {
  return (
    <a
      ref={ref}
      href={href(to)}
      onClick={(event) => {
        onClick?.(event);
        follow(event);
      }}
      {...props}
    />
  );
});
