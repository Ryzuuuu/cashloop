import { IBM_Plex_Mono, IBM_Plex_Sans, Instrument_Serif } from "next/font/google";
import { Nav } from "@/components/nav";
import "./globals.css";

const sans = IBM_Plex_Sans({
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  variable: "--font-plex-sans",
});
const mono = IBM_Plex_Mono({
  subsets: ["latin"],
  weight: ["400", "500"],
  variable: "--font-plex-mono",
});
const serif = Instrument_Serif({
  subsets: ["latin"],
  weight: "400",
  style: ["normal", "italic"],
  variable: "--font-instrument",
});

export const metadata = {
  title: "Cashloop · Order-to-Cash Intelligence",
  description: "Controls, process mining and AI-assisted exception triage for Order-to-Cash.",
};

export default function RootLayout({ children }) {
  return (
    // Browser extensions (grammar checkers, password managers) add attributes to <html>
    // and <body> before React loads; ignore those two tags only, the rest is still checked.
    <html
      lang="en"
      className={`${sans.variable} ${mono.variable} ${serif.variable}`}
      suppressHydrationWarning
    >
      <body className="font-sans" suppressHydrationWarning>
        <div className="flex min-h-screen flex-col md:flex-row">
          <Nav />
          <main className="min-w-0 flex-1 px-4 py-6 md:px-10 md:py-9">
            <div className="mx-auto max-w-screen-2xl">{children}</div>
          </main>
        </div>
      </body>
    </html>
  );
}
