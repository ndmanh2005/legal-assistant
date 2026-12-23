"use client";
import { useEffect, useState } from "react";
import { API } from "@/lib/api";

type Health = {
  fine_tuned_adapter_ready?: boolean;
  base_model?: string;
  llm_provider?: string;
  fine_tuned_evaluation?: {
    created_at_utc?: string;
    max_new_tokens?: number;
    n?: number;
    exact_supported_answer_accuracy?: number;
    citation_gate_pass_rate?: number;
  } | null;
};

export default function ModelStatus() {
  const [health, setHealth] = useState<Health | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const base = API.replace(/\/api\/v1\/?$/, "");
    fetch(`${base}/health`, { cache: "no-store" })
      .then((response) => {
        if (!response.ok) throw new Error("API unavailable");
        return response.json() as Promise<Health>;
      })
      .then(setHealth)
      .catch(() => setFailed(true));
  }, []);

  if (health?.fine_tuned_adapter_ready) {
    const evaluation = health.fine_tuned_evaluation;
    const gatePassed = evaluation?.citation_gate_pass_rate;
    return (
      <div className="model-notice model-experimental" role="status">
        <strong>Model local đã fine-tune · đang ở mức thử nghiệm.</strong>{" "}
        {health.base_model} · RAG chỉ truy xuất căn cứ.
        {evaluation?.n != null && (
          <span>
            {" "}
            Đánh giá gần nhất ({evaluation.n} câu): citation gate đạt{" "}
            {Math.round((gatePassed ?? 0) * 100)}%; bản nháp không qua sẽ bị
            chặn, không chuyển sang API ngoài.
          </span>
        )}
      </div>
    );
  }
  return (
    <div className="model-notice" role="status">
      {failed
        ? "Không kết nối được backend để xác nhận trạng thái mô hình."
        : "Chưa có adapter LoRA đã huấn luyện tại backend/artifacts/legal-lora. Chạy notebook training/colab_train_lora.ipynb (hoặc python -m training.train_lora) rồi khởi động lại backend. Backend không dùng model nền hoặc API AI ngoài thay thế."}
    </div>
  );
}
