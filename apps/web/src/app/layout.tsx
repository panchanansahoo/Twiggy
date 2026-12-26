import type { Metadata } from "next";
import type { ReactNode } from "react";
import "@fontsource-variable/plus-jakarta-sans";
import "./globals.css";
import "./experience.css";
import { Providers } from "./providers";

export const metadata: Metadata = {
  title: "Twiggy · Food delivery with Genie",
  description: "Explore local menus and order with Genie, your food assistant.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
