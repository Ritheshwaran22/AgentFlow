import type { Metadata } from "next";
import { LandingPage } from "@/components/LandingPage";

export const metadata: Metadata = {
  title: "AgentCore | Customer Operations Management",
  description:
    "Customer operations management for handling refund requests, subscription cancellations, reviewer approvals, and audit records.",
};

export default function HomePage() {
  return <LandingPage />;
}
