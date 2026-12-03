/**
 * Root layout for the Unitree G1 Dashboard (Next.js App Router).
 * Fonts load via <link> (browser) — avoids next/font dev-time fetch abort/retry spam.
 */
import { TooltipProvider } from "@/components/ui/tooltip";
import { Toaster } from "@/components/ui/sonner";
import Providers from "./providers";
import "./globals.css";

const FONT_URL =
  "https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@400;500;600;700&family=JetBrains+Mono&display=swap";

export const metadata = {
  title: "Unitree G1 Dashboard",
  description: "Bảng điều khiển cảm biến thời gian thực và trình xem tư thế 3D cho robot Unitree G1",
};

export default function RootLayout({ children }) {
  return (
    <html lang="vi" suppressHydrationWarning>
      <head>
        <script
          dangerouslySetInnerHTML={{
            __html: `(() => { try { const saved = localStorage.getItem("g1-theme"); const dark = saved ? saved === "dark" : window.matchMedia("(prefers-color-scheme: dark)").matches; document.documentElement.classList.toggle("dark", dark); document.documentElement.style.colorScheme = dark ? "dark" : "light"; } catch (_) {} })();`,
          }}
        />
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="anonymous" />
        <link href={FONT_URL} rel="stylesheet" />
      </head>
      <body>
        <TooltipProvider delayDuration={200}>
          <Providers>{children}</Providers>
        </TooltipProvider>
        <Toaster />
      </body>
    </html>
  );
}
