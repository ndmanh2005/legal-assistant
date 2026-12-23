export interface LegalDocument {
  id: string;
  number: string;
  title: string;
  issuer: string;
  effective_date: string;
  effective_status: string;
  document_type: string;
  source_url: string;
  note: string;
}
export interface LegalChunk {
  id: string;
  document_id: string;
  position: number;
  chapter: string;
  article_number: string;
  article_title: string;
  clause_number: string;
  point: string;
  content: string;
}
export interface DocumentDetail extends LegalDocument {
  chunks: LegalChunk[];
}
export interface SearchHit {
  chunk: LegalChunk;
  document: LegalDocument;
  score: number;
  citation: string;
}
export interface SearchResponse {
  query: string;
  results: SearchHit[];
  mode: string;
  warning?: string;
}
export interface ChatMessage {
  id: string;
  question: string;
  answer: string;
  citations: SearchHit[];
  mode: string;
  specialist?: string;
  steps: PipelineStep[];
  error?: string;
}
export interface PipelineStep {
  node: string;
  description: string;
  status: "running" | "completed" | "blocked";
}
