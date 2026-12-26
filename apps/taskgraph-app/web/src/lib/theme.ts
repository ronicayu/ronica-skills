export type Mode = "light" | "dark" | "system";
const KEY = "taskgraph-mode";
const system = window.matchMedia("(prefers-color-scheme: dark)");

export function savedMode(): Mode {
  try {
    const saved = localStorage.getItem(KEY);
    return saved === "light" || saved === "dark" ? saved : "system";
  } catch {
    return "system"; // the browser blocks storage: the page follows the system
  }
}

function show() {
  const mode = savedMode();
  document.documentElement.classList.toggle("dark", mode === "dark" || (mode === "system" && system.matches));
}

export function setMode(mode: Mode): void {
  try {
    if (mode === "system") localStorage.removeItem(KEY);
    else localStorage.setItem(KEY, mode);
  } catch {
    document.documentElement.classList.toggle("dark", mode === "dark" || (mode === "system" && system.matches));
    return;
  }
  show();
}

/** Runs from the bundled script before the first paint, so the CSP needs no inline script. */
export function startTheme(): void {
  show();
  system.addEventListener("change", show);
}
