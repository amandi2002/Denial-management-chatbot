import type { ReactNode } from "react";

// A deliberately small markdown renderer: headings, numbered and bulleted lists, paragraphs,
// **bold**, *italic*, `code`, and citation markers like [P1] or [C2, F1]. It never injects HTML.

const INLINE = /(\*\*[^*]+\*\*|`[^`]+`|\[(?:[CPF]\d+)(?:\s*,\s*[CPF]\d+)*\]|\*[^*\s][^*]*\*)/g;

function inline(text: string, onCite: (ref: string) => void, key: string): ReactNode[] {
  return text.split(INLINE).filter(Boolean).map((part, i) => {
    const k = `${key}-${i}`;
    if (part.startsWith("**") && part.endsWith("**")) return <strong key={k}>{part.slice(2, -2)}</strong>;
    if (part.startsWith("`") && part.endsWith("`")) return <code key={k}>{part.slice(1, -1)}</code>;
    if (/^\[[CPF]\d+/.test(part)) {
      return (
        <span key={k} className="cites">
          {part.slice(1, -1).split(/\s*,\s*/).map((ref) => (
            <button key={ref} type="button" className={`cite cite-${ref[0]}`} onClick={() => onCite(ref)} title="Show this reference">{ref}</button>
          ))}
        </span>
      );
    }
    if (part.length > 2 && part.startsWith("*") && part.endsWith("*")) return <em key={k}>{part.slice(1, -1)}</em>;
    return part;
  });
}

export default function Markdown({ text, onCite }: { text: string; onCite: (ref: string) => void }) {
  const blocks: ReactNode[] = [];
  let list: { ordered: boolean; items: string[] } | null = null;
  let para: string[] = [];

  const flushPara = () => {
    if (para.length) blocks.push(<p key={`p${blocks.length}`}>{inline(para.join(" "), onCite, `p${blocks.length}`)}</p>);
    para = [];
  };
  const flushList = () => {
    if (!list) return;
    const items = list.items.map((it, i) => <li key={i}>{inline(it, onCite, `l${blocks.length}-${i}`)}</li>);
    blocks.push(list.ordered ? <ol key={`l${blocks.length}`}>{items}</ol> : <ul key={`l${blocks.length}`}>{items}</ul>);
    list = null;
  };

  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trimEnd();
    const h = /^(#{1,4})\s+(.*)$/.exec(line);
    const ol = /^\s*\d+[.)]\s+(.*)$/.exec(line);
    const ul = /^\s*[-*•]\s+(.*)$/.exec(line);
    if (h) {
      flushPara(); flushList();
      blocks.push(<h4 key={`h${blocks.length}`}>{inline(h[2].replace(/\*\*/g, ""), onCite, `h${blocks.length}`)}</h4>);
    } else if (ol || ul) {
      flushPara();
      const ordered = Boolean(ol);
      if (!list || list.ordered !== ordered) { flushList(); list = { ordered, items: [] }; }
      list.items.push((ol ?? ul)![1]);
    } else if (!line.trim()) {
      flushPara(); flushList();
    } else if (list && /^\s{2,}/.test(raw)) {
      list.items[list.items.length - 1] += " " + line.trim();
    } else {
      flushList();
      para.push(line.trim());
    }
  }
  flushPara(); flushList();
  return <div className="md">{blocks}</div>;
}
