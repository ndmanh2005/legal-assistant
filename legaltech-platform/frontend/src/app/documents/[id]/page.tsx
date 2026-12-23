"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, ExternalLink } from "lucide-react";
import DocumentTree from "@/components/DocumentTree";
import { api } from "@/lib/api";
import { chunkLabel, formatDate } from "@/lib/utils";
import type { DocumentDetail, LegalChunk } from "@/types";

function headingOf(c: LegalChunk) {
  if (!c.article_number) return "Phần mở đầu";
  return c.article_number.startsWith("Đoạn")
    ? `${c.article_number}. ${c.article_title}`
    : `Điều ${c.article_number}. ${c.article_title}`;
}

export default function DocumentPage() {
  const params = useParams<{ id: string }>();
  const id = params?.id;
  const [doc, setDoc] = useState<DocumentDetail | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!id) return;
    let active = true;
    api<DocumentDetail>(`/documents/${encodeURIComponent(id)}`)
      .then((d) => {
        if (active) setDoc(d);
      })
      .catch((e: Error) => {
        if (active) setError(e.message);
      });
    return () => {
      active = false;
    };
  }, [id]);

  // Scroll to the cited chunk once content is rendered (hash links from citation cards).
  useEffect(() => {
    if (!doc || typeof window === "undefined" || !window.location.hash) return;
    const target = document.getElementById(window.location.hash.slice(1));
    target?.scrollIntoView({ block: "start" });
  }, [doc]);

  if (error)
    return (
      <main className="shell page-content">
        <p className="notice" role="alert">
          {error}
        </p>
        <Link className="text-button" href="/search">
          <ArrowLeft size={16} /> Quay lại thư viện
        </Link>
      </main>
    );
  if (!doc)
    return (
      <main className="shell page-content">
        <p role="status">Đang tải văn bản…</p>
      </main>
    );

  return (
    <main className="shell page-content">
      <Link className="text-button" href="/search">
        <ArrowLeft size={16} /> Thư viện pháp luật
      </Link>
      <div className="document-layout">
        <DocumentTree chunks={doc.chunks} />
        <article className="document-body">
          <div className="eyebrow">
            {doc.document_type} · {doc.number}
          </div>
          <h1>{doc.title}</h1>
          <div className="document-meta">
            <span>Cơ quan ban hành: {doc.issuer}</span>
            <span>Ngày hiệu lực: {formatDate(doc.effective_date)}</span>
            <a href={doc.source_url} target="_blank" rel="noreferrer">
              Nguồn gốc <ExternalLink size={12} />
            </a>
          </div>
          <p className="notice">
            <strong>{doc.effective_status}</strong>
            {doc.note ? ` — ${doc.note}` : ""}
          </p>
          <hr />
          {doc.chunks.map((c, i) => {
            const heading = headingOf(c);
            const showHeading =
              i === 0 || heading !== headingOf(doc.chunks[i - 1]);
            return (
              <section
                className="legal-section"
                id={`chunk-${c.id}`}
                key={c.id}
              >
                {showHeading && <h2>{heading}</h2>}
                <span className="eyebrow">
                  {chunkLabel(c.article_number, c.clause_number, c.point)}
                </span>
                <p>{c.content}</p>
              </section>
            );
          })}
        </article>
      </div>
    </main>
  );
}
