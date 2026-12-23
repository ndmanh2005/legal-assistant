export function formatDate(value: string) {
  return new Intl.DateTimeFormat("vi-VN", { timeZone: "UTC" }).format(
    new Date(value),
  );
}
export function chunkLabel(article: string, clause: string, point: string) {
  return `${article.startsWith("Đoạn") ? article : `Điều ${article || "—"}`}${clause ? ` · Khoản ${clause}` : ""}${point ? ` · Điểm ${point}` : ""}`;
}
