"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowUpRight,
  BookOpen,
  FileCheck2,
  ScanText,
  Scale,
  Sparkles,
} from "lucide-react";
import SearchBar from "@/components/SearchBar";
import { api } from "@/lib/api";
import type { LegalDocument } from "@/types";
export default function Home() {
  const [docs, setDocs] = useState<LegalDocument[]>([]);
  const [stats, setStats] = useState<{
    documents: number;
    chunks: number;
  } | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    Promise.all([
      api<LegalDocument[]>("/documents"),
      api<{ documents: number; chunks: number }>("/stats"),
    ])
      .then(([d, s]) => {
        setDocs(d);
        setStats(s);
      })
      .catch(() =>
        setError(
          "Chưa kết nối được thư viện. Khởi động backend để xem dữ liệu.",
        ),
      );
  }, []);
  return (
    <main>
      <section className="hero shell">
        <div className="hero-copy">
          <div className="eyebrow">
            <span className="status-dot" />
            THƯ VIỆN PHÁP LUẬT & TRỢ LÝ AI
          </div>
          <h1>
            Hiểu đúng pháp luật.
            <br />
            <em>Vững tâm quyết định.</em>
          </h1>
          <p>
            Tra cứu văn bản, tìm căn cứ pháp lý và chuẩn bị hồ sơ.
            <br />
            Tất cả trong một không gian, với nguồn dẫn minh bạch.
          </p>
          <SearchBar large />
          <div className="quick-search">
            <span>Gợi ý tra cứu</span>
            {["Tiền lương", "Tốc độ", "Đòi tài sản"].map((q) => (
              <Link key={q} href={`/search?q=${encodeURIComponent(q)}`}>
                {q}
                <ArrowUpRight size={12} />
              </Link>
            ))}
          </div>
        </div>
        <div className="hero-art" aria-hidden="true">
          <div className="orbit orbit-one" />
          <div className="orbit orbit-two" />
          <div className="art-label">
            CĂN CỨ RÕ RÀNG
            <br />
            QUYẾT ĐỊNH VỮNG VÀNG
          </div>
          <Scale strokeWidth={0.8} size={170} />
          <span className="art-number">§</span>
          <div className="art-foot">
            <span>PHÁP ĐIỂN</span>
            <span>LEGAL KNOWLEDGE</span>
          </div>
        </div>
      </section>
      <section className="shell metrics">
        <div>
          <BookOpen />
          <strong>{stats?.documents ?? "—"}</strong>
          <span>Văn bản mẫu có nguồn</span>
        </div>
        <div>
          <ScanText />
          <strong>{stats?.chunks ?? "—"}</strong>
          <span>Trích đoạn điều / khoản</span>
        </div>
        <div>
          <FileCheck2 />
          <strong>Có thể kiểm chứng</strong>
          <span>Liên kết đến văn bản gốc</span>
        </div>
      </section>
      <section className="shell library-section">
        <div className="section-heading">
          <div>
            <span className="eyebrow">KHÁM PHÁ THƯ VIỆN</span>
            <h2>Căn cứ pháp lý, ngay trong tầm tay</h2>
          </div>
          <Link className="text-button" href="/search">
            Xem thư viện <ArrowUpRight size={17} />
          </Link>
        </div>
        {error ? (
          <div className="notice" role="alert">
            {error}
          </div>
        ) : (
          <div className="document-grid">
            {docs.map((d, i) => (
              <Link
                href={`/documents/${d.id}`}
                key={d.id}
                className="document-card"
              >
                <div className="card-top">
                  <span className="type-badge">{d.document_type}</span>
                  <span className="card-index">0{i + 1}</span>
                </div>
                <span className="document-number">{d.number}</span>
                <h3>{d.title}</h3>
                <p>{d.note}</p>
                <div className="card-bottom">
                  <span>{d.issuer}</span>
                  <ArrowUpRight size={21} />
                </div>
              </Link>
            ))}
          </div>
        )}
        <div className="sample-note">
          Thư viện thử nghiệm gồm các trích đoạn được chọn. Trạng thái và phạm
          vi của từng bản được ghi trong trang văn bản.
        </div>
      </section>
      <section className="shell">
        <div className="assistant-banner">
          <span className="section-icon">
            <Sparkles />
          </span>
          <div>
            <h2>Từ câu hỏi đến căn cứ pháp lý.</h2>
            <p>Hỏi trợ lý, mở nguồn kiểm chứng và soạn bản nháp đơn từ.</p>
          </div>
          <Link href="/assistant" className="button light">
            Mở trợ lý pháp lý <ArrowUpRight size={17} />
          </Link>
        </div>
      </section>
    </main>
  );
}
