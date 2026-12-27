import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { Description } from "@/components/Description";
import { Markdown } from "@/lib/markdown";
import { picturesIn } from "@/lib/pictures";

const at = (name: string) => `https://github.com/o/r/blob/main/shots/${name}.png`;

describe("the caption of a picture", () => {
  it.each([
    ["the rest of its line", `- [See](${at("a")}) **List**: all of them.`, "List: all of them."],
    ["the words of the link when the line has no more", `![The list](${at("a")})`, "The list"],
    ["the words of the link when the line has two pictures", `[Light](${at("a")}) or [dark](${at("b")})`, "Light"],
    ["the file name for a bare link", at("a"), "a.png"],
    ["the line without its other links", `[See](${at("a")}) as in [the spec](https://x.example/s)`, "as in the spec"],
  ])("is %s", (_name, text, caption) => {
    const links = [at("a"), at("b")].filter((link) => text.includes(link));
    expect(picturesIn(text, links)[0]).toEqual({ link: at("a"), caption });
  });

  it("is the label of the evidence when the text does not name it", () => {
    expect(picturesIn("No link.", [at("a")], [{ label: "The new page", ref: at("a") }])[0].caption).toBe("The new page");
  });
});

describe("the pictures of a decision", () => {
  const text = `Look.\n\n- [See](${at("a")}) The list\n- [See](${at("b")}) The rule\n\n[Talk](https://github.com/o/r/discussions/1)`;
  const show = () => render(<Description text={text} lang="en" pictures={picturesIn(text, [at("a"), at("b")])} src={(link) => `api/picture?link=${link}`} />);

  it("shows each one, opens it in the window, and steps to the next one", async () => {
    show();
    expect(screen.getAllByRole("img").map((img) => img.getAttribute("src"))).toEqual([`api/picture?link=${at("a")}`, `api/picture?link=${at("b")}`]);
    await userEvent.click(screen.getByRole("button", { name: "Picture 1 of 2: The list" }));
    const box = screen.getByRole("dialog", { name: "The list" });
    expect(within(box).getByRole("button", { name: "Previous picture" })).toBeDisabled();
    await userEvent.keyboard("{ArrowRight}");
    expect(screen.getByRole("dialog", { name: "The rule" })).toBeInTheDocument();
    expect(within(box).getByRole("link", { name: "Open the source" })).toHaveAttribute("href", at("b"));
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("opens a picture from its link in the text, and leaves the other links alone", async () => {
    show();
    await userEvent.click(screen.getAllByRole("link", { name: "See" })[1]);
    expect(screen.getByRole("dialog", { name: "The rule" })).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    const talk = screen.getByRole("link", { name: "Talk" });
    talk.addEventListener("click", (event) => event.preventDefault());
    await userEvent.click(talk);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("says so when a picture does not load", () => {
    show();
    fireEvent.error(screen.getAllByRole("img")[0]);
    expect(screen.getByText("The picture did not load")).toBeInTheDocument();
  });
});

it("draws headings and tables, and a line with bars that is no table stays text", () => {
  const { container } = render(<Markdown text={"## Cost\nBoth work.\n| Way | Days |\n|---|:-:|\n| **A** | 2 |\n| `x\\|y` | |\n\n| not a table |"} />);
  expect(screen.getByRole("heading", { name: "Cost" })).toBeInTheDocument();
  expect(Array.from(container.querySelectorAll("th, td")).map((cell) => cell.textContent)).toEqual(["Way", "Days", "A", "2", "x|y", ""]);
  expect(Array.from(container.querySelectorAll("p")).map((p) => p.textContent)).toEqual(["Both work.", "| not a table |"]);
});
