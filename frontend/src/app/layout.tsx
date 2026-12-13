import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "SiamGlow Studio — Social-Commerce Value & Trust AI Agent",
  description:
    "Omnichannel TikTok + LINE OA AI Agent with LangGraph HITL, Deterministic Math, OpenTelemetry/Langfuse & thai-ai-gateway PDPA Governance",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="bg-slate-950 text-slate-100 antialiased">{children}</body>
    </html>
  );
}
