import "@fontsource-variable/inter";
import "@fontsource-variable/geist-mono";
import "./globals.css";
import type { Metadata } from "next";
import type { ReactNode } from "react";
import { Providers } from "@/components/app/Providers";

export const metadata: Metadata = {
  title: { default: "MockOS — interview boardroom", template: "%s · MockOS" },
  description: "Rehearse real panel interviews with three AI interviewers in a 3D boardroom.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className="dark">
      <body className="min-h-dvh">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
