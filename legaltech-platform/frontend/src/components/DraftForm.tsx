"use client";
import { useState } from "react";
import { Download, FilePenLine } from "lucide-react";
import { API } from "@/lib/api";
const fields = [
  ["name", "Họ và tên", 150],
  ["address", "Địa chỉ liên hệ", 500],
  ["recipient", "Cơ quan / người nhận đơn", 250],
  ["target", "Quyết định / hành vi bị khiếu nại", 500],
  ["place", "Địa điểm lập đơn", 150],
] as const;
export default function DraftForm() {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setMessage("");
    const form = new FormData(event.currentTarget);
    try {
      const response = await fetch(API + "/draft", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(Object.fromEntries(form)),
      });
      if (!response.ok) throw new Error("Thông tin chưa hợp lệ hoặc không thể tạo file.");
      const url = URL.createObjectURL(await response.blob());
      const a = document.createElement("a");
      a.href = url;
      a.download = "don-khieu-nai.docx";
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      setMessage("Đã tạo bản nháp Word. Kiểm tra nội dung trước khi nộp.");
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "Không thể tải file.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="draft-form">
      <div className="section-icon">
        <FilePenLine size={22} />
      </div>
      <h2>Soạn đơn khiếu nại</h2>
      <p className="muted">Điền thông tin để tải bản nháp có thể chỉnh sửa.</p>
      <form onSubmit={submit}>
        {fields.map(([name, label, max]) => (
          <label key={name}>
            {label}
            <input
              name={name}
              required
              minLength={name === "address" ? 5 : 3}
              maxLength={max}
            />
          </label>
        ))}
        <label>
          Ngày lập đơn
          <input
            name="signed_date"
            type="date"
            required
            defaultValue={new Date().toLocaleDateString("en-CA")}
          />
        </label>
        <label>
          Nội dung và lý do
          <textarea
            name="reason"
            required
            minLength={10}
            maxLength={5000}
            rows={4}
          />
        </label>
        <label>
          Yêu cầu giải quyết
          <textarea
            name="request"
            required
            minLength={5}
            maxLength={3000}
            rows={3}
          />
        </label>
        <label>
          Tài liệu kèm theo
          <textarea name="attachments" maxLength={2000} rows={2} />
        </label>
        <button className="button w-full" disabled={busy}>
          <Download size={17} />
          {busy ? "Đang tạo…" : "Tải bản nháp .docx"}
        </button>
        <p role="status" className="muted text-sm">
          {message}
        </p>
      </form>
    </section>
  );
}
