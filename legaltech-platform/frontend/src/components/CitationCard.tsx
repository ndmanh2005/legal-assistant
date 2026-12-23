import Link from "next/link";
import { ArrowUpRight, FileText } from "lucide-react";
import type { SearchHit } from "@/types";
import { chunkLabel } from "@/lib/utils";
export default function CitationCard({ hit }: { hit: SearchHit }) {
  return (
    <Link
      className="citation-card"
      href={`/documents/${hit.document.id}#chunk-${hit.chunk.id}`}
    >
      <span className="eyebrow">
        <FileText size={14} />
        {hit.document.number}
        <ArrowUpRight size={15} />
      </span>
      <strong>
        {chunkLabel(
          hit.chunk.article_number,
          hit.chunk.clause_number,
          hit.chunk.point,
        )}
      </strong>
      <span>{hit.document.title}</span>
      <small>{hit.document.effective_status}</small>
    </Link>
  );
}
