import "./globals.css";
import Header from "@/components/Header";
export const metadata = {
  title: "Pháp Điển | Tra cứu pháp luật",
  description: "Tra cứu văn bản và trợ lý pháp lý có trích dẫn",
};
export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="vi">
      <body>
        <Header />
        {children}
        <footer className="shell footer">
          <span>PHÁP ĐIỂN · Thư viện pháp luật & trợ lý AI</span>
          <span>Bản thử nghiệm • Nguồn dẫn minh bạch</span>
        </footer>
      </body>
    </html>
  );
}
