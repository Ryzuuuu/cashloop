import { Nav } from "@/components/nav";
import "./globals.css";

export const metadata = {
  title: "Cashloop · Order-to-Cash Intelligence",
  description: "Controls, process mining and AI-assisted exception triage for Order-to-Cash.",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body className="font-sans">
        <div className="flex min-h-screen">
          <Nav />
          <main className="min-w-0 flex-1 px-8 py-8">
            <div className="mx-auto max-w-7xl">{children}</div>
          </main>
        </div>
      </body>
    </html>
  );
}
