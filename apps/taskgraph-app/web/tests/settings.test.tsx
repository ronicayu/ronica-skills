import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import type { Setting, SettingsPayload } from "@/lib/api";
import { SettingsView } from "@/views/Settings";

const FILE = ".agentic-team.toml";
const setting = (name: string, value: Setting["value"], source: string | null = FILE, about = "") => ({ name, value, source, about });
const payload = (over: Partial<SettingsPayload> = {}): SettingsPayload => ({ project: "demo", provider: "ok", error: null, file: FILE, problems: [], sections: [], ...over });

function show(over: Partial<SettingsPayload>) {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(payload(over)))));
  return render(<SettingsView project="demo" />);
}
const row = async (name: string) => (await screen.findByText(name, { selector: "code" })).closest("[data-setting]") as HTMLElement;

afterEach(() => vi.unstubAllGlobals());

it("shows what the project sets, and the defaults on request", async () => {
  show({ sections: [{ name: "merge_rules", about: "", keys: [setting("max_files", 5), setting("enabled", false, null)] }, { name: "view", about: "", keys: [setting("page_url", "", null)] }] });
  expect(await row("max_files")).toHaveTextContent("5");
  expect(screen.getAllByRole("heading").map((h) => h.textContent)).toEqual(["Merge rules"]);
  expect(screen.queryByText("enabled")).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "All settings" }));
  expect(await row("enabled")).toHaveTextContent(/Default.*Off/);
  expect(await row("page_url")).toHaveTextContent("Not set");
  expect(within(await row("max_files")).queryByText("Default")).not.toBeInTheDocument();
});

it("names the file of a setting that does not come from the shared one", async () => {
  show({ sections: [{ name: "sessions", about: "", keys: [setting("max_parallel", 6, ".agentic-team.local.toml"), setting("timezone", "UTC")] }] });
  expect(await row("max_parallel")).toHaveTextContent(".agentic-team.local.toml");
  expect(await row("timezone")).not.toHaveTextContent(FILE);
});

it("draws lists, tables and empty values", async () => {
  show({ sections: [{ name: "x", about: "", keys: [setting("rules", ["Do not force push to a shared branch.", "b"]), setting("models", { "data migration": "opus \u00b7 high" }), setting("none", [])] }] });
  expect(within(await row("rules")).getAllByRole("listitem")).toHaveLength(2);
  expect(within(await row("models")).getByText("data migration").nextSibling).toHaveTextContent("opus \u00b7 high");
  expect(await row("none")).toHaveTextContent("None");
});

it("lists the problems of the settings", async () => {
  show({ problems: ["sessions.max_parallel must be a positive integer"] });
  expect(await screen.findByRole("note", { name: "The settings have problems" })).toHaveTextContent("must be a positive integer");
  expect(screen.getByText("Every setting has its default")).toBeInTheDocument();
});

it.each([
  [{ provider: "none" }, "No settings to show yet"],
  [{ provider: "failed", error: "provider failed: boom" }, "provider failed: boom"],
] as [Partial<SettingsPayload>, string][])("says why there is nothing: %j", async (over, text) => {
  show(over);
  expect(await screen.findByText(text)).toBeInTheDocument();
});
