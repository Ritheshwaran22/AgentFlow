import type { Metadata } from "next";
import { LandingPage } from "@/components/LandingPage";

export const metadata: Metadata = {
  title: "AgentCore — Policy-Enforced Customer Operations Platform",
  description:
    "Overview, workflow architecture, and live portfolio demo of AgentCore: deterministic policy enforcement, durable human-in-the-loop approvals, and simulated operational execution.",
};

export default function HomePage() {
  return <LandingPage />;
}
