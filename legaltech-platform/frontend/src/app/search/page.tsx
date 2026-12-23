"use client";
import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { ArrowUpRight, SlidersHorizontal } from "lucide-react";
import SearchBar from "@/components/SearchBar";
import { api } from "@/lib/api";
import { chunkLabel } from "@/lib/utils";
import type { SearchResponse, LegalDocument } from "@/types";
function SearchContent() {
  const params = useSearchParams();
  const q = params.get("q") || "";
  const [docs, setDocs] = useState<LegalDocument[]>([]);
  const [result, setResult] = useState<SearchResponse | null>(null);
  const [issuer, setIssuer] = useState("");
  const [year, setYear] = useState("");
  const [type, setType] = useState("");
  const [error, setError] = useState("");
  const [completedKey, setCompletedKey] = useState("");
  const searchKey = JSON.stringify([q, issuer, year, type]);
  const loading = !!q && completedKey !== searchKey;
  useEffect(() => {
    api<LegalDocument[]>("/documents")
      .then(setDocs)
      .catch(() => setError("Không thể tải danh mục văn bản."));
  }, []);
  useEffect(() => {
    let active = true;
    const filters = new URLSearchParams({ q });
    if (issuer) filters.set("issuer", issuer);
    if (year) filters.set("year", year);
    if (type) filters.set("document_type", type);
    if (!q) return;
    api<SearchResponse>("/search?" + filters)
      .then((r) => {
        if (active) {
          setResult(r);
          setError("");
        }
      })
      .catch((e) => {
        if (active) {
          setError(e.message);
          setResult(null);
        }
      })
      .finally(() => {
        if (active) setCompletedKey(searchKey);
      });
    return () => {
      active = false;
    };
  }, [q, issuer, year, type, searchKey]);
  const visible = docs.filter(
    (d) =>
      (!issuer || d.issuer === issuer) &&
      (!year || d.effective_date.startsWith(year)) &&
      (!type || d.document_type === type),
  );
  return (
    <main className="shell page-content">
      <div className="eyebrow">THƯ VIỆN PHÁP LUẬT</div>
      <h1>Tra cứu văn bản</h1>
      <SearchBar key={q} initial={q} />
      <div className="filters">
        <SlidersHorizontal size={17} />
        <span>Lọc theo</span>
        <select
          aria-label="Cơ quan ban hành"
          value={issuer}
          onChange={(e) => setIssuer(e.target.value)}
        >
          <option value="">Tất cả cơ quan</option>
          {Array.from(new Set(docs.map((d) => d.issuer))).map((i) => (
            <option key={i}>{i}</option>
          ))}
        </select>
        <select
          aria-label="Năm hiệu lực"
          value={year}
          onChange={(e) => setYear(e.target.value)}
        >
          <option value="">Năm hiệu lực</option>
          {Array.from(new Set(docs.map((d) => d.effective_date.slice(0, 4))))
            .sort()
            .map((y) => (
              <option key={y}>{y}</option>
            ))}
        </select>
        <select
          aria-label="Loại văn bản"
          value={type}
          onChange={(e) => setType(e.target.value)}
        >
          <option value="">Tất cả loại văn bản</option>
          {Array.from(new Set(docs.map((d) => d.document_type))).map((t) => (
            <option key={t}>{t}</option>
          ))}
        </select>
        <button
          className="text-button"
          onClick={() => {
            setIssuer("");
            setYear("");
            setType("");
          }}
        >
          Xóa bộ lọc
        </button>
      </div>
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
      {loading ? (
        <p role="status">Đang tìm kiếm…</p>
      ) : q ? (
        <>
          <p className="muted">
            {result?.results.length ?? 0} trích đoạn cho “{q}”
          </p>
          {result?.warning && <p className="notice">{result.warning}</p>}
          {result?.results.map((h) => (
            <Link
              className="result-card"
              key={h.chunk.id}
              href={`/documents/${h.document.id}#chunk-${h.chunk.id}`}
            >
              <span className="eyebrow">
                {h.document.number} ·{" "}
                {chunkLabel(
                  h.chunk.article_number,
                  h.chunk.clause_number,
                  h.chunk.point,
                )}
              </span>
              <h2>
                {h.document.title}
                <ArrowUpRight size={20} />
              </h2>
              <p>{h.chunk.content}</p>
              <span className="status-label">
                {h.document.effective_status}
              </span>
            </Link>
          ))}
          {!result?.results.length && !error && (
            <div className="empty-state">
              Chưa tìm thấy căn cứ phù hợp. Thử từ khóa cụ thể như “trả lương”
              hoặc “tốc độ”.
            </div>
          )}
        </>
      ) : (
        visible.map((d) => (
          <Link className="result-card" key={d.id} href={`/documents/${d.id}`}>
            <span className="eyebrow">
              {d.number} · {d.document_type}
            </span>
            <h2>
              {d.title}
              <ArrowUpRight size={20} />
            </h2>
            <p>{d.note}</p>
            <span className="status-label">{d.effective_status}</span>
          </Link>
        ))
      )}
    </main>
  );
}
export default function SearchPage() {
  return (
    <Suspense fallback={<p className="shell">Đang tải…</p>}>
      <SearchContent />
    </Suspense>
  );
}
