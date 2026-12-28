import { useSyncExternalStore, type MouseEvent } from "react";

export type View = "plan" | "live" | "decisions" | "settings";

// The address says everything: `?project=<name>#/<view>/<id>`. Without a project the page shows all of them.
export interface Route {
  project: string | null;
  view: View;
  id: number | null;
}

export function parseRoute(search: string, hash: string): Route {
  const m = /^#\/(plan|live|decisions|settings)(?:\/(\d+))?/.exec(hash);
  return { project: new URLSearchParams(search).get("project") || null, view: m ? (m[1] as View) : "decisions", id: m?.[2] ? Number(m[2]) : null };
}

export function href({ project, view, id = null }: Omit<Route, "id"> & { id?: number | null }): string {
  return `./${project ? `?${new URLSearchParams({ project })}` : ""}#/${view}${id === null ? "" : `/${id}`}`;
}

export function navigate(to: string): void {
  window.history.pushState(null, "", to);
  window.dispatchEvent(new PopStateEvent("popstate"));
}

// A plain click on a link of the page changes the view without a new load. Every other click is the browser's.
export function follow(event: MouseEvent<HTMLAnchorElement>): void {
  if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  navigate(event.currentTarget.getAttribute("href") ?? "./");
  window.scrollTo(0, 0);
}

const subscribe = (update: () => void) => {
  window.addEventListener("popstate", update);
  window.addEventListener("hashchange", update);
  return () => {
    window.removeEventListener("popstate", update);
    window.removeEventListener("hashchange", update);
  };
};

export function useRoute(): Route {
  const address = useSyncExternalStore(subscribe, () => window.location.search + window.location.hash);
  const at = address.indexOf("#");
  return parseRoute(at < 0 ? address : address.slice(0, at), at < 0 ? "" : address.slice(at));
}
