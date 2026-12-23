import ChatInterface from "@/components/ChatInterface";
import DraftForm from "@/components/DraftForm";
import ModelStatus from "@/components/ModelStatus";
export default function Assistant() {
  return (
    <main className="shell page-content assistant-page">
      <div className="section-heading">
        <div>
          <span className="eyebrow">RAG TRUY XUẤT · LORA ĐỒ ÁN SINH CÂU TRẢ LỜI</span>
          <h1>Trợ lý pháp lý</h1>
        </div>
        <span className="type-badge">Tra cứu · Kiểm chứng · Soạn thảo</span>
      </div>
      <ModelStatus />
      <div className="assistant-layout">
        <ChatInterface />
        <aside>
          <DraftForm />
        </aside>
      </div>
    </main>
  );
}
