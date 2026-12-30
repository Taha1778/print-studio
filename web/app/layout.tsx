import type { Metadata } from "next";
import "./globals.css";
export const metadata: Metadata = {
  title: "Print Studio — Your ideas, in three dimensions.",
  description:
    "Upload your STL or 3MF model, choose your filament, and bring your next idea to life. 3D printing in Egypt.",
};
export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
