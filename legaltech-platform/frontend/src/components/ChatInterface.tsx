"use client";
import { useEffect, useRef, useState } from "react";
import {
  ArrowUp,
  Check,
  Copy,
  Scale,
  Square,
  RotateCcw,
} from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { streamChat } from "@/lib/api";
import type { ChatMessage, PipelineStep, SearchHit } from "@/types";
import CitationCard from "./CitationCard";
export const prompts = [
  "Chạy quá tốc độ 15km/h bị phạt bao nhiêu?",
  "Công ty không trả lương đúng hạn phải làm gì?",
  "Mẫu đơn khiếu nại quyết định xử phạt vi phạm hành chính",
  "Điều kiện hưởng trợ cấp thất nghiệp",
];
export default function ChatInterface() {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState("");
  const controller = useRef<AbortController | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  useEffect(() => () => controller.current?.abort(), []);
  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [messages]);
  async function send(question: string) {
    if (busy || question.trim().length < 3) return;
    const id = crypto.randomUUID();
    setMessages((m) => [
      ...m,
      {
        id,
        question,
        answer: "",
        citations: [],
        mode: "Đang tìm nguồn",
        steps: [],
      },
    ]);
    setInput("");
    setBusy(true);
    controller.current = new AbortController();
    const update = (fn: (m: ChatMessage) => ChatMessage) =>
      setMessages((ms) => ms.map((m) => (m.id === id ? fn(m) : m)));
    try {
      await streamChat(question, controller.current.signal, (event, data) => {
        if (event === "token")
          update((m) => ({ ...m, answer: m.answer + String(data.text) }));
        if (event === "node_progress") {
          const step: PipelineStep = {
            node: String(data.node),
            description: String(data.description),
            status: data.status === "blocked" ? "blocked" : data.status === "completed" ? "completed" : "running",
          };
          update((m) => {
            const index = m.steps.findIndex((current) => current.node === step.node);
            if (index < 0) return { ...m, steps: [...m.steps, step] };
            const steps = [...m.steps];
            steps[index] = step;
            return { ...m, steps };
          });
        }
        if (event === "citations")
          update((m) => ({ ...m, citations: data.citations as SearchHit[] }));
        if (event === "meta")
          update((m) => ({
            ...m,
            mode: String(data.mode || m.mode),
            specialist: data.specialist ? String(data.specialist) : m.specialist,
            error: data.warning ? String(data.warning) : m.error,
          }));
        if (event === "error")
          update((m) => ({ ...m, error: String(data.message) }));
      });
    } catch (e) {
      update((m) => ({
        ...m,
        error:
          e instanceof Error && e.name === "AbortError"
            ? "Đã dừng câu trả lời."
            : e instanceof Error
              ? e.message
              : "Lỗi kết nối.",
      }));
    } finally {
      setBusy(false);
      controller.current = null;
    }
  }
  async function copy(m: ChatMessage) {
    try {
      await navigator.clipboard.writeText(m.answer);
      setCopied(m.id);
    } catch {
      setCopied("");
    }
  }
  return (
    <section className="chat-panel">
      <div className="chat-toolbar">
        <span>
          <span className="status-dot" /> Trợ lý có trích dẫn nguồn
        </span>
          <button
            className="icon-button"
            aria-label="Xóa cuộc trò chuyện"
            disabled={busy}
            onClick={() => setMessages([])}
          >
            <RotateCcw size={17} />
          </button>
      </div>
      <div className="chat-scroll">
        {!messages.length ? (
          <div className="chat-empty">
            <span className="assistant-symbol">
              <Scale size={32} />
            </span>
            <span className="eyebrow">HIỂU LUẬT ĐỂ AN TÂM</span>
            <h2>
              Bạn cần tìm hiểu
              <br />
              vấn đề pháp lý nào?
            </h2>
            <p className="muted">
              Bắt đầu bằng câu hỏi của bạn.
              <br />
              Mỗi nguồn trích dẫn đều có thể mở để kiểm chứng.
            </p>
            <div className="prompt-grid">
              {prompts.map((p, i) => (
                <button key={p} onClick={() => send(p)}>
                  <span>0{i + 1}</span>
                  {p}
                  <ArrowUp size={16} />
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((m) => (
            <article key={m.id} className="chat-turn">
              <div className="question">{m.question}</div>
              <div className="answer-label">
                <Scale size={17} />
                PHÁP ĐIỂN <span>{m.specialist || m.mode}</span>
              </div>
              {m.steps.length > 0 && (
                <details
                  className="pipeline-trace"
                  open={busy && m.id === messages[messages.length - 1]?.id}
                >
                  <summary>
                    Luồng xử lý ·{" "}
                    {
                      m.steps.filter((step) => step.status === "completed")
                        .length
                    }
                    /{m.steps.length} bước
                  </summary>
                  <ol>
                    {m.steps.map((step, index) => (
                      <li
                        key={`${step.node}-${index}`}
                        className={`pipeline-step ${step.status}`}
                      >
                        <span className="pipeline-step-index">
                          {step.status === "completed"
                            ? "✓"
                            : step.status === "blocked"
                              ? "!"
                              : index + 1}
                        </span>
                        <span>{step.description}</span>
                      </li>
                    ))}
                  </ol>
                </details>
              )}
              <div className="markdown">
                <ReactMarkdown remarkPlugins={[remarkGfm]}>
                  {m.answer || "Đang đối chiếu các nguồn trong thư viện…"}
                </ReactMarkdown>
              </div>
              {m.error && (
                <p role="status" className="notice">
                  {m.error}
                </p>
              )}
              {m.citations.length > 0 && (
                <div className="citation-list">
                  {m.citations.map((h) => (
                    <CitationCard key={h.chunk.id} hit={h} />
                  ))}
                </div>
              )}
              {m.answer && (
                <button className="text-button" onClick={() => copy(m)}>
                  {copied === m.id ? <Check size={14} /> : <Copy size={14} />}{" "}
                  {copied === m.id ? "Đã sao chép" : "Sao chép"}
                </button>
              )}
            </article>
          ))
        )}
        <div ref={bottom} />
      </div>
      <form
        className="chat-composer"
        onSubmit={(e) => {
          e.preventDefault();
          send(input);
        }}
      >
        <textarea
          aria-label="Câu hỏi pháp lý"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Nhập câu hỏi pháp lý của bạn…"
          rows={2}
          maxLength={2000}
          disabled={busy}
        />
        {busy ? (
          <button
            type="button"
            className="button"
            aria-label="Dừng trả lời"
            onClick={() => controller.current?.abort()}
          >
            <Square size={17} />
          </button>
        ) : (
          <button
            className="button"
            aria-label="Gửi câu hỏi"
            disabled={input.trim().length < 3}
          >
            <ArrowUp size={20} />
          </button>
        )}
        <small>
          Dữ liệu mẫu có giới hạn. Kiểm tra hiệu lực và nội dung nguồn trước khi
          áp dụng.
        </small>
      </form>
    </section>
  );
}
