import { Search, ArrowRight } from "lucide-react";
export default function SearchBar({
  initial = "",
  large = false,
}: {
  initial?: string;
  large?: boolean;
}) {
  return (
    <form action="/search" className={`search-bar ${large ? "large" : ""}`}>
      <Search size={22} />
      <input
        name="q"
        aria-label="Từ khóa tra cứu"
        defaultValue={initial}
        placeholder="Tìm số hiệu, nội dung hoặc vấn đề pháp lý…"
        required
        minLength={2}
        maxLength={500}
      />
      <button className="button" type="submit">
        Tra cứu <ArrowRight size={17} />
      </button>
    </form>
  );
}
