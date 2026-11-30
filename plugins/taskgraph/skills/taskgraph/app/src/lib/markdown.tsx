import type { ReactNode } from "react";

// The Markdown subset of a decision's context (spec 6.1): paragraphs, lists, code, quotes and links.
// It builds React elements and never sets HTML.
const INLINE = /(`[^`\n]+`)|(\[[^\]\n]+\]\((?:https?:\/\/|\.\/|\/(?!\/)|#)[^)\s]*\))|(\*\*[^*\n]+\*\*)/g;

function inline(text: string, keyBase: string): ReactNode[] {
  const out: ReactNode[] = [];
  let last = 0;
  let n = 0;
  for (const m of text.matchAll(INLINE)) {
    const at = m.index ?? 0;
    if (at > last) out.push(text.slice(last, at));
    const key = `${keyBase}-${n++}`;
    if (m[1]) out.push(<code key={key} className="rounded-sm bg-muted px-1 font-mono text-[13px] break-words [overflow-wrap:anywhere] [pre_&]:bg-transparent [pre_&]:p-0">{m[1].slice(1, -1)}</code>);
    else if (m[2]) {
      const [, label, href] = /^\[([^\]]+)\]\(([^)]*)\)$/.exec(m[2]) ?? [];
      const external = /^https?:/.test(href ?? "");
      out.push(
        <a key={key} href={href} {...(external ? { target: "_blank", rel: "noopener noreferrer" } : {})}>
          {label}
        </a>,
      );
    } else if (m[3]) out.push(<strong key={key}>{m[3].slice(2, -2)}</strong>);
    last = at + m[0].length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

export function Markdown({ text }: { text: string }) {
  const lines = text.replace(/\r\n?/g, "\n").split("\n");
  const blocks: ReactNode[] = [];
  let i = 0;
  const key = () => `b${blocks.length}`;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) {
      i++;
    } else if (line.startsWith("```")) {
      const code: string[] = [];
      for (i++; i < lines.length && !lines[i].startsWith("```"); i++) code.push(lines[i]);
      i++;
      blocks.push(
        <pre key={key()} className="mb-2.5 rounded-sm border bg-muted px-3 py-2 font-mono text-[13px] break-words whitespace-pre-wrap [overflow-wrap:anywhere]">
          <code>{code.join("\n")}</code>
        </pre>,
      );
    } else if (/^\s*[-*] /.test(line)) {
      const items: string[] = [];
      for (; i < lines.length && /^\s*[-*] /.test(lines[i]); i++) items.push(lines[i].replace(/^\s*[-*] /, ""));
      const k = key();
      blocks.push(
        <ul key={k} className="mb-2.5 list-disc pl-5">
          {items.map((item, n) => (
            <li key={n}>{inline(item, `${k}-${n}`)}</li>
          ))}
        </ul>,
      );
    } else if (line.startsWith(">")) {
      const quote: string[] = [];
      for (; i < lines.length && lines[i].startsWith(">"); i++) quote.push(lines[i].replace(/^>\s?/, ""));
      const k = key();
      blocks.push(
        <blockquote key={k} className="mb-3 rounded-r-sm border-l-[3px] border-violet bg-violet-soft px-3 py-2.5">
          {inline(quote.join(" "), k)}
        </blockquote>,
      );
    } else {
      const para: string[] = [];
      for (; i < lines.length && lines[i].trim() && !/^(```|>|\s*[-*] )/.test(lines[i]); i++) para.push(lines[i]);
      const k = key();
      blocks.push(<p key={k} className="mb-2.5 [overflow-wrap:anywhere]">{inline(para.join(" "), k)}</p>);
    }
  }
  return <>{blocks}</>;
}
