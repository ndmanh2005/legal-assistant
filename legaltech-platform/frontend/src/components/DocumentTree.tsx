import type { LegalChunk } from "@/types";
export default function DocumentTree({ chunks }: { chunks: LegalChunk[] }) {
  const groups = new Map<string, LegalChunk[]>();
  for (const c of chunks)
    groups.set(c.article_number, [...(groups.get(c.article_number) || []), c]);
  return (
    <nav className="document-tree" aria-label="Mục lục văn bản">
      <div className="eyebrow">MỤC LỤC VĂN BẢN</div>
      {Array.from(groups).map(([article, items]) => (
        <details key={article} open>
          <summary>
            {!article
              ? "Phần mở đầu"
              : article.startsWith("Đoạn")
                ? article
                : `Điều ${article}`}
            <small>{items[0].article_title}</small>
          </summary>
          {items.map((c) => (
            <a key={c.id} href={`#chunk-${c.id}`}>
              {c.clause_number ? `Khoản ${c.clause_number}` : "Nội dung"}
              {c.point ? ` · Điểm ${c.point}` : ""}
            </a>
          ))}
        </details>
      ))}
    </nav>
  );
}
