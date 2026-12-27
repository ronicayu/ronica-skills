export interface Picture {
  link: string;
  caption: string;
}

/** The pictures with what the text says about each: the rest of its line, else the words of its link, else the file name. */
export function picturesIn(text: string, links: string[] = [], evidence: { label: string; ref: string }[] = []): Picture[] {
  const lines = text.split("\n");
  return links.map((link) => {
    const file = link.split("?")[0].split("/").pop() ?? "";
    const line = lines.find((l) => l.includes(link));
    if (line === undefined) return { link, caption: evidence.find((e) => e.ref === link)?.label ?? file };
    const label = line.match(/!?\[([^\]]+)\]\(([^)]*)\)/g)?.find((l) => l.includes(`](${link})`))?.replace(/^!?\[([^\]]+)\].*$/, "$1");
    const shared = links.filter((other) => line.includes(other)).length > 1;
    const rest = line
      .replace(/!?\[([^\]]+)\]\(([^)]*)\)/g, (all, words: string, href: string) => (links.includes(href) ? "" : words || all))
      .replaceAll(link, "")
      .replace(/^\s*(?:[-*]|\d{1,3}\.|>|#{1,6})\s+/, "")
      .replace(/[*`|]/g, "")
      .trim();
    return { link, caption: (shared ? label : rest || label) || file };
  });
}
