import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import type { Setting, SettingEdit, SettingsPayload } from "@/lib/api";
import { SettingsView } from "@/views/Settings";

const FILE = ".agentic-team.toml";
const LOCAL = ".agentic-team.local.toml";
const setting = (name: string, value: Setting["value"], source: string | null = FILE, about = "") => ({ name, value, source, about });
const payload = (over: Partial<SettingsPayload> = {}): SettingsPayload => ({ project: "demo", provider: "ok", error: null, file: FILE, local_file: LOCAL, editable: false, problems: [], sections: [], ...over });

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

const parallel: SettingEdit = { type: "number", min: 1, max: 30, value: 3 };
const editable = (value: Setting["value"], edit: SettingEdit, name = "max_parallel") => ({ editable: true, sections: [{ name: "sessions", about: "", keys: [{ ...setting(name, value), edit }] }] });

/** The server: `reads` are the replies to the GETs, the last one again and again. */
function serve(reads: Partial<SettingsPayload>[], reply: object, status = 200) {
  const sent: unknown[] = [];
  vi.stubGlobal("fetch", vi.fn(async (_: string, init?: RequestInit) => {
    if (init?.method !== "POST") return new Response(JSON.stringify(payload(reads.length > 1 && sent.length ? reads[1] : reads[0])));
    sent.push(JSON.parse(String(init.body)));
    return new Response(JSON.stringify(reply), { status });
  }));
  render(<SettingsView project="demo" />);
  return sent;
}

it("changes a number and shows the new value", async () => {
  const sent = serve([editable(3, parallel), editable(5, { ...parallel, value: 5, restore: 3 })], { state: "saved", message: "" });
  await userEvent.click(await screen.findByRole("button", { name: "Change max_parallel" }));
  const input = screen.getByRole("spinbutton", { name: "max_parallel" });
  expect(input).toHaveFocus();
  await userEvent.clear(input);
  await userEvent.type(input, "5{Enter}");
  expect(await screen.findByText("5")).toBeInTheDocument();
  expect(sent).toEqual([{ section: "sessions", key: "max_parallel", was: 3, value: 5 }]);
  expect(screen.getByRole("button", { name: "Change max_parallel" })).toHaveFocus();
  await userEvent.click(screen.getByRole("button", { name: /^Back to 3/ }));
  expect(sent[1]).toEqual({ section: "sessions", key: "max_parallel", was: 5, reset: true });
});

it.each([
  ["a model", { type: "model", models: ["sonnet", "opus"], efforts: ["low", "high"], value: { model: "sonnet", effort: "high" } }, async () => {
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "x: Model" }), "opus");
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "x: Effort" }), "Default effort");
  }, { model: "opus", effort: null }],
  ["a switch", { type: "switch", value: false }, () => userEvent.selectOptions(screen.getByRole("combobox"), "On"), true],
  ["a choice", { type: "choice", options: ["merge", "squash"], value: "merge" }, () => userEvent.selectOptions(screen.getByRole("combobox"), "squash"), "squash"],
] as [string, SettingEdit, () => Promise<void>, unknown][])("sends %s in the form the server takes", async (_, edit, pick, value) => {
  const sent = serve([editable("old", edit, "x")], { state: "saved", message: "" });
  await userEvent.click(await screen.findByRole("button", { name: "Change x" }));
  await pick();
  await userEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(sent).toEqual([{ section: "sessions", key: "x", was: edit.value, value }]);
});

it("keeps the form and says why when the change is refused", async () => {
  serve([editable(3, parallel)], { state: "refused", message: "Not that one." }, 400);
  await userEvent.click(await screen.findByRole("button", { name: "Change max_parallel" }));
  await userEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Not that one.");
  await userEvent.keyboard("{Escape}");
  expect(screen.queryByRole("spinbutton")).not.toBeInTheDocument();
});

it("has no way to change a setting for a reader who may not", async () => {
  show({ ...editable(3, parallel), editable: false });
  await row("max_parallel");
  expect(screen.queryByRole("button", { name: /Change/ })).not.toBeInTheDocument();
});
