import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "IP Camera Viewer",
  description: "Live IP camera stream viewer — React + Next.js",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="vi" suppressHydrationWarning>
      <body>{children}</body>
    </html>
  );
}
