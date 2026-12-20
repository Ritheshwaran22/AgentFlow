import type { Metadata } from "next";
import { LandingPage } from "@/components/LandingPage";

export const metadata: Metadata = {
  title: "AgentCore | Customer Operations Management System",
  description:
    "Manage customer requests, process eligible refunds, handle subscription cancellations, and review important operations through one structured workspace.",
};

export default function HomePage() {
  return <LandingPage />;
}
